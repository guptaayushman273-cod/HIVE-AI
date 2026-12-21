import json
import unittest
import uuid
import test_guardian as fixtures
from test_guardian import operate, connect, rows, now
from hive.agent_registry import ensure_schema, consolidate, record_use

class AgentRegistryTests(unittest.TestCase):
    def setUp(self):
        fixtures.GuardianTests.setUp(self)
        with connect() as db:ensure_schema(db)

    def team(self,topic,tool='research',fmt='md',transform=None):
        goal='Research '+topic if tool=='research' else 'Help with '+topic
        sent=operate('submit',{'goal':goal},True);tid=sent['id']
        with connect() as db:db.execute("UPDATE tasks SET status='running' WHERE id=?",(tid,))
        instruction='Complete the assignment for '+topic
        strategy={'mode':'work','answer':'','reason':'Use the requested capability.','success_criteria':'Return the actual result.','knowledge_gaps':[],
                  'steps':[{'name':topic+' specialist','role':'custom role '+topic,'instructions':instruction,'tool':tool,'input':topic,'format':fmt}]}
        operate('strategy',{'task_id':tid,'epoch':0,'strategy':strategy})
        definitions=[{key:strategy['steps'][0][key] for key in ('name','role','instructions')},
                     {'name':'Reviewer for '+topic,'role':'review','instructions':'Check the result for '+topic}]
        if transform:definitions=transform(definitions)
        plan=operate('plan',{'task_id':tid,'epoch':0,'steps':definitions})['steps']
        return tid,plan

    def test_different_search_topics_reuse_same_researcher_and_reviewer(self):
        _,first=self.team('botany')
        _,second=self.team('network protocols')
        self.assertEqual([s['agent_id'] for s in first],[s['agent_id'] for s in second])
        self.assertEqual([s['selection'] for s in first],['created','created'])
        self.assertEqual([s['selection'] for s in second],['reused','reused'])
        self.assertEqual(second[0]['name'],'Research agent')
        self.assertEqual(second[0]['task_name'],'network protocols specialist')
        self.assertEqual(len(rows("SELECT * FROM agents WHERE status='active'")),2)

    def test_task_instructions_do_not_become_reusable_agent_knowledge(self):
        _,first=self.team('specific beetle population')
        _,second=self.team('different public records')
        agent=rows('SELECT * FROM agents WHERE id=?',(first[0]['agent_id'],))[0]
        self.assertNotIn('beetle',agent['instructions'])
        self.assertNotIn('public records',agent['instructions'])
        self.assertIn('specific beetle population',first[0]['instructions'])
        self.assertIn('different public records',second[0]['instructions'])

    def test_real_tool_capability_overrides_arbitrary_model_role_names(self):
        _,html=self.team('budget calculator',tool='write',fmt='html')
        _,python=self.team('local API',tool='write',fmt='py')
        _,other_html=self.team('interactive notes',tool='write',fmt='html')
        self.assertEqual(html[0]['capability'],'writing:html')
        self.assertEqual(python[0]['capability'],'writing:py')
        self.assertNotEqual(html[0]['agent_id'],python[0]['agent_id'])
        self.assertEqual(html[0]['agent_id'],other_html[0]['agent_id'])
        self.assertEqual(html[1]['agent_id'],python[1]['agent_id'])
        self.assertEqual(len(rows("SELECT * FROM agents WHERE status='active'")),3)

    def test_negative_feedback_preserves_identity_and_requires_review(self):
        _,first=self.team('first topic');aid=first[0]['agent_id']
        with connect() as db:db.execute('UPDATE agents SET score=-1 WHERE id=?',(aid,))
        _,second=self.team('second topic')
        self.assertEqual(aid,second[0]['agent_id'])
        self.assertEqual(rows('SELECT status FROM agents WHERE id=?',(aid,))[0]['status'],'needs_review')
        self.assertIn('feedback',second[0]['selection_reason'])
        self.assertEqual(second[0]['selection'],'reused')
        self.assertTrue(second[0]['review_required'])
        self.assertEqual(second[-1]['capability'],'review')
        _,third=self.team('third topic')
        self.assertEqual(second[0]['agent_id'],third[0]['agent_id'])
        self.assertTrue(third[0]['review_required'])
        self.assertEqual(len(rows('SELECT * FROM agents')),2)

    def test_agent_assignments_must_match_saved_strategy_and_include_review(self):
        mutations=[lambda definitions:definitions[:-1],lambda definitions:definitions+definitions[-1:],
                   lambda definitions:[{**definitions[0],'instructions':'Different work'},definitions[1]],
                   lambda definitions:[definitions[0],{**definitions[1],'role':'builder'}]]
        for index,mutate in enumerate(mutations):
            with self.subTest(mutation=index):
                with self.assertRaises(ValueError):self.team('subject '+str(index),transform=mutate)
                self.assertEqual(rows('SELECT * FROM agents'),[])

    def test_historical_duplicates_archive_without_rewriting_history(self):
        aids=[uuid.uuid4().hex for _ in range(2)];tid=uuid.uuid4().hex
        plan=[{'agent_id':aid,'name':'Old search '+str(i),'role':'research','instructions':'Find an old subject'} for i,aid in enumerate(aids)]
        encoded=json.dumps(plan)
        with connect() as db:
            for i,aid in enumerate(aids):
                db.execute('INSERT INTO agents(id,name,role,instructions,created,uses,score) VALUES(?,?,?,?,?,?,?)',(aid,'Old search '+str(i),'research','Old assignment',now(),i+2,1))
            db.execute('INSERT INTO tasks(id,goal,status,created,updated,plan,rating) VALUES(?,?,?,?,?,?,?)',(tid,'Old research','completed',now(),now(),encoded,1))
            result=consolidate(db)
        self.assertEqual(result,{'archived':1,'active':1})
        self.assertEqual(rows('SELECT plan FROM tasks WHERE id=?',(tid,))[0]['plan'],encoded)
        active=rows("SELECT * FROM agents WHERE status='active'")[0]
        alias=rows("SELECT * FROM agents WHERE status='archived'")[0]
        self.assertEqual(alias['canonical_id'],active['id'])
        self.assertEqual(active['uses'],5)
        self.assertEqual(active['score'],1)  # One owner rating, not two alias rewards.
        with connect() as db:
            self.assertEqual(consolidate(db)['archived'],0)
            record_use(db,alias['id'])
        self.assertEqual(rows('SELECT uses FROM agents WHERE id=?',(active['id'],))[0]['uses'],6)
        operate('rate',{'id':tid,'rating':-1},True)
        self.assertEqual(rows('SELECT score FROM agents WHERE id=?',(active['id'],))[0]['score'],-1)
        self.assertEqual(len(rows('SELECT * FROM agents')),2)

if __name__=='__main__':unittest.main()
