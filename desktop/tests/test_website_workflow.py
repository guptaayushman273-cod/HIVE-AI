import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import test_guardian  # Isolate HIVE_ROOT before application imports.
import test_features as fixtures
from test_guardian import operate, rows
from hive.adaptive import execute
from hive.engine import Engine
from hive.website_workflow import apply_repairs, build_html, check_summary, _prefer_repair
from hive.web_brief import derive_requirements

BRIEF = json.dumps({key: "Use a compact complete implementation" for key in ("data_and_state", "interactions", "visual_design", "motion", "completion_checks")})


def html(label='A useful custom page'):
    return ('<!doctype html>\n<html lang="en"><head><title>Custom page</title>'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '</head><body><main><h1>' + label + '</h1><p>Clear content for the owner.</p>'
            '<button type="button">Show details</button></main></body></html>')


def digest(content):
    return hashlib.sha256(content.encode('utf-8')).hexdigest()


def report(content, status='passed', issues=None):
    return {'status': status, 'sha256': digest(content), 'issues': issues or [],
            'note': 'Checker not installed.' if status == 'unavailable' else 'Limited checks completed.'}


class WebsiteBuildTests(unittest.TestCase):
    def setUp(self):
        self.task = {'id': 'a' * 32, 'goal': 'Build an accessible catalog website', 'epoch': 7}
        self.material = {'owner_request': self.task['goal'], 'step': {'input': 'Keep brand colors'},
                         'operating_skills': [], 'sources': []}
        self.engine = Mock()
        self.engine.action.side_effect = lambda kind, payload, epoch: {
            'path': 'projects/task/index.html', 'sha256': digest(payload['content']),
            'bytes': len(payload['content'].encode('utf-8')), 'content_excerpt': payload['content']}

    def test_actual_browser_feedback_repairs_before_one_final_save(self):
        first, fixed = html('First draft'), html('Corrected catalog')
        findings = ['mobile: horizontal overflow', 'desktop: unlabeled input']
        self.engine.generate.side_effect = [BRIEF, first, fixed]
        with patch('hive.website_workflow.browser_check', side_effect=[report(first, 'issues', findings), report(fixed)]) as checker:
            result = build_html(self.engine, self.task, self.material)
        repair = json.loads(self.engine.generate.call_args_list[2].args[1])
        self.assertEqual(repair['draft'], first)
        self.assertEqual(repair['fix_these_actual_findings'], findings)
        self.assertEqual(repair['owner_request'], self.task['goal'])
        self.assertEqual([c.args[0] for c in checker.call_args_list], [first, fixed])
        self.engine.action.assert_called_once()
        self.assertEqual(self.engine.action.call_args.args[1]['content'], fixed)
        self.assertEqual(result['sha256'], digest(fixed))
        self.assertEqual(result['browser_checks']['sha256'], digest(fixed))
        self.assertEqual([a['status'] for a in result['website_attempts']], ['issues', 'passed'])

    def test_invalid_repair_keeps_valid_draft_and_its_actual_findings(self):
        first = html()
        self.engine.generate.side_effect = [BRIEF, first, '<p>Incomplete replacement</p>']
        with patch('hive.website_workflow.browser_check', return_value=report(first, 'issues', ['mobile: overflow'])) as checker:
            result = build_html(self.engine, self.task, self.material)
        checker.assert_called_once_with(first, requirements=derive_requirements(self.task['goal']))
        self.engine.action.assert_called_once()
        self.assertEqual(self.engine.action.call_args.args[1]['content'], first)
        self.assertEqual(result['browser_checks']['status'], 'issues')
        self.assertEqual(result['website_attempts'][-1]['status'], 'invalid')
        self.assertIn('mobile: overflow', check_summary(result))
        self.assertNotIn('checks passed', check_summary(result))

    def test_unavailable_checker_does_not_trigger_useless_rewrite_or_claim_pass(self):
        content = html('Offline catalog')
        self.engine.generate.side_effect = [BRIEF, content]
        with patch('hive.website_workflow.browser_check', return_value=report(content, 'unavailable')):
            result = build_html(self.engine, self.task, self.material)
        self.assertEqual(self.engine.generate.call_count, 2)
        self.engine.action.assert_called_once()
        self.assertEqual(result['sha256'], result['browser_checks']['sha256'])
        self.assertIn('checks unavailable', check_summary(result))
        self.assertIn('Checker not installed', check_summary(result))
        self.assertNotIn('checks passed', check_summary(result))

    def test_changed_receipt_cannot_be_reported_as_browser_verified(self):
        content = html()
        self.engine.generate.side_effect = [BRIEF, content]
        self.engine.action.return_value = {'path': 'index.html', 'sha256': 'different'}
        self.engine.action.side_effect = None
        with patch('hive.website_workflow.browser_check', return_value=report(content)):
            with self.assertRaisesRegex(ValueError, 'does not match'):
                build_html(self.engine, self.task, self.material)
        self.assertEqual(check_summary({'sha256': 'different', 'browser_checks': report(content)}), '')
        self.assertEqual(check_summary({'sha256': digest(content)}), '')

    def test_two_invalid_generations_cannot_create_a_file(self):
        self.engine.generate.side_effect = [BRIEF, 'incomplete', '<html>still incomplete</html>']
        with patch('hive.website_workflow.browser_check') as checker:
            with self.assertRaises(ValueError):
                build_html(self.engine, self.task, self.material)
        checker.assert_not_called()
        self.engine.action.assert_not_called()

    def test_output_limit_recovery_keeps_separate_browser_repair_attempt(self):
        first = html('Broken heading').replace('</main>', '<!--' + 'x' * 6200 + '--></main>')
        fixed = first.replace('Broken heading', 'Corrected heading')
        edits = {'edits': [{'find': 'Broken heading', 'replace': 'Corrected heading'}]}
        self.engine.generate.side_effect = [BRIEF, ValueError('Model reached its output limit'), first, json.dumps(edits)]
        with patch('hive.website_workflow.browser_check', side_effect=[report(first, 'issues', ['mobile: overflow']), report(fixed)]):
            result = build_html(self.engine, self.task, self.material)
        self.assertEqual(self.engine.generate.call_count, 4)
        self.engine.action.assert_called_once()
        self.assertEqual(self.engine.action.call_args.args[1]['content'], fixed)
        self.assertEqual([attempt['status'] for attempt in result['website_attempts']], ['invalid', 'issues', 'passed'])

    def test_stop_during_repair_does_not_save_the_previous_candidate(self):
        content = html()
        self.engine.generate.side_effect = [BRIEF, content, PermissionError('Stopped by owner')]
        with patch('hive.website_workflow.browser_check', return_value=report(content, 'issues', ['overflow'])):
            with self.assertRaisesRegex(PermissionError, 'Stopped'):
                build_html(self.engine, self.task, self.material)
        self.engine.action.assert_not_called()

    def test_large_draft_uses_actual_feedback_for_exact_patch_and_keeps_other_content(self):
        first = html().replace('<main>', '<main style="width:1200px">').replace(
            '</main>', '<!--' + 'Preserve the existing catalog data. ' * 210 + '--></main>')
        self.assertGreater(len(first), 6000)
        old, new = 'style="width:1200px"', 'style="width:min(100%,75rem)"'
        fixed = first.replace(old, new)
        findings = ['mobile: horizontal overflow']
        self.engine.generate.side_effect = [BRIEF, first, json.dumps({'edits': [{'find': old, 'replace': new}]})]
        with patch('hive.website_workflow.browser_check', side_effect=[report(first, 'issues', findings), report(fixed)]) as checker:
            result = build_html(self.engine, self.task, self.material)
        request = self.engine.generate.call_args_list[2]
        context = json.loads(request.args[1])
        self.assertEqual(context['draft'], first)
        self.assertEqual(context['fix_these_actual_findings'], findings)
        self.assertIn('edits', request.kwargs['schema']['properties'])
        self.assertLess(request.kwargs['output_tokens'], self.engine.generate.call_args_list[1].kwargs['output_tokens'])
        self.assertEqual([call.args[0] for call in checker.call_args_list], [first, fixed])
        self.engine.action.assert_called_once()
        self.assertEqual(self.engine.action.call_args.args[1]['content'], fixed)
        self.assertEqual(result['sha256'], digest(fixed))
        self.assertEqual(result['browser_checks']['sha256'], digest(fixed))

    def test_large_patch_failure_is_atomic_and_preserves_checked_draft(self):
        first = html().replace('</main>', '<!--' + 'catalog ' * 900 + '--><p>repeat</p><p>repeat</p></main>')
        invalid_edits = [
            [{'find': 'not present anywhere', 'replace': 'a correction'}],
            [{'find': '<p>repeat</p>', 'replace': '<p>changed</p>'}],
            # A good first edit must not leak through when the second is ambiguous.
            [{'find': 'A useful custom page', 'replace': 'Updated heading'},
             {'find': '<p>repeat</p>', 'replace': '<p>changed</p>'}],
            [{'find': '<h1>', 'replace': 'a' * 6001}],
            [{'find': first[:5001], 'replace': 'shorter'}],
            [{'find': '<title>', 'replace': ''}] * 9,
        ]
        for edits in invalid_edits:
            with self.subTest(edits_count=len(edits), first_find=edits[0]['find'][:40]):
                self.engine.reset_mock()
                self.engine.generate.side_effect = [BRIEF, first, json.dumps({'edits': edits})]
                with patch('hive.website_workflow.browser_check', return_value=report(first, 'issues', ['existing overflow'])) as checker:
                    result = build_html(self.engine, self.task, self.material)
                checker.assert_called_once_with(first, requirements=derive_requirements(self.task['goal']))
                self.engine.action.assert_called_once()
                self.assertEqual(self.engine.action.call_args.args[1]['content'], first)
                self.assertEqual(result['browser_checks']['sha256'], digest(first))
                self.assertEqual(result['website_attempts'][-1]['status'], 'invalid')
                self.assertIn('existing overflow', check_summary(result))

    def test_patch_cannot_exceed_total_file_budget(self):
        first = html()
        first = first.replace('</main>', '<!--' + 'x' * (60000 - len(first) - 7) + '--></main>')
        self.assertEqual(len(first), 60000)
        edit = {'find': '<title>Custom page</title>', 'replace': '<title>A larger custom page</title>'}
        with self.assertRaisesRegex(ValueError, 'file size budget'):
            apply_repairs(first, [edit])
        self.engine.generate.side_effect = [BRIEF, first, json.dumps({'edits': [edit]})]
        with patch('hive.website_workflow.browser_check', return_value=report(first, 'issues', ['overflow'])) as checker:
            result = build_html(self.engine, self.task, self.material)
        checker.assert_called_once_with(first, requirements=derive_requirements(self.task['goal']))
        self.assertEqual(self.engine.action.call_args.args[1]['content'], first)
        self.assertEqual(result['sha256'], digest(first))
        self.assertEqual(result['website_attempts'][-1]['status'], 'invalid')

    def test_structurally_invalid_patch_cannot_replace_valid_candidate(self):
        first = html().replace('</main>', '<!--' + 'catalog ' * 900 + '--></main>')
        self.engine.generate.side_effect = [BRIEF, first, json.dumps({'edits': [{'find': '</html>', 'replace': ''}]})]
        with patch('hive.website_workflow.browser_check', return_value=report(first, 'issues', ['overflow'])) as checker:
            result = build_html(self.engine, self.task, self.material)
        checker.assert_called_once_with(first, requirements=derive_requirements(self.task['goal']))
        self.assertEqual(self.engine.action.call_args.args[1]['content'], first)
        self.assertEqual(result['website_attempts'][-1]['status'], 'invalid')

    def test_repair_cannot_trade_a_passing_feature_for_fewer_layout_issues(self):
        first, regressed = html('Complete roster'), html('Missing people')
        self.engine.generate.side_effect = [BRIEF, first, regressed]
        before = {**report(first, 'issues', ['overflow', 'heading']),
                  'feature_checks':[{'name':'mobile.count','status':'passed'}]}
        after = {**report(regressed, 'issues', ['wrong count']),
                 'feature_checks':[{'name':'mobile.count','status':'issues'}]}
        with patch('hive.website_workflow.browser_check', side_effect=[before, after]):
            result = build_html(self.engine, self.task, self.material)
        self.assertEqual(self.engine.action.call_args.args[1]['content'], first)
        self.assertFalse(result['website_attempts'][-1]['accepted'])

    def test_repair_preserves_previously_working_responsive_layout(self):
        previous={**report(html(),'issues',['counter error','search error']),
                  'viewports':[{'name':'mobile','horizontal_overflow':False,'unlabeled_controls':[]}]}
        next_report={**report(html(),'issues',['mobile overflow']),
                     'viewports':[{'name':'mobile','horizontal_overflow':True,'unlabeled_controls':[]}]}
        self.assertFalse(_prefer_repair(previous,next_report))

    def test_bad_brief_cannot_skip_planning_and_write_a_file(self):
        self.engine.generate.side_effect = ['{"visual_design":"pretty"}']
        with self.assertRaisesRegex(ValueError, 'Website brief'):
            build_html(self.engine, self.task, self.material)
        self.engine.action.assert_not_called()

    def test_completed_design_step_is_reused_without_duplicate_generation(self):
        self.material['earlier_observations']=[{'tool':'reason','result':{'website_brief':json.loads(BRIEF)}}]
        content=html()
        self.engine.generate.side_effect=[content]
        with patch('hive.website_workflow.browser_check',return_value=report(content)):
            receipt=build_html(self.engine,self.task,self.material)
        self.engine.generate.assert_called_once()
        self.assertEqual(receipt['website_brief'],json.loads(BRIEF))

    def test_context_overflow_cannot_silently_omit_website_requirements(self):
        engine=Engine('unused','unused')
        engine.guard=Mock()
        response=Mock();response.json.return_value={'tokens':[1]*20000}
        with patch('hive.engine.requests.post',return_value=response) as request:
            with self.assertRaisesRegex(ValueError,'Website context exceeds'):
                engine.generate('Write the full website','A complete owner request',7,output_tokens=4200,strict_context=True)
        self.assertEqual(request.call_count,1)
        self.assertTrue(request.call_args.args[0].endswith('/tokenize'))

    def test_long_website_generation_has_a_bounded_larger_timeout(self):
        engine=Engine('unused','unused');engine.guard=Mock()
        tokens=Mock();tokens.json.return_value={'tokens':[1]*20}
        answer=Mock();answer.json.return_value={'choices':[{'finish_reason':'stop','message':{'content':html()}}]}
        with patch('hive.engine.requests.post',side_effect=[tokens,answer]) as request:
            engine.generate('Make HTML','Full request',7,output_tokens=4200,strict_context=True)
        self.assertEqual(request.call_args.kwargs['timeout'],(10,720))


