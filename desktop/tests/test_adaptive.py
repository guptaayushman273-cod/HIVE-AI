import json
from unittest.mock import Mock, patch
import unittest
import test_features as fixtures
from test_guardian import operate, rows
from hive.adaptive import artifact_requested, validate_strategy, execute
from hive.engine import Engine

class AdaptiveTests(unittest.TestCase):
    def test_research_preserves_owner_source_when_planner_query_drifts(self):
        _,lease=self.chat('Research queues at https://docs.python.org/3/library/queue.html then explain the result')
        task=rows('SELECT * FROM tasks WHERE id=?',(lease['task_id'],))[0]
        strategy=self.strategy();strategy['steps']=[{'name':'Read','role':'research','instructions':'Read the source','tool':'research','input':'unrelated mergers','format':'txt'}]
        review={'findings':'No sources available','met_criteria':False,'gaps':['Read failed'],'answer':'No source evidence available.'}
        engine=Engine('x','y');engine.action=Mock(side_effect=lambda kind,payload,epoch:operate(kind,{**payload,'epoch':epoch}));engine.generate=Mock(side_effect=[json.dumps(strategy),json.dumps(review)])
        with patch('hive.brain.collect',return_value=([],[])) as collect:
            execute(engine,task)
        self.assertEqual(collect.call_args.args[2],'https://docs.python.org/3/library/queue.html')
    def test_explicit_research_uses_known_capability_but_compound_tasks_still_plan(self):
        from hive.adaptive import explicit_research_strategy
        plan=explicit_research_strategy('Research abstract classes. Do not create a file.')
        self.assertEqual(plan['steps'][0]['tool'],'research')
        self.assertIsNone(explicit_research_strategy('Research classes, then save a report.'))
        self.assertIsNone(explicit_research_strategy('Research classes offline.'))
        self.assertFalse(artifact_requested('Create a folder named notes. Do not create a file.'))
    setUp=fixtures.FeatureTests.setUp
    chat=fixtures.FeatureTests.chat
    def team(self,lease):
        entries=[{k:s[k] for k in ('name','role','instructions')} for s in self.strategy()['steps']]
        entries.append({'name':'Outcome reviewer','role':'review','instructions':'Review the actual results.'})
        return operate('plan',{**lease,'steps':entries})['steps']
    def checkpoints(self,lease,plan,value):
        outputs=[]
        for step in plan:
            outputs.append({'agent_id':step['agent_id'],'name':step['name'],'output':json.dumps(value)})
            operate('checkpoint',{**lease,'outputs':list(outputs)})
    def test_blank_redundant_write_input_uses_instructions(self):
        plan=self.strategy();plan['steps']=plan['steps'][1:];plan['steps'][0]['input']=''
        checked=validate_strategy(plan,'Save my study plan')
        self.assertEqual(checked['steps'][0]['input'],checked['steps'][0]['instructions'])
    def test_one_website_combines_duplicate_html_assignments(self):
        plan=self.strategy()
        step={**plan['steps'][1],'format':'html'}
        plan['steps']=[dict(step),dict(step),dict(step)]
        checked=validate_strategy(plan,'Create a website for 35 people with search and reset')
        self.assertEqual(len(checked['steps']),1)
        self.assertIn('35 people',checked['steps'][0]['input'])
        self.assertEqual(checked['steps'][0]['format'],'html')
    def test_consolidation_does_not_merge_separate_or_different_files(self):
        for goal,fmt in [('Create two separate HTML files','html'),('Create a website and API','py')]:
            plan=self.strategy();step={**plan['steps'][1],'format':'html'}
            plan['steps']=[dict(step),{**step,'format':fmt}]
            with self.assertRaisesRegex(ValueError,'Only one final file'):
                validate_strategy(plan,goal)
    def test_software_creation_cannot_be_a_markdown_description(self):
        plan=self.strategy()
        with self.assertRaisesRegex(ValueError,'actual html or py'):
            validate_strategy(plan,'create a tick, tack , toe game')
        plan['steps'][1]['format']='html'
        self.assertEqual(validate_strategy(plan,'create a game')['steps'][1]['format'],'html')
    def test_invalid_planner_field_identifies_step_for_repair(self):
        plan=self.strategy();plan['steps'][0]['input']=''
        with self.assertRaisesRegex(ValueError,'Step 1: input'):
            validate_strategy(plan,'Calculate my budget')
    def test_markdown_internal_code_fence_is_preserved(self):
        from hive.adaptive import unwrap_file
        text='# Notes\n```python\nprint(1)\n```'
        self.assertEqual(unwrap_file(text),text)
        self.assertEqual(unwrap_file('```json\n{"a":1}\n```'),'{"a":1}')
    def strategy(self):
        return {'mode':'work','answer':'','reason':'Calculate the budget and save a plan.','success_criteria':'Correct total and a saved study plan.','knowledge_gaps':[],
                'steps':[{'name':'Study budget analyst','role':'arithmetic','instructions':'Compute the study time.','tool':'calculate','input':'45*7','format':'txt'},
                         {'name':'Study planner','role':'planning','instructions':'Write a weekly study plan using the calculated total.','tool':'write','input':'Save the seven-day study schedule.','format':'md'}]}
    def test_general_plan_creates_specialists_and_real_nonwebsite_file(self):
        sent,lease=self.chat('Make a seven-day study plan for 45 minutes per day and save it.')
        task=rows('SELECT * FROM tasks WHERE id=?',(lease['task_id'],))[0]
        engine=Engine('x','y');engine.action=Mock(side_effect=lambda kind,payload,epoch:operate(kind,{**payload,'epoch':epoch}))
        engine.generate=Mock(side_effect=[json.dumps(self.strategy()),'# Study plan\nTotal: 315 minutes.\nStudy for 45 minutes on each of seven days.',json.dumps({'findings':'The tool calculated 315 and saved the file.','met_criteria':True,'gaps':[],'answer':'Saved your plan with a total of 315 minutes.'})])
        execute(engine,task)
        task=rows('SELECT * FROM tasks WHERE id=?',(lease['task_id'],))[0]
        self.assertEqual(task['route'],'adaptive');self.assertEqual(task['status'],'completed')
        self.assertTrue(task['artifact'].endswith('.md'))
        receipt=json.loads(json.loads(task['outputs'])[1]['output'])['result']
        self.assertIn('315',receipt['content_excerpt'])
        self.assertEqual(len(receipt['sha256']),64)
        self.assertEqual([s['task_name'] for s in json.loads(task['plan'])],['Study budget analyst','Study planner','Outcome reviewer'])
        self.assertEqual([s['name'] for s in json.loads(task['plan'])],['Calculation agent','Document writer','Outcome reviewer'])
        actions=[c.args[0] for c in engine.action.call_args_list]
        self.assertIn('calculate',actions);self.assertNotIn('fetch',actions);self.assertNotIn('write_website',actions)
    def test_unknown_tools_and_offline_research_are_rejected(self):
        plan=self.strategy();plan['steps'][0]['tool']='shell'
        with self.assertRaises(ValueError):validate_strategy(plan,'Complete my task')
        plan=self.strategy();plan['steps'][0]['tool']='research'
        with self.assertRaises(ValueError):validate_strategy(plan,'Do this offline')
        with self.assertRaises(ValueError):validate_strategy(self.strategy(),'Research spaced repetition with sources')
    def test_creation_needs_saved_file_but_explanations_do_not(self):
        answer={'mode':'answer','answer':'The game is created.','steps':[]}
        for goal in ('create a tick, tack , toe game','Please build a budgeting app','Can you create a Python script?','Save these notes','I want you to create a website'):
            with self.subTest(goal=goal):
                self.assertTrue(artifact_requested(goal))
                with self.assertRaises(ValueError):validate_strategy(answer,goal)
                plan=self.strategy();plan['steps'][1]['format']='html'
                validate_strategy(plan,goal)
        for goal in ('How do I create a game?','Explain how to build apps','Translate "create a file" into Hindi','Create a plan for building a game','Write a story about a game','What is a JSON file?'):
            with self.subTest(goal=goal):
                self.assertFalse(artifact_requested(goal))
                validate_strategy({'mode':'answer','answer':'Helpful explanation','steps':[]},goal)
    def test_guardian_rejects_completion_without_real_artifact(self):
        sent,lease=self.chat('Create a game')
        # A model cannot avoid the guard by selecting the old direct-chat route.
        operate('route',{**lease,'route':'chat'})
        with self.assertRaisesRegex(ValueError,'not saved'):
            operate('finish',{**lease,'result':'The game was created successfully.'})
        self.assertEqual(rows('SELECT status FROM tasks')[0]['status'],'running')
    def test_planned_file_cannot_finish_from_forged_observation(self):
        sent,lease=self.chat('Prepare a study schedule')
        operate('strategy',{**lease,'strategy':self.strategy()})
        plan=self.team(lease)
        self.checkpoints(lease,plan,{'path':'invented.md','status':'Saved'})
        with self.assertRaisesRegex(ValueError,'not saved'):
            operate('finish',{**lease,'result':'Saved your schedule.'})
    def test_missing_saved_file_is_not_reported_as_completed(self):
        from pathlib import Path
        sent,lease=self.chat('Save a study plan')
        operate('strategy',{**lease,'strategy':self.strategy()})
        plan=self.team(lease)
        receipt=operate('write_result',{**lease,'extension':'md','content':'A real saved study plan.'})
        self.checkpoints(lease,plan,receipt)
        Path(receipt['path']).unlink()
        with self.assertRaisesRegex(ValueError,'no longer available'):
            operate('finish',{**lease,'result':'Saved your schedule.'})
    def test_write_tool_cannot_choose_unplanned_extension(self):
        sent,lease=self.chat('Save a study plan')
        operate('strategy',{**lease,'strategy':self.strategy()})
        with self.assertRaises(PermissionError):operate('write_result',{**lease,'extension':'exe','content':'not allowed'})
        with self.assertRaises(ValueError):operate('strategy',{**lease,'strategy':self.strategy()})
    def test_retry_preserves_work_and_does_not_revive_cancelled_tasks(self):
        sent,lease=self.chat('Save a study plan')
        operate('strategy',{**lease,'strategy':self.strategy()})
        plan=self.team(lease)
        outputs=[{'agent_id':plan[0]['agent_id'],'name':'Planner','output':'saved draft'}]
        operate('checkpoint',{**lease,'outputs':outputs})
        operate('fail',{**lease,'error':'Temporary model error'})
        operate('retry_task',{'id':lease['task_id']},True)
        task=operate('claim',{'epoch':0})['task']
        self.assertEqual(json.loads(task['outputs']),outputs)
        operate('control',{'mode':'stopped'},True);operate('control',{'mode':'ready'},True)
        with self.assertRaises(ValueError):operate('retry_task',{'id':lease['task_id']},True)
    def test_final_answer_receives_actual_research_evidence(self):
        from test_guardian import connect
        from hive.warehouse import pack, hydrate
        sent,lease=self.chat('Research distributed practice')
        task=rows('SELECT * FROM tasks WHERE id=?',(lease['task_id'],))[0]
        with connect() as db:refs=pack(db,[{'url':'https://en.wikipedia.org/wiki/Spacing_effect','text':'Distributed practice separates study sessions over time instead of one long session.','retrieved':'today'}])
        sources=hydrate(refs)
        strategy=self.strategy();strategy['steps']=[{'name':'Learning researcher','role':'research','instructions':'Read relevant evidence.','tool':'research','input':'distributed practice','format':'txt'}]
        engine=Engine('x','y');engine.action=Mock(side_effect=lambda kind,payload,epoch:operate(kind,{**payload,'epoch':epoch}))
        def generate(system,user,*args,**kwargs):
            if kwargs.get('schema',{}).get('properties',{}).get('mode'):return json.dumps(strategy)
            self.assertEqual(json.loads(user)['source_evidence'][0]['text'],sources[0]['text'])
            return json.dumps({'findings':'Source evidence was available.','met_criteria':True,'gaps':[],'answer':'Separate study sessions over time.'})
        engine.generate=generate
        with patch('hive.brain.collect',return_value=(sources,[])),patch('hive.brain.store_reference',return_value=[]):execute(engine,task)
        self.assertIn(sources[0]['url'],rows('SELECT result FROM tasks WHERE id=?',(lease['task_id'],))[0]['result'])
