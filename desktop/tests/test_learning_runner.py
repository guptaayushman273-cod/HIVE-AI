import json
import unittest
from unittest.mock import Mock
import test_features as fixtures
from test_guardian import operate, connect, rows, initialize
from hive.engine import Engine, Interrupted
from hive.learning_runner import execute
from hive.learning_exercises import evaluation_cases, practice_cases, practice_instruction_text, TOPICS
from hive.curriculum import select_skills, POLICY_NAME, practice_context

LESSON = ('Validate every input row before computing a total. Reject missing fields, negative values, numeric strings and '
          'boolean quantities. Preserve item names and ordering, accept an empty list with zero total, and calculate the sum from validated rows.')


class LearningRunnerTests(unittest.TestCase):
    def test_failed_practice_trial_can_be_revised_without_using_holdout_feedback(self):
        task=self.start();engine,calls=self.model(task)
        original=engine.generate.side_effect
        revision=LESSON+' Reject the whole collection when any row fails validation.'
        def generate(system,user,epoch,**kwargs):
            raw=original(system,user,epoch,**kwargs)
            payload=json.loads(user)
            state=json.loads(rows('SELECT learning FROM tasks WHERE id=?',(task['id'],))[0]['learning'])
            drafts=state.get('lesson_drafts',[])
            if 'instructions' in kwargs['schema']['properties'] and drafts:
                self.assertIn('practice_trial_feedback',payload)
                self.assertNotIn('-eval-',user)
                return json.dumps({'instructions':revision})
            if len(drafts)==1 and payload.get('id','').endswith('practice-2'):
                return json.dumps({'valid':True,'items':[],'total':0,'error':''})
            return raw
        engine.generate.side_effect=generate
        execute(engine,task)
        report=json.loads(rows('SELECT report FROM learning_runs')[0]['report'])
        self.assertEqual([trial['passed'] for trial in report['practice_trials']],[1,2])
        self.assertEqual(report['candidate_instructions'],revision)

    def setUp(self):
        fixtures.FeatureTests.setUp(self)
        with connect() as db:
            db.execute('DELETE FROM learning_runs'); db.execute('DELETE FROM learning_sessions')
            db.execute("UPDATE settings SET value='false' WHERE key='learning_enabled'")
            db.execute("UPDATE settings SET value='' WHERE key='learning_session_id'")

    def tearDown(self):
        with connect() as db:
            db.execute("UPDATE settings SET value='false' WHERE key='learning_enabled'")
            db.execute('DELETE FROM learning_runs'); db.execute('DELETE FROM learning_sessions')

    def start(self):
        operate('chat_send', {'message':'Normal work must resume afterwards'}, True)
        mode = operate('learning_mode', {'enabled':True,'topic':'data-checks','minutes':5,'max_cycles':1}, True)
        epoch = rows('SELECT epoch FROM control')[0]['epoch']
        return operate('claim', {'epoch':epoch})['task']

    def model(self, task, improve=True, interrupt_at=None, lesson=LESSON):
        saved = json.loads(task['learning'])
        cases = {case['id']:case for case in evaluation_cases('data-checks',saved['variant'])+practice_cases('data-checks')}
        engine = Engine('unused','unused')
        calls = []
        def action(kind, payload, epoch):
            if kind=='fetch':
                raise ValueError('Network unavailable during this isolated test')
            return operate(kind,{**payload,'epoch':epoch})
        engine.action = Mock(side_effect=action)
        def generate(system,user,epoch,**kwargs):
            payload = json.loads(user); calls.append(payload)
            self.assertEqual(kwargs['temperature'],0)
            if interrupt_at and len(calls)==interrupt_at:
                raise Interrupted('Restart simulation')
            if 'instructions' in kwargs['schema']['properties']:
                # The candidate can study practice feedback, never the private
                # before/after exercise keys or baseline grades.
                self.assertNotIn('-eval-', user)
                self.assertNotIn('_expected', user)
                self.assertEqual(len(payload['practice']),2)
                for example in payload['practice']:
                    self.assertTrue(example['question'])
                    self.assertIn('checked_fields', example)
                    self.assertIn('-practice-', example['case_id'])
                return json.dumps({'instructions':lesson})
            self.assertNotIn('_expected', payload)
            case = cases[payload['id']]
            value = dict(case['_expected'])
            if case['_kind']=='data':
                value['error']='Invalid row' if not value['valid'] else ''
            else:
                value['reason']='Use the supported capability.'
            current = json.loads(rows('SELECT learning FROM tasks WHERE id=?',(task['id'],))[0]['learning'])
            before = not current.get('candidate_instructions')
            if improve and before and '-eval-' in case['id'] and case['id'].endswith('-1'):
                value['total'] = 999
            return json.dumps(value)
        engine.generate = Mock(side_effect=generate)
        return engine,calls

    def test_measured_lesson_is_used_in_normal_mode_after_session(self):
        task=self.start();engine,calls=self.model(task)
        execute(engine,task)
        result=rows('SELECT * FROM learning_runs')[0]
        report=json.loads(result['report'])
        self.assertEqual((report['baseline_passed'],report['candidate_passed']),(3,4))
        self.assertTrue(result['skill_id'])
        self.assertEqual(rows("SELECT value FROM settings WHERE key='learning_enabled'")[0]['value'],'false')
        initialize()
        with connect() as db:skills=select_skills(db,'Extract this data as JSON and check the total')
        learned=next(skill for skill in skills if skill['id']==result['skill_id'])
        self.assertEqual(learned['origin'],'measured_practice')
        self.assertIn(LESSON,learned['instructions'])
        self.assertEqual(learned['practice_evidence']['candidate_passed'],4)
        with connect() as db:unrelated=select_skills(db,'Explain the history of music')
        self.assertNotIn(result['skill_id'],[skill['id'] for skill in unrelated])
        epoch=rows('SELECT epoch FROM control')[0]['epoch']
        self.assertEqual(operate('claim',{'epoch':epoch})['task']['kind'],'chat')

    def test_equal_scores_report_no_improvement_without_new_skill(self):
        task=self.start();engine,_=self.model(task,improve=False)
        execute(engine,task)
        run=rows('SELECT * FROM learning_runs')[0];report=json.loads(run['report'])
        self.assertEqual((report['baseline_passed'],report['candidate_passed']),(4,4))
        self.assertFalse(report['promoted']);self.assertEqual(run['skill_id'],'')
        self.assertIn('No verified improvement',report['reason'])

    def test_local_only_reuses_offline_lessons_excluding_other_material(self):
        # Real owner guidance fills the shared budget. A short placeholder now
        # would leave much more room for the final owner skill than a full lesson.
        operate('skill', {'name':POLICY_NAME, 'instructions':'Choose tools carefully. '*100}, True)
        operate('skill', {'name':'Extract and validate data', 'instructions':'Owner practice example. '*100}, True)
        owner_tail = 'ZZ_END_OF_OWNER_LESSON'
        operate('skill', {'name':'Validate data and check totals',
                          'instructions':'Owner specific validation. '*70 + owner_tail}, True)
        old_lesson = None
        for label in ('First retained version', 'Replacement retained version'):
            lesson = (label+'. '+LESSON+' ')*5
            lesson = lesson[:1170].strip()
            task=self.start()
            with connect() as db: baseline=practice_context(db,'data-checks')
            engine,_=self.model(task, lesson=lesson)
            execute(engine,task)
            run=rows('SELECT * FROM learning_runs WHERE task_id=?',(task['id'],))[0]
            self.assertTrue(run['skill_id'])
            with connect() as db:
                final=practice_context(db,'data-checks')
            eval_calls=[call.args[0].split('Operating instructions:\n',1)[1] for call in engine.generate.call_args_list
                        if '-eval-' in json.loads(call.args[1]).get('id','')]
            self.assertEqual(eval_calls,[baseline]*4 + [final]*4)
            self.assertNotIn('Owner specific validation', final)
            self.assertNotIn('Choose tools carefully',baseline)
            saved=rows('SELECT instructions FROM skills WHERE id=?',(run['skill_id'],))[0]
            self.assertEqual(saved['instructions'],practice_instruction_text(lesson))
            if old_lesson:
                self.assertIn(old_lesson,baseline)
                self.assertNotIn(old_lesson,final)
            old_lesson=label

    def test_restart_resumes_saved_baseline_without_repeating_completed_case(self):
        task=self.start();engine,_=self.model(task,interrupt_at=2)
        with self.assertRaises(Interrupted):execute(engine,task)
        saved=json.loads(rows('SELECT learning FROM tasks WHERE id=?',(task['id'],))[0]['learning'])
        self.assertEqual(len(saved['baseline_progress']),1)
        with connect() as db:
            db.execute('UPDATE control SET epoch=epoch+1')
            db.execute("UPDATE tasks SET status='queued' WHERE id=?",(task['id'],))
        epoch=rows('SELECT epoch FROM control')[0]['epoch']
        resumed=operate('claim',{'epoch':epoch})['task']
        engine,calls=self.model(resumed)
        execute(engine,resumed)
        first=saved['baseline_progress'][0]['case_id']
        # The first baseline case appears once more only in candidate testing.
        self.assertEqual(sum(call.get('id')==first for call in calls),1)
        self.assertEqual(rows('SELECT status FROM learning_runs')[0]['status'],'completed')
