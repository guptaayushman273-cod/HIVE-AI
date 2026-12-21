import json
import time
import unittest
from unittest.mock import patch
import test_features as fixtures
from test_guardian import operate, control, initialize, connect, rows
from hive import learning_mode
from hive.learning_exercises import evaluation_cases, practice_cases, TOPICS


class LearningModeTests(unittest.TestCase):
    def setUp(self):
        fixtures.FeatureTests.setUp(self)
        with connect() as db:
            db.execute("UPDATE settings SET value='false' WHERE key='learning_enabled'")
            db.execute("UPDATE settings SET value='' WHERE key='learning_session_id'")
            db.execute('DELETE FROM learning_runs')
            db.execute('DELETE FROM learning_sessions')

    def tearDown(self):
        with connect() as db:
            db.execute("UPDATE settings SET value='false' WHERE key='learning_enabled'")
            db.execute("UPDATE settings SET value='' WHERE key='learning_session_id'")

    def start(self, **options):
        snapshot=operate('learning_mode', {'enabled':True,'topic':'agent-use','max_cycles':1,**options}, True)
        epoch=control()['epoch']
        task=operate('claim',{'epoch':epoch})['task']
        return snapshot, task, {'task_id':task['id'],'epoch':epoch}

    def progress(self, lease, **details):
        return operate('learning_progress',{**lease,'phase':'testing','note':'Saved practice progress','details':details})['state']

    def records(self, cases, correct=True):
        result=[]
        for case in cases:
            value={**case['_expected'],'reason':'Follow the available task tools.'} if correct else {}
            result.append({'case_id':case['id'],'response':value})
        return result

    def prepare_report(self, task, lease, before=False, after=True):
        state=json.loads(task['learning']);cases=evaluation_cases(state['topic'],state['variant'])
        baseline=self.records(cases,before);candidate=self.records(cases,after)
        self.progress(lease,base_instructions='Use only the owner-authorized supported tools.',candidate_base_instructions='')
        self.progress(lease,baseline_progress=baseline)
        self.progress(lease,baseline=baseline)
        state=self.progress(lease,practice=self.records(practice_cases(state['topic'])))
        lesson='Choose a direct answer for ordinary questions. Reuse the matching supported tool agent only when actual work is required.'
        self.progress(lease,candidate_instructions=lesson)
        self.progress(lease,candidate_progress=candidate)
        return {'topic':state['topic'],'variant':state['variant'],'candidate_instructions':lesson,
                'baseline':baseline,'candidate':candidate,'practice':state['practice']}

    def test_entry_holds_existing_task_without_losing_work_and_exit_resumes(self):
        sent=operate('chat_send',{'message':'Explain a queue'},True)
        ordinary=operate('claim',{'epoch':0})['task']
        with connect() as db:
            db.execute("UPDATE tasks SET plan=?,outputs=?,artifact=? WHERE id=?",('[{"name":"saved"}]','[{"output":"durable"}]','saved-file',ordinary['id']))
        before=rows('SELECT plan,outputs,artifact FROM tasks WHERE id=?',(ordinary['id'],))[0]
        snapshot,learning,lease=self.start()
        self.assertTrue(snapshot['enabled']);self.assertEqual(learning['kind'],'self_learning')
        self.assertEqual(rows('SELECT status FROM tasks WHERE id=?',(ordinary['id'],))[0]['status'],'queued')
        self.assertEqual(rows('SELECT plan,outputs,artifact FROM tasks WHERE id=?',(ordinary['id'],))[0],before)
        for kind,payload in [('chat_send',{'message':'New message'}),('submit',{'goal':'Another task'}),('retry_task',{'id':ordinary['id']})]:
            with self.assertRaises(PermissionError):operate(kind,payload,True)
        with self.assertRaises(PermissionError):operate('audit',{'task_id':ordinary['id'],'epoch':0,'message':'old lease'})
        exited=operate('learning_mode',{'enabled':False},True)
        self.assertFalse(exited['enabled'])
        with self.assertRaises(PermissionError):operate('audit',{**lease,'message':'old learning lease'})
        resumed=operate('claim',{'epoch':control()['epoch']})['task']
        self.assertEqual(resumed['id'],sent['task_id'])
        self.assertEqual(json.loads(resumed['outputs']),[{'output':'durable'}])

    def test_learning_cannot_use_normal_mutating_tools(self):
        _,_,lease=self.start()
        for kind in ('write_result','write_website','create_folder','strategy','plan','calculate','finish','knowledge_store'):
            with self.subTest(kind=kind),self.assertRaises(PermissionError):operate(kind,lease)
        self.assertFalse(operate('idle_tick',{'epoch':lease['epoch']})['scheduled'])

    def test_local_only_denies_all_training_network_and_fake_provenance(self):
        _,task,lease=self.start()
        with patch('hive.guardian.requests.get') as get:
            for kind in ('fetch','search'):
                with self.assertRaises(PermissionError):
                    operate(kind,{**lease,'url':'https://github.com/','query':'data'})
            get.assert_not_called()
        report=self.prepare_report(task,lease)
        report['sources']=[{'url':'https://fabricated.invalid','document_id':'fake'}]
        result=operate('learning_finish',{**lease,'report':report})
        self.assertEqual(result['report']['sources'],[])

    def test_deadline_commits_expiry_even_when_stale_worker_is_rejected(self):
        _,task,lease=self.start()
        with connect() as db:db.execute('UPDATE learning_sessions SET deadline=?',(time.time()-1,))
        with self.assertRaises(PermissionError):operate('audit',{**lease,'message':'past deadline'})
        self.assertFalse(control()['learning_enabled'])
        self.assertEqual(rows('SELECT status FROM learning_sessions')[0]['status'],'time_limit')
        self.assertEqual(rows('SELECT status FROM learning_runs')[0]['status'],'time_limit')
        self.assertEqual(rows('SELECT status FROM tasks WHERE id=?',(task['id'],))[0]['status'],'cancelled')

    def test_pause_stop_and_restart_keep_consistent_mode(self):
        operate('control',{'mode':'paused'},True)
        _,task,lease=self.start()
        self.assertEqual(control()['mode'],'ready')
        self.progress(lease,base_instructions='Preserve this baseline context.')
        initialize()
        self.assertTrue(control()['learning_enabled'])
        self.assertIn('base_instructions',json.loads(rows('SELECT learning FROM tasks WHERE id=?',(task['id'],))[0]['learning']))
        operate('learning_mode',{'enabled':False},True)
        self.assertEqual(control()['mode'],'paused')
        operate('control',{'mode':'ready'},True)
        self.start()
        operate('control',{'mode':'locked'},True)
        self.assertFalse(control()['learning_enabled'])
        self.assertEqual(control()['mode'],'locked')
        with self.assertRaises(PermissionError):operate('learning_mode',{'enabled':True},True)

    def test_options_are_bounded_and_enable_is_idempotent(self):
        for options in ({'minutes':1},{'minutes':61},{'max_cycles':0},{'max_cycles':7},{'topic':'anything'},{'minutes':True}):
            with self.subTest(options=options),self.assertRaises(ValueError):operate('learning_mode',{'enabled':True,**options},True)
        first,_,_=self.start()
        second=operate('learning_mode',{'enabled':True},True)
        self.assertEqual(first['session']['id'],second['session']['id'])
        self.assertEqual(len(rows('SELECT * FROM learning_runs')),1)

    def test_progress_is_append_only_and_candidate_is_frozen(self):
        _,task,lease=self.start();state=json.loads(task['learning'])
        with self.assertRaises(ValueError):self.progress(lease,baseline_progress=self.records(evaluation_cases(state['topic'],state['variant']))[:1])
        report=self.prepare_report(task,lease)
        for details in ({'base_instructions':'Change the baseline'}, {'candidate_base_instructions':'Change the counterpart'}, {'baseline_progress':[]}, {'practice':[]},
                        {'candidate_instructions':report['candidate_instructions']+' Changed.'}, {'candidate_progress':[]}):
            with self.subTest(details=details),self.assertRaises(ValueError):self.progress(lease,**details)

    def test_forged_scores_do_not_promote_and_cycle_limit_exits(self):
        _,task,lease=self.start();report=self.prepare_report(task,lease,before=False,after=False)
        report.update(promotable=True,baseline_passed=0,candidate_passed=100,total=100,sources=[{'url':'https://invented.invalid'}])
        result=operate('learning_finish',{**lease,'report':report})
        self.assertFalse(result['report']['promotable']);self.assertFalse(result['report']['promoted'])
        self.assertEqual(result['report']['candidate_passed'],0);self.assertEqual(result['report']['sources'],[])
        self.assertEqual(rows("SELECT * FROM skills WHERE id LIKE 'hive-practice-%'"),[])
        self.assertFalse(control()['learning_enabled'])
        self.assertEqual(rows('SELECT status FROM learning_sessions')[0]['status'],'completed')

    def test_verified_improvement_persists_as_normal_mode_skill(self):
        _,task,lease=self.start();report=self.prepare_report(task,lease)
        result=operate('learning_finish',{**lease,'report':report})
        self.assertTrue(result['report']['promoted']);self.assertTrue(result['skill_id'].startswith('hive-practice-'))
        initialize()
        saved=rows('SELECT * FROM skills WHERE id=?',(result['skill_id'],))[0]
        self.assertEqual(saved['status'],'approved');self.assertIn(report['candidate_instructions'],saved['instructions'])
        self.assertEqual((result['report']['baseline_passed'],result['report']['candidate_passed']),(0,4))

    def test_owner_edited_skill_is_not_replaced_by_autonomous_promotion(self):
        name=TOPICS['agent-use']['skill_name']
        operate('skill',{'name':name,'instructions':'Owner instructions must remain preserved.'},True)
        _,task,lease=self.start();report=self.prepare_report(task,lease)
        result=operate('learning_finish',{**lease,'report':report})
        self.assertTrue(result['report']['promotable']);self.assertFalse(result['report']['promoted'])
        self.assertEqual(rows('SELECT instructions,status FROM skills WHERE name=?',(name,)),[{'instructions':'Owner instructions must remain preserved.','status':'approved'}])

    def test_changed_assessment_report_is_rejected(self):
        _,task,lease=self.start();report=self.prepare_report(task,lease)
        report['candidate'][0]['response']={'fake':True}
        with self.assertRaisesRegex(ValueError,'saved assessment'):operate('learning_finish',{**lease,'report':report})

    def test_failed_cycle_advances_with_no_false_improvement(self):
        _,task,lease=self.start(topic='auto',max_cycles=2)
        result=operate('fail',{**lease,'error':'Model output failed'})
        self.assertFalse(result['report']['promotable']);self.assertTrue(control()['learning_enabled'])
        second=operate('claim',{'epoch':control()['epoch']})['task']
        self.assertNotEqual(second['id'],task['id'])
        self.assertNotEqual(json.loads(second['learning'])['topic'],json.loads(task['learning'])['topic'])
        operate('fail',{'task_id':second['id'],'epoch':second['epoch'],'error':'Second failure'})
        self.assertFalse(control()['learning_enabled'])
        self.assertEqual(rows('SELECT completed_cycles FROM learning_sessions')[0]['completed_cycles'],2)
