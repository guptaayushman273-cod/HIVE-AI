import json
import os
from pathlib import Path
import tempfile
import unittest
import uuid

# Isolate every test from the owner's real data and policy.
SANDBOX=tempfile.TemporaryDirectory(prefix='hive-guardian-tests-')
os.environ['HIVE_ROOT']=SANDBOX.name
os.environ['HIVE_ADMIN_KEY']='test-admin-secret'
os.environ['HIVE_WORKER_KEY']='test-worker-secret'
config=json.loads((Path(__file__).resolve().parents[1]/'config.json').read_text())
(Path(SANDBOX.name)/'config.json').write_text(json.dumps(config))
from hive.common import initialize, connect, rows, now
from hive.guardian import operate, control

class GuardianTests(unittest.TestCase):
    def setUp(self):
        initialize()
        with connect() as db:
            for table in ('messages','memories','tasks','agents','skills','events','chats'):
                db.execute('DELETE FROM '+table)
            db.execute("UPDATE control SET mode='ready',epoch=0")
    def task(self):
        # These compatibility tests exercise historical legacy tasks. Public
        # submission now creates adaptive chat tasks (covered in FeatureTests).
        tid=uuid.uuid4().hex
        with connect() as db:
            db.execute('INSERT INTO tasks(id,goal,status,created,updated,epoch) VALUES(?,?,?,?,?,?)',(tid,'Explain a queue','queued',now(),now(),0))
        operate('claim',{'epoch':0})
        return {'task_id':tid,'epoch':0}
    def plan(self,lease):
        return operate('plan',{**lease,'steps':[{'name':'Queue analyst','role':'analysis','instructions':'Explain clearly'}]})['steps']
    def complete(self):
        lease=self.task(); steps=self.plan(lease)
        output={'name':steps[0]['name'],'agent_id':steps[0]['agent_id'],'output':'A queue holds pending work.'}
        operate('checkpoint',{**lease,'outputs':[output]})
        operate('finish',{**lease,'result':output['output'],'sources':[]})
        return lease
    def learning_task(self, invalid=False):
        from test_learning import example
        lesson,answers,review,sources=example()
        if invalid: lesson['concepts'][0]['quote']='Fabricated quotation with no supporting source.'
        lease=self.task()
        steps=operate('plan',{**lease,'steps':[{'name':str(i),'role':'learning' if i==0 else 'assessment','instructions':'Learn from evidence'} for i in range(3)]})['steps']
        outputs=[]
        for step,value in zip(steps,(lesson,answers,review)):
            outputs.append({'agent_id':step['agent_id'],'name':step['name'],'output':json.dumps(value)})
            operate('checkpoint',{**lease,'outputs':outputs.copy(),'sources':sources})
        return lease,{'lesson':lesson,'answers':answers,'review':review}
    def test_learning_survives_reopen_and_reject_excludes_reuse(self):
        from hive.engine import Engine
        lease,record=self.learning_task()
        operate('finish',{**lease,'result':'unused','learning':record})
        initialize()
        engine=Engine('test','test')
        memory=engine.memory('agent tools recovery')[0]
        self.assertEqual(memory['trust'],'retained')
        self.assertIn('provisional',memory['content'])
        self.assertTrue(json.loads(rows('SELECT learning FROM tasks')[0]['learning'])['assessment']['checks_passed'])
        next_lease=self.task()
        operate('memory_used',{**next_lease,'ids':[memory['id']]})
        self.assertEqual(json.loads(rows('SELECT reused_memory FROM tasks WHERE id=?',(next_lease['task_id'],))[0]['reused_memory']),[memory['id']])
        operate('memory_review',{'id':memory['id'],'status':'rejected'},True)
        self.assertEqual(engine.memory('agent tools recovery'),[])
        with self.assertRaises(ValueError): operate('memory_used',{**next_lease,'ids':[memory['id']]})
    def test_invalid_learning_is_saved_but_not_reused(self):
        from hive.engine import Engine
        lease,record=self.learning_task(invalid=True)
        record['assessment']={'checks_passed':True}
        operate('finish',{**lease,'result':'unused','learning':record})
        self.assertEqual(rows('SELECT status FROM memories')[0]['status'],'unreviewed')
        self.assertEqual(Engine('test','test').memory('agent tools'),[])
    def test_learning_cannot_replace_checkpointed_evidence(self):
        lease,record=self.learning_task()
        record['lesson']['topic']='Changed after assessment'
        with self.assertRaises(ValueError): operate('finish',{**lease,'result':'unused','learning':record})

    def test_stop_blocks_old_lease_after_resume(self):
        lease=self.task()
        operate('control',{'mode':'stopped'},True)
        with self.assertRaises(PermissionError): self.plan(lease)
        operate('control',{'mode':'ready'},True)
        with self.assertRaises(PermissionError): self.plan(lease)
        self.assertEqual(rows('SELECT status FROM tasks')[0]['status'],'cancelled')
    def test_pause_preserves_lease_and_checkpoint(self):
        lease=self.task(); self.plan(lease)
        operate('control',{'mode':'paused'},True)
        with self.assertRaises(PermissionError): operate('audit',{**lease,'message':'blocked'})
        operate('control',{'mode':'ready'},True)
        self.assertTrue(operate('audit',{**lease,'message':'resumed'})['ok'])
    def test_worker_cannot_resume_or_submit(self):
        for kind,payload in [('control',{'mode':'ready'}),('submit',{'goal':'unauthorized'})]:
            with self.assertRaises(PermissionError): operate(kind,{**payload,'epoch':0})
    def test_agent_budget_enforced(self):
        lease=self.task()
        with self.assertRaises(ValueError):
            operate('plan',{**lease,'steps':[{'name':'x','role':'y','instructions':'z'}]*5})
        self.assertEqual(len(rows('SELECT * FROM agents')),0)
    def test_unknown_tool_denied(self):
        with self.assertRaises(PermissionError): operate('run_shell',{**self.task(),'command':'anything'})
    def test_calculator_handles_arithmetic_and_denies_code(self):
        lease=self.task()
        self.assertEqual(operate('calculate',{**lease,'expression':'12*8-19'})['answer'],77)
        for value in ["__import__('os')",'10**1000000','[1,2]', 'float(1)', '1e999']:
            with self.assertRaises((ValueError,SyntaxError)):
                operate('calculate',{**lease,'expression':value})
    def test_final_answer_is_saved_inside_task_artifact_directory(self):
        from hive.common import ROOT
        lease=self.complete()
        self.assertTrue((ROOT/'artifacts'/lease['task_id']/'answer.md').exists())
    def test_fetch_policy_rejects_local_and_unapproved_urls(self):
        lease=self.task()
        for url in ['http://docs.python.org','https://127.0.0.1/','https://evil.example/','https://docs.python.org:8080/','https://user:pass@docs.python.org/']:
            with self.assertRaises(PermissionError): operate('fetch',{**lease,'url':url})
    def test_memory_requires_explicit_owner_review(self):
        lease=self.complete(); memory=rows('SELECT * FROM memories')[0]
        self.assertEqual(memory['status'],'unreviewed')
        with self.assertRaises(PermissionError): operate('memory_review',{**lease,'id':memory['id'],'status':'approved'})
        operate('memory_review',{'id':memory['id'],'status':'approved'},True)
        self.assertEqual(rows('SELECT status FROM memories')[0]['status'],'approved')
    def test_retrieval_excludes_unreviewed_and_rejected_memory(self):
        from hive.engine import Engine
        self.complete(); engine=Engine('test','test')
        self.assertEqual(engine.memory('Explain queue work'),[])
        memory=rows('SELECT id FROM memories')[0]
        operate('memory_review',{'id':memory['id'],'status':'approved'},True)
        self.assertEqual(len(engine.memory('Explain queue work')),1)
        operate('memory_review',{'id':memory['id'],'status':'rejected'},True)
        self.assertEqual(engine.memory('Explain queue work'),[])
    def test_checkpoints_cannot_rewrite_prior_work(self):
        lease=self.task(); self.plan(lease)
        operate('checkpoint',{**lease,'outputs':[{'output':'first'}]})
        with self.assertRaises(ValueError): operate('checkpoint',{**lease,'outputs':[{'output':'changed'}]})
    def test_checkpoint_persists_fetched_evidence(self):
        lease=self.task(); self.plan(lease)
        evidence=[{'url':'https://docs.python.org/3/library/queue.html','text':'Example test evidence','retrieved':'test'}]
        operate('checkpoint',{**lease,'outputs':[{'output':'summary'}],'sources':evidence})
        from hive.warehouse import hydrate
        refs=json.loads(rows('SELECT sources FROM tasks WHERE id=?',(lease['task_id'],))[0]['sources'])
        self.assertNotIn('text',refs[0])
        self.assertEqual(hydrate(refs)[0]['text'],evidence[0]['text'])
    def test_finish_rejects_incomplete_work(self):
        lease=self.task(); self.plan(lease)
        with self.assertRaises(ValueError): operate('finish',{**lease,'result':'fake','sources':[]})
    def test_rating_is_idempotent_and_reversible(self):
        lease=self.complete()
        for _ in range(2): operate('rate',{'id':lease['task_id'],'rating':1},True)
        self.assertEqual(rows('SELECT score FROM agents')[0]['score'],1)
        operate('rate',{'id':lease['task_id'],'rating':-1},True)
        self.assertEqual(rows('SELECT score FROM agents')[0]['score'],-1)
    def test_skill_version_history(self):
        for text in ('first','improved'):
            operate('skill',{'name':'Evidence','instructions':text},True)
        skills=rows('SELECT version,status FROM skills ORDER BY version')
        self.assertEqual(skills,[{'version':1,'status':'archived'},{'version':2,'status':'approved'}])

class RuntimeControlTests(unittest.TestCase):
    def test_delayed_resume_cannot_override_stop(self):
        import threading
        from unittest.mock import Mock
        from hive.app import Runtime
        runtime=Runtime(); runtime.owner=Mock(return_value={'mode':'stopped'})
        runtime.stop_model=Mock()
        began=threading.Event(); release=threading.Event(); errors=[]
        def loading(ticket): began.set(); release.wait(3)
        runtime.start_model=loading
        def resume():
            try: runtime.change_mode('ready')
            except ValueError as e: errors.append(str(e))
        thread=threading.Thread(target=resume); thread.start()
        self.assertTrue(began.wait(2))
        runtime.change_mode('stopped'); release.set(); thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(runtime.owner.call_args_list[0].args,('control',{'mode':'stopped'}))
        self.assertEqual(runtime.owner.call_count,1)
        self.assertTrue(errors)

if __name__=='__main__': unittest.main(verbosity=2)
