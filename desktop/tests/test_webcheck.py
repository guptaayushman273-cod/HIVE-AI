import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from hive import webcheck


GOOD = '''<!doctype html><html lang="en"><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>Check fixture</title><style>body{margin:16px;font:16px system-ui}button{padding:12px}main{max-width:60rem;margin:auto}</style></head><body><main><h1>Fixture content</h1><p id="status">Ready to check.</p><label for="query">Search</label><input id="query"><button id="action">Update status</button><a href="#details">Details</a><section id="details"><h2>Details</h2><p>Local fixture, no service.</p></section></main><script>document.querySelector('#action').onclick=()=>document.querySelector('#status').textContent='Updated';</script></body></html>'''


class WebCheckUnitTests(unittest.TestCase):
    def test_receipt_checks_input_checksum_and_explicit_limits(self):
        with self.assertRaises(ValueError):
            webcheck.check_html('short')
        result = webcheck._base(GOOD)
        self.assertEqual(result['sha256'], hashlib.sha256(GOOD.encode()).hexdigest())
        self.assertEqual(result['status'], 'unavailable')
        self.assertIn('Not a full accessibility audit', ' '.join(result['scope']))

    def test_worker_receipt_is_returned_only_for_same_document(self):
        process = Mock(returncode=0)
        expected = webcheck._base(GOOD)
        expected['status'] = 'passed'
        process.communicate.return_value = (json.dumps(expected), '')
        with patch.object(webcheck.subprocess, 'Popen', return_value=process) as spawn:
            self.assertEqual(webcheck.check_html(GOOD), expected)
        args, kwargs = spawn.call_args
        self.assertNotIn('shell', kwargs)
        self.assertEqual(args[0][-1], '--worker')
        expected['sha256'] = 'wrong'
        process.communicate.return_value = (json.dumps(expected), '')
        with patch.object(webcheck.subprocess, 'Popen', return_value=process):
            self.assertEqual(webcheck.check_html(GOOD)['status'], 'unavailable')

    def test_hung_worker_is_stopped_and_never_claims_success(self):
        process = Mock()
        process.communicate.side_effect = [subprocess.TimeoutExpired('checker', 25), ('', '')]
        with patch.object(webcheck.subprocess, 'Popen', return_value=process), patch.object(webcheck, '_stop_process_tree') as stop:
            result = webcheck.check_html(GOOD)
        stop.assert_called_once_with(process)
        self.assertEqual(result['status'], 'unavailable')
        self.assertIn('timed out', result['note'])

    def test_missing_browser_is_reported_without_success(self):
        with patch.object(webcheck, '_browser_path', return_value=None):
            result = webcheck._run_browser(GOOD)
        self.assertEqual(result['status'], 'unavailable')
        self.assertFalse(result['checks'])

    def test_findings_are_bounded_and_specific(self):
        result = webcheck._base(GOOD)
        probe = {'title':'', 'language':'', 'viewport_meta':False, 'headings':0, 'visible_text':0,
                 'horizontal_overflow':True,'document_width':1200,'viewport_width':390,
                 'unlabeled_controls':['input'], 'broken_section_links':['missing'], 'dom_elements':6000}
        webcheck._findings(result, 'mobile', probe)
        issues = ' '.join(result['issues'])
        for text in ('page title','language','viewport meta','h1','overflow','accessible names','section links','inspection budget'):
            self.assertIn(text, issues)
        for _ in range(50):
            webcheck._add_issue(result, 'same ' + 'x'*400)
        self.assertTrue(all(len(issue)<=240 for issue in result['issues']))
        self.assertLessEqual(len(result['issues']), 20)

    def test_browser_does_not_inherit_secret_environment(self):
        with patch.dict(os.environ, {'HIVE_ADMIN_KEY':'secret','MY_API_KEY':'secret','TEMP':'temp'}):
            environment = webcheck._browser_environment()
        self.assertNotIn('HIVE_ADMIN_KEY', environment)
        self.assertNotIn('MY_API_KEY', environment)
        self.assertIn('TEMP', environment)
        self.assertIn('sandbox allow-scripts;', webcheck.CSP)
        self.assertNotIn('allow-same-origin', webcheck.CSP)
        self.assertIn("connect-src 'none'", webcheck.CSP)
        self.assertIn("form-action 'none'", webcheck.CSP)

    def test_script_error_keeps_relevant_stack_frame_within_budget(self):
        error = Mock()
        error.__str__ = Mock(return_value='filter failed')
        error.stack = 'Error: filter failed\n    at updateFilter (https://hive-check.invalid/:5:17)\n    at onchange (https://hive-check.invalid/:2:1)'
        result = webcheck._base(GOOD)
        webcheck._script_error(result, error)
        self.assertIn('updateFilter', result['issues'][0])
        self.assertLessEqual(len(result['issues'][0]), 240)


