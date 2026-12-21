import json
import unittest
from unittest.mock import Mock
import test_features as fixtures
from test_guardian import operate,rows,connect
from hive.features import project_folder,folder_parts
from hive.adaptive import execute
from hive.engine import Engine

class FolderTests(unittest.TestCase):
    setUp=fixtures.FeatureTests.setUp
    chat=fixtures.FeatureTests.chat
    def strategy(self):
        return {'mode':'work','answer':'','reason':'Create the requested project folder.','success_criteria':'The directory exists.','knowledge_gaps':[],
                'steps':[{'name':'Create notes','role':'organize','instructions':'Create the notes/reference folder.','tool':'mkdir','input':'notes/reference','format':'txt'}]}
    def test_real_folder_and_repeat_are_idempotent(self):
        _,lease=self.chat('Create a folder named notes/reference in this project')
        operate('strategy',{**lease,'strategy':self.strategy()})
        first=operate('create_folder',{**lease,'path':'notes/reference'})
        second=operate('create_folder',{**lease,'path':'notes/reference'})
        self.assertTrue(first['created']);self.assertFalse(second['created'])
        self.assertTrue(project_folder(lease['task_id'],'notes/reference').is_dir())
        with self.assertRaises(PermissionError):operate('create_folder',{**lease,'path':'other'})
    def test_unsafe_paths_and_file_conflicts(self):
        for value in ('../escape','C:/Users/test','/root','a/../../b','a//b','NUL','con.txt','a.','a/b/c/d/e','a:stream','a\\..\\b'):
            with self.subTest(path=value),self.assertRaises(ValueError):folder_parts(value)
        _,lease=self.chat('Create notes/reference');operate('strategy',{**lease,'strategy':self.strategy()})
        target=project_folder(lease['task_id'],'notes/reference');target.parent.mkdir(parents=True);target.write_text('keep')
        with self.assertRaises(FileExistsError):operate('create_folder',{**lease,'path':'notes/reference'})
        self.assertEqual(target.read_text(),'keep')
    def test_controller_loads_taught_skills_and_uses_folder_receipt(self):
        from hive.curriculum import seed_curriculum
        with connect() as db:seed_curriculum(db)
        _,lease=self.chat('Create a folder named notes/reference')
        task=rows('SELECT * FROM tasks WHERE id=?',(lease['task_id'],))[0]
        engine=Engine('x','y');engine.action=Mock(side_effect=lambda kind,payload,epoch:operate(kind,{**payload,'epoch':epoch}))
        review={'findings':'Directory receipt exists.','met_criteria':True,'gaps':[],'answer':'Created the requested project folder.'}
        engine.generate=Mock(side_effect=[json.dumps(self.strategy()),json.dumps(review)])
        execute(engine,task)
        context=json.loads(engine.generate.call_args_list[0].args[1])
        self.assertTrue(any('folders' in skill['name'] for skill in context['operating_skills']))
        result=rows('SELECT * FROM tasks WHERE id=?',(lease['task_id'],))[0]
        self.assertEqual(result['status'],'completed');self.assertIn('Folder: ',result['result'])
        self.assertEqual(json.loads(result['plan'])[0]['capability'],'folder')
