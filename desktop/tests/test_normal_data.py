import json
import unittest
from unittest.mock import Mock
import test_features as fixtures
from test_guardian import operate, rows
from hive.data_checks import validate_rows, check_request
from hive.engine import Engine


class DataCheckTests(unittest.TestCase):
    def test_live_error_examples_are_checked_exactly(self):
        data=[{'name':'notebooks','quantity':2,'unit_price':2.75},
              {'name':'pens','quantity':3,'unit_price':1.2},
              {'name':'unused','quantity':0,'unit_price':99}]
        result=validate_rows(data)
        self.assertTrue(result['valid']);self.assertEqual(result['total'],9.1)
        self.assertEqual(validate_rows([])['total'],0)
        self.assertEqual(validate_rows([{'name':'rounded','quantity':1,'unit_price':2.675}])['total'],2.68)
        for field,value in [('unit_price','4.5'),('unit_price',-2),('unit_price',True),('quantity',True),('quantity',1.5)]:
            bad={'name':'ink','quantity':1,'unit_price':4.5};bad[field]=value
            result=validate_rows([data[0],bad])
            self.assertFalse(result['valid']);self.assertEqual(result['items'],[]);self.assertIsNone(result['total'])

    def test_ambiguous_unbounded_and_invalid_data_are_rejected(self):
        for row in ({'name':'ink','quantity':1}, {'name':'ink','quantity':1,'unit_price':2,'discount':1},
                    {'name':'ink','quantity':1,'unit_price':10**1000}, {'name':'ink','quantity':1,'unit_price':float('nan')}):
            self.assertFalse(validate_rows([row])['valid'])
        for raw in ('[{"name":"ink","quantity":1,"unit_price":2,"unit_price":3}]','[NaN]','[broken]'):
            self.assertFalse(check_request('Check these invoice rows '+raw)['valid'])
        self.assertFalse(validate_rows([{}]*101)['valid'])
        self.assertFalse(check_request('Check invoice rows [{"name":"precise","quantity":1,"unit_price":2.67499999999999999}]')['valid'])

    def test_only_single_purpose_requests_use_the_checker(self):
        for prefix in ('Explain this invoice ', 'Check these rows then save a CSV ', 'Calculate the invoice total with tax ',
                       'Research online and check these rows ', 'Write an API for this data ', 'Check invoice total excluding pens '):
            self.assertIsNone(check_request(prefix+'[]'))
        self.assertIsNone(check_request('Check rows [] and then create a file'))
        self.assertTrue(check_request('Please validate these data rows\n```json\n[]\n```')['valid'])


class DataChatTests(unittest.TestCase):
    setUp=fixtures.FeatureTests.setUp
    chat=fixtures.FeatureTests.chat

    def engine(self):
        engine=Engine('unused','unused')
        engine.action=Mock(side_effect=lambda kind,payload,epoch:operate(kind,{**payload,'epoch':epoch}))
        engine.generate=Mock(side_effect=AssertionError('Exact row checks should use their calculator'))
        return engine

    def test_normal_chat_persists_real_receipt_and_correct_total(self):
        goal='Check the invoice rows and total '+json.dumps([{'name':'pens','quantity':3,'unit_price':1.2}])
        _,lease=self.chat(goal)
        task=rows('SELECT * FROM tasks WHERE id=?',(lease['task_id'],))[0]
        engine=self.engine();engine.execute(task)
        saved=rows('SELECT * FROM tasks WHERE id=?',(task['id'],))[0]
        self.assertEqual(saved['status'],'completed');self.assertIn('3.60',saved['result'])
        self.assertEqual(json.loads(saved['strategy'])['data_check']['total'],3.6)
        engine.generate.assert_not_called()

    def test_invalid_rows_do_not_become_a_successful_total(self):
        _,lease=self.chat('Validate invoice rows [{"name":"ink","quantity":1,"unit_price":"4.5"}]')
        task=rows('SELECT * FROM tasks WHERE id=?',(lease['task_id'],))[0]
        self.engine().execute(task)
        result=rows('SELECT result FROM tasks WHERE id=?',(task['id'],))[0]['result']
        self.assertIn('Data check failed',result);self.assertIn('Numeric strings',result)

    def test_saved_check_survives_retry_before_final_answer(self):
        _,lease=self.chat('Check invoice rows []')
        receipt=operate('check_data',lease)
        operate('fail',{**lease,'error':'Interrupted after data check'})
        operate('retry_task',{'id':lease['task_id']},True)
        task=operate('claim',{'epoch':0})['task']
        engine=self.engine();engine.execute(task)
        result=rows('SELECT result FROM tasks WHERE id=?',(task['id'],))[0]['result']
        self.assertEqual(result,receipt['answer']);engine.generate.assert_not_called()