@unittest.skipUnless(os.environ.get('HIVE_TEST_BROWSER') == '1', 'opt-in real local browser checks')
class WebCheckBrowserTests(unittest.TestCase):
    def test_good_page_renders_at_two_sizes_and_clicks(self):
        with tempfile.TemporaryDirectory() as directory:
            result = webcheck.check_html(GOOD, directory)
            self.assertEqual(result['status'], 'passed', result)
            self.assertEqual(len(result['viewports']), 2)
            self.assertEqual(result['button_samples'][0]['status'], 'clicked')
            self.assertEqual(len(result['screenshots']), 2)
            self.assertTrue(all(Path(path).is_file() for path in result['screenshots']))

    def test_bad_page_detects_overflow_labels_links_and_script_error(self):
        bad = GOOD.replace('body{margin:16px;', 'body{width:1800px;margin:16px;')
        bad = bad.replace('<label for="query">Search</label>', '').replace('href="#details"', 'href="#missing"')
        bad = bad.replace("document.querySelector('#action').onclick=()=>document.querySelector('#status').textContent='Updated';",
                          "document.querySelector('#action').onclick=()=>{throw new Error('fixture click error')};")
        result = webcheck.check_html(bad)
        self.assertEqual(result['status'], 'issues', result)
        issues = ' '.join(result['issues'])
        for expected in ('overflow','accessible names','section links','fixture click error'):
            self.assertIn(expected, issues)

    def test_external_request_and_origin_storage_do_not_work(self):
        bad = GOOD.replace('<script>', '''<script>fetch('http://127.0.0.1:8788/should-never-be-reached').catch(()=>{}); localStorage.setItem('escape','no');''')
        result = webcheck.check_html(bad)
        self.assertEqual(result['status'], 'issues', result)
        self.assertTrue(any('Preview restriction' in item or 'JavaScript error' in item for item in result['issues']))

    def test_input_events_are_sampled_and_select_is_restored(self):
        fixture = GOOD.replace('<button id="action">', '''<label for="category">Category</label><select id="category"><option value="all">All</option><option value="other">Other</option></select><input type="password" aria-label="Password"><input type="file" aria-label="Upload"><button id="action">''')
        fixture = fixture.replace('<script>', '''<script>
            document.querySelector('#query').oninput=function filterChanged(){throw new Error('fixture filter input error')};
            document.querySelector('#category').onchange=function categoryChanged(){throw new Error('fixture select change error')};
            document.querySelector('#action').addEventListener('click',()=>{
                if(document.querySelector('#query').value!=='')throw new Error('input was not cleared');
                if(document.querySelector('#category').value!=='all')throw new Error('selection was not restored');
            });''')
        result = webcheck.check_html(fixture)
        self.assertEqual(result['status'], 'issues', result)
        issues = ' '.join(result['issues'])
        self.assertIn('fixture filter input error', issues)
        self.assertIn('filterChanged', issues)
        self.assertIn('fixture select change error', issues)
        self.assertIn('categoryChanged', issues)
        self.assertNotIn('was not cleared', issues)
        self.assertNotIn('was not restored', issues)
        self.assertEqual([sample['kind'] for sample in result['input_samples']], ['text','select'])
        self.assertEqual([sample['status'] for sample in result['input_samples']], ['filled_and_cleared','changed_and_restored'])

    def test_infinite_script_is_bounded_and_owned_processes_stop(self):
        import psutil
        stopped = []
        actual_stop = webcheck._stop_process_tree

        def remember_and_stop(process):
            stopped.extend(psutil.Process(process.pid).children(recursive=True))
            actual_stop(process)

        # A getter blocks the fixed DOM probe after navigation completed, so
        # this exercises the outer watchdog rather than Playwright goto timeout.
        hung = GOOD.replace('<script>', "<script>Object.defineProperty(document,'title',{get(){while(true){}}});")
        started = time.monotonic()
        with patch.object(webcheck, 'TIMEOUT_SECONDS', 6), patch.object(webcheck, '_stop_process_tree', side_effect=remember_and_stop):
            result = webcheck.check_html(hung)
        self.assertEqual(result['status'], 'unavailable', result)
        self.assertIn('timed out', result['note'])
        self.assertLess(time.monotonic() - started, 12)
        self.assertTrue(stopped, 'The check must actually have launched its browser helper')
        self.assertFalse([process.pid for process in stopped if process.is_running()])


if __name__ == '__main__':
    unittest.main()
