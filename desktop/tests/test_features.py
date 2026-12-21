import json
import time
import unittest
from unittest.mock import Mock
from test_guardian import operate, control, initialize, connect, rows
from hive.warehouse import pack, hydrate
from hive.engine import Engine, BackgroundYield
from hive.features import website_path

class FeatureTests(unittest.TestCase):
    def setUp(self):
        initialize()
        with connect() as db:
            for table in ('messages','memories','tasks','agents','skills','events','source_locations','documents','chats'):db.execute('DELETE FROM '+table)
            db.execute("UPDATE control SET mode='ready',epoch=0")
            db.execute("UPDATE settings SET value='0' WHERE key IN ('last_interaction','last_background')")
            db.execute("UPDATE settings SET value='true' WHERE key='idle_enabled'")
    def chat(self,text='Explain sets'):
        result=operate('chat_send',{'message':text},True)
        task=operate('claim',{'epoch':0})['task']
        return result,{'task_id':task['id'],'epoch':0}
    def test_direct_chat_needs_no_source_or_agent_and_persists(self):
        result,lease=self.chat()
        operate('route',{**lease,'route':'chat'})
        operate('finish',{**lease,'result':'A set is a collection of distinct elements.','sources':[]})
        initialize()
        self.assertEqual([m['role'] for m in rows('SELECT role FROM messages ORDER BY created')],['user','assistant'])
        self.assertEqual(rows('SELECT * FROM agents'),[])
        self.assertEqual(rows('SELECT * FROM memories'),[])
    def test_task_form_uses_same_adaptive_chat_path(self):
        result=operate('submit',{'goal':'Create a clickable game'},True)
        task=operate('claim',{'epoch':0})['task']
        self.assertEqual(result['id'],result['task_id'])
        self.assertEqual(task['id'],result['id'])
        self.assertEqual(task['kind'],'chat')
        self.assertEqual(task['chat_id'],result['chat_id'])
        self.assertEqual(task['route'],'')
        self.assertEqual(rows('SELECT content FROM messages')[0]['content'],'Create a clickable game')
        operate('control',{'mode':'stopped'},True)
        with self.assertRaises(PermissionError):operate('submit',{'goal':'Create another game'},True)
    def test_ordinary_chat_controller_does_not_research(self):
        from hive.brain import execute
        result,lease=self.chat('Find the intersection of A={1,2,3} and B={2,3,4}.')
        task=rows('SELECT * FROM tasks WHERE id=?',(lease['task_id'],))[0]
        engine=Engine('x','y');engine.generate=Mock(return_value=json.dumps({'mode':'answer','answer':'{2,3}','reason':'Basic mathematics','success_criteria':'Correct intersection','knowledge_gaps':[],'steps':[]}))
        engine.action=Mock(side_effect=lambda kind,payload,epoch:operate(kind,{**payload,'epoch':epoch}))
        execute(engine,task)
        actions=[call.args[0] for call in engine.action.call_args_list]
        self.assertEqual(actions,['strategy','memory_used','finish'])
        self.assertEqual(engine.generate.call_count,1)
    def test_reference_selection_uses_exact_existing_excerpt(self):
        from hive.brain import store_reference
        result,lease=self.chat('Research HTML')
        task=rows('SELECT * FROM tasks WHERE id=?',(lease['task_id'],))[0]
        with connect() as db:refs=pack(db,[{'url':'https://docs.python.org/a','text':'HTML **elements** describe the structure of a web document. Another sentence provides additional details.','retrieved':'today'}])
        engine=Engine('x','y');engine.generate=Mock(return_value=json.dumps({'title':'HTML structure','summary':'HTML elements describe document structure; this is a source-linked reference.','excerpt_id':'0'}))
        engine.action=Mock(side_effect=lambda kind,payload,epoch:operate(kind,{**payload,'epoch':epoch}))
        ids=store_reference(engine,task,hydrate(refs))
        self.assertEqual(len(ids),1)
        self.assertIn('HTML **elements**',rows('SELECT content FROM memories')[0]['content'])
    def test_local_training_round(self):
        from hive.common import DATA
        from hive.local_web import load,save,train,hint
        from hive.brain import execute
        from unittest.mock import patch
        p=DATA/'web_local_v2.z'
        save(p,train())
        self.assertTrue(operate('idle_tick',{'epoch':0})['scheduled'])
        t=operate('claim',{'epoch':0})['task']
        e=Engine('x','y')
        e.action=lambda kind,payload,epoch:operate(kind,dict(payload,epoch=epoch))
        with patch('hive.guardian.requests.get') as get:
            with self.assertRaises(PermissionError):
                e.action('fetch',dict(task_id=t['id'],url='https://github.com/'),0)
            execute(e,t)
            get.assert_not_called()
        self.assertEqual(load(p)['round'],2)
        self.assertTrue(hint('Build mobile layout'))
        self.assertEqual(rows('select status from tasks')[0]['status'],'completed')

    def test_idle_yields_and_foreground_has_priority(self):
        background=operate('idle_tick',{'epoch':0})
        self.assertTrue(background['scheduled'])
        task=operate('claim',{'epoch':0})['task']
        self.assertEqual(task['kind'],'background')
        chat=operate('chat_send',{'message':'Hello'},True)
        engine=Engine('x','y');engine.current_background=True;engine.control=Mock(return_value=control())
        with self.assertRaises(BackgroundYield):engine.guard(0)
        operate('yield_background',{'task_id':task['id'],'epoch':0})
        self.assertEqual(operate('claim',{'epoch':0})['task']['id'],chat['task_id'])
    def test_idle_toggle_activity_and_daily_budget(self):
        operate('presence',{},True)
        self.assertFalse(operate('idle_tick',{'epoch':0})['scheduled'])
        with connect() as db:db.execute("UPDATE settings SET value='0' WHERE key='last_interaction'")
        operate('idle_settings',{'enabled':False},True)
        self.assertFalse(operate('idle_tick',{'epoch':0})['scheduled'])
        with connect() as db:
            db.execute("UPDATE settings SET value='true' WHERE key='idle_enabled'")
            db.execute("UPDATE settings SET value='0' WHERE key='last_interaction'")
        for _ in range(4):
            self.assertTrue(operate('idle_tick',{'epoch':0})['scheduled'])
            with connect() as db:
                db.execute("UPDATE tasks SET status='completed'")
                db.execute("UPDATE settings SET value='0' WHERE key='last_background'")
        self.assertFalse(operate('idle_tick',{'epoch':0})['scheduled'])
    def test_shared_sources_deduplicate_and_agent_deletion_preserves_knowledge(self):
        result,lease=self.chat('Research agents')
        text='An agent uses tools and instructions to work toward a goal.'
        with connect() as db:
            first=pack(db,[{'url':'https://docs.python.org/a','text':text,'retrieved':'today'}])[0]
            pack(db,[{'url':'https://docs.python.org/b','text':text,'retrieved':'today'}])
        self.assertEqual(len(rows('SELECT * FROM documents')),1)
        note={**lease,'document_id':first['document_id'],'quote':text,'title':'Agent tools','summary':'Agents use bounded tools and instructions; their output still needs review.'}
        memory=operate('knowledge_store',note)
        self.assertEqual(operate('knowledge_store',note)['id'],memory['id'])
        self.assertEqual(len(rows('SELECT * FROM memories')),1)
        operate('route',{**lease,'route':'research'})
        plan=operate('plan',{**lease,'steps':[{'name':'Reader','role':'research','instructions':'Read sources'}]})['steps']
        aid=plan[0]['agent_id']
        with self.assertRaises(ValueError):operate('agent_delete',{'id':aid},True)
        operate('checkpoint',{**lease,'outputs':[{'output':'Read source'}],'sources':[first]})
        operate('finish',{**lease,'result':'Research completed'})
        operate('agent_delete',{'id':aid},True)
        self.assertEqual(rows('SELECT * FROM agents'),[])
        self.assertEqual(Engine('x','y').memory('agent tools')[0]['id'],memory['id'])
        operate('memory_review',{'id':memory['id'],'status':'rejected'},True)
        self.assertEqual(operate('knowledge_store',{**note,'task_id':self.chat('Again')[1]['task_id']})['status'],'rejected')
        self.assertEqual(Engine('x','y').memory('agent tools'),[])
    def test_reference_requires_matching_quote(self):
        result,lease=self.chat()
        with connect() as db:ref=pack(db,[{'url':'https://docs.python.org/a','text':'Some actual evidence about Python sets.','retrieved':'today'}])[0]
        with self.assertRaises(ValueError):operate('knowledge_store',{**lease,'document_id':ref['document_id'],'quote':'A made up quotation that was not retrieved.','title':'Sets','summary':'A sufficiently long but unsupported explanation.'})
    def test_unrelated_agent_reference_is_not_used_for_study_research(self):
        sent,lease=self.chat()
        with connect() as db:
            db.execute("INSERT INTO memories(id,task_id,content,sources,status,created) VALUES('irrelevant',?,'Agent tools, specialist instructions and website creation. Source-backed explanation of agents.','[]','approved','today')",(lease['task_id'],))
        self.assertEqual(Engine('x','y').memory('Research spaced repetition and give me a source-backed explanation for exam study. Identify missing information and decide which specialists or tools are useful. Do not create a website.'),[])
    def test_website_tool_is_bounded_and_requires_correct_route(self):
        result,lease=self.chat('Build a website')
        html='<!doctype html><html><head><title>Example</title></head><body><h1>Hello from the local website</h1><p>This is a test.</p></body></html>'
        with self.assertRaises(PermissionError):operate('write_website',{**lease,'html':html})
        operate('route',{**lease,'route':'website'})
        saved=operate('write_website',{**lease,'html':html})
        self.assertEqual(website_path(lease['task_id']).read_text(),html)
        with self.assertRaises(ValueError):operate('write_website',{**lease,'html':html.replace('</body>','<script src="https://outside.example/x.js"></script></body>')})
        with self.assertRaises(ValueError):website_path('../escape')
    def test_warehouse_migration_removes_legacy_duplicate_text(self):
        result,lease=self.chat()
        evidence=[{'url':'https://docs.python.org/a','text':'A shared document containing a reusable explanation.','retrieved':'today'}]
        with connect() as db:db.execute('UPDATE tasks SET sources=? WHERE id=?',(json.dumps(evidence),lease['task_id']))
        initialize();refs=json.loads(rows('SELECT sources FROM tasks')[0]['sources'])
        self.assertNotIn('text',refs[0]);self.assertEqual(hydrate(refs)[0]['text'],evidence[0]['text'])

if __name__=='__main__':unittest.main()