class WebsiteRetryTests(unittest.TestCase):
    setUp = fixtures.FeatureTests.setUp
    chat = fixtures.FeatureTests.chat

    def prepare(self, content, checkpoint=False):
        _, lease = self.chat('Create a responsive website catalog')
        strategy = {'mode': 'work', 'answer': '', 'reason': 'Write the requested catalog',
                    'success_criteria': 'A saved HTML catalog with accurate checks', 'knowledge_gaps': [],
                    'steps': [{'name': 'Catalog builder', 'role': 'website', 'instructions': 'Create the requested catalog.',
                               'tool': 'write', 'input': 'A responsive catalog', 'format': 'html'}]}
        operate('strategy', {**lease, 'strategy': strategy})
        steps = [{k: s[k] for k in ('name', 'role', 'instructions')} for s in strategy['steps']]
        steps.append({'name': 'Outcome reviewer', 'role': 'review', 'instructions': 'Review actual saved results.'})
        plan = operate('plan', {**lease, 'steps': steps})['steps']
        receipt = operate('write_result', {**lease, 'extension': 'html', 'content': content})
        if checkpoint:
            receipt['browser_checks'] = report(content)
            observation = {'tool': 'write', 'agent': 'Catalog builder', 'result': receipt}
            operate('checkpoint', {**lease, 'outputs': [{'agent_id': plan[0]['agent_id'], 'name': plan[0]['name'],
                                                         'output': json.dumps(observation)}], 'sources': []})
        operate('fail', {**lease, 'error': 'Review interrupted'})
        operate('retry_task', {'id': lease['task_id']}, True)
        return operate('claim', {'epoch': 0})['task'], receipt

    def engine(self):
        engine = Engine('unused', 'unused')
        engine.action = Mock(side_effect=lambda kind, payload, epoch: operate(kind, {**payload, 'epoch': epoch}))
        engine.generate = Mock(return_value=json.dumps({'findings': 'A saved file is present.', 'met_criteria': True,
                                                        'gaps': [], 'answer': 'Saved the HTML catalog.'}))
        return engine

    def test_retry_after_save_reads_exact_full_bytes_instead_of_excerpt(self):
        content = html('A long catalog').replace('\n', '\r\n').replace('</main>', '<!--' + 'catalog\r\n' * 900 + '--></main>')
        task, receipt = self.prepare(content)
        self.assertTrue(receipt['excerpt_truncated'])
        engine = self.engine()
        with patch('hive.webcheck.check_html', side_effect=lambda value, **kwargs: report(value)) as checker:
            execute(engine, task)
        checker.assert_called_once_with(content, requirements=derive_requirements(task['goal']))
        self.assertNotIn('write_result', [c.args[0] for c in engine.action.call_args_list])
        saved = rows('SELECT * FROM tasks WHERE id=?', (task['id'],))[0]
        final_receipt = json.loads(json.loads(saved['outputs'])[0]['output'])['result']
        self.assertEqual(final_receipt['sha256'], digest(content))
        self.assertEqual(final_receipt['browser_checks']['sha256'], digest(content))
        self.assertIn('Basic mobile/desktop browser checks passed', saved['result'])

    def test_retry_does_not_reuse_passing_report_after_saved_file_changes(self):
        original, changed = html('Original catalog'), html('Owner revised catalog')
        task, receipt = self.prepare(original, checkpoint=True)
        Path(receipt['path']).write_bytes(changed.encode('utf-8'))
        engine = self.engine()
        with patch('hive.webcheck.check_html') as checker:
            with self.assertRaisesRegex(ValueError, 'changed after its browser checks'):
                execute(engine, task)
        checker.assert_not_called()
        self.assertNotIn('write_result', [c.args[0] for c in engine.action.call_args_list])
        self.assertNotIn('finish', [c.args[0] for c in engine.action.call_args_list])
        saved = rows('SELECT * FROM tasks WHERE id=?', (task['id'],))[0]
        self.assertNotEqual(saved['status'], 'completed')
        self.assertNotIn('Basic mobile/desktop browser checks passed', saved['result'])
        self.assertEqual(Path(receipt['path']).read_bytes(), changed.encode('utf-8'))
