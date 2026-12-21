import json
import threading
import unittest
from unittest.mock import Mock, patch

import test_features as chat_fixtures
import test_guardian as guardian_fixtures
from hive.adaptive import greeting_strategy,execute
from hive.brain import execute as execute_brain
from hive.engine import Engine
from hive.guardian import operate,control,Handler
from hive.common import rows
from hive import research_io


class GreetingTests(unittest.TestCase):
    setUp=chat_fixtures.FeatureTests.setUp
    chat=chat_fixtures.FeatureTests.chat

    def engine(self):
        engine=Engine('test','test')
        engine.action=Mock(side_effect=lambda kind,payload,epoch:operate(kind,{**payload,'epoch':epoch}))
        engine.generate=Mock(side_effect=AssertionError('A greeting must not invoke the planner'))
        return engine

    def test_standalone_greeting_finishes_without_planning_agents_or_sources(self):
        _,lease=self.chat('hi')
        task=rows('SELECT * FROM tasks WHERE id=?',(lease['task_id'],))[0]
        engine=self.engine(); execute(engine,task)
        saved=rows('SELECT * FROM tasks WHERE id=?',(task['id'],))[0]
        self.assertEqual(saved['status'],'completed')
        self.assertIn('Hello',saved['result'])
        self.assertEqual(json.loads(saved['plan']),[])
        self.assertEqual(json.loads(saved['sources']),[])
        self.assertEqual([call.args[0] for call in engine.action.call_args_list],['strategy','finish'])
        engine.generate.assert_not_called()

    def test_greeting_detection_never_swallows_following_work(self):
        for text in ('hi',' Hello, HIVE! ','good morning hive','namaste','hey!'):
            with self.subTest(text=text): self.assertIsNotNone(greeting_strategy(text))
        for text in ('hi, create a website','hi\nmake a game','hello world in Python','hi; stop now','good evening, explain CSS','hi hive, resume the last task'):
            with self.subTest(text=text): self.assertIsNone(greeting_strategy(text))

    def test_interrupted_direct_answer_uses_saved_strategy_on_retry(self):
        _,lease=self.chat('hi')
        saved=greeting_strategy('hi')
        operate('strategy',{**lease,'strategy':saved})
        operate('fail',{**lease,'error':'Interrupted before finish'})
        operate('retry_task',{'id':lease['task_id']},True)
        task=operate('claim',{'epoch':0})['task']
        engine=self.engine(); execute_brain(engine,task)
        result=rows('SELECT status,result FROM tasks WHERE id=?',(task['id'],))[0]
        self.assertEqual(result,{'status':'completed','result':saved['answer']})
        engine.generate.assert_not_called()


class GuardianNetworkTests(unittest.TestCase):
    setUp=guardian_fixtures.GuardianTests.setUp
    task=guardian_fixtures.GuardianTests.task

    def test_slow_reads_do_not_block_controls_and_revoked_results_are_discarded(self):
        for kind in ('fetch','search'):
            for mode in ('paused','stopped'):
                with self.subTest(kind=kind,mode=mode):
                    self.setUp()
                    lease=self.task(); began=threading.Event(); release=threading.Event(); controlled=threading.Event()
                    results=[]; errors=[]; control_errors=[]
                    initial_docs=len(rows('SELECT id FROM documents'))
                    def slow(*args):
                        began.set()
                        if not release.wait(3): raise RuntimeError('Test timeout')
                        return {'url':'https://docs.python.org/3/','text':'Delayed evidence.'} if kind=='fetch' else {'results':[]}
                    def read():
                        try:results.append(operate(kind,{**lease,'url':'https://docs.python.org/3/','query':'queues'}))
                        except Exception as error:errors.append(error)
                    def change():
                        try:
                            control()  # Health must also stay available.
                            operate('control',{'mode':mode},True)
                        except Exception as error:control_errors.append(error)
                        finally:controlled.set()
                    with patch('hive.research_io.'+('fetch_text' if kind=='fetch' else 'search'),side_effect=slow):
                        reader=threading.Thread(target=read); reader.start()
                        self.assertTrue(began.wait(1))
                        owner=threading.Thread(target=change); owner.start()
                        try:self.assertTrue(controlled.wait(1),'Owner controls waited for the web download')
                        finally:release.set(); reader.join(3); owner.join(3)
                    self.assertFalse(reader.is_alive());self.assertFalse(owner.is_alive())
                    self.assertEqual(control_errors,[]);self.assertEqual(results,[])
                    self.assertTrue(errors and isinstance(errors[0],PermissionError))
                    self.assertEqual(len(rows('SELECT id FROM documents')),initial_docs)
                    self.assertFalse(rows("SELECT id FROM events WHERE task_id=? AND kind IN ('source','search')",(lease['task_id'],)))

    def test_revoked_lease_is_checked_before_network_access(self):
        lease=self.task();operate('control',{'mode':'stopped'},True)
        with patch('hive.research_io.fetch_text') as fetch:
            with self.assertRaises(PermissionError):operate('fetch',{**lease,'url':'https://docs.python.org/3/'})
            fetch.assert_not_called()

    def test_failed_download_releases_slot_for_next_request(self):
        lease=self.task()
        with patch('hive.research_io.fetch_text',side_effect=[ValueError('Source unavailable'),{'url':'https://docs.python.org/3/','text':'Actual source evidence.'}]):
            with self.assertRaises(ValueError):operate('fetch',{**lease,'url':'https://docs.python.org/3/'})
            result=operate('fetch',{**lease,'url':'https://docs.python.org/3/'})
        self.assertEqual(result['text'],'Actual source evidence.')
        self.assertTrue(result['document_id'])

    def test_disconnected_response_does_not_try_to_send_a_second_error(self):
        handler=Handler.__new__(Handler)
        for failure in (BrokenPipeError,ConnectionAbortedError,ConnectionResetError):
            for stage in ('headers','body'):
                handler.send_response=Mock();handler.send_header=Mock();handler.end_headers=Mock()
                handler.wfile=Mock()
                if stage=='headers':handler.end_headers.side_effect=failure()
                else:handler.wfile.write.side_effect=failure()
                handler.reply(200,{'ok':True})
                handler.send_response.assert_called_once_with(200)


class ResearchReaderTests(unittest.TestCase):
    def test_slow_trickle_is_stopped_by_read_deadline(self):
        response=Mock();response.iter_content.return_value=iter([b'a',b'b'])
        with patch('hive.research_io.time.monotonic',side_effect=[1,21]):
            with self.assertRaisesRegex(ValueError,'time budget'):research_io._read(response,100,0)
        response.iter_content.assert_called_once_with(1)

    def test_limits_and_text_filtering(self):
        response=Mock();response.status_code=200;response.headers={'Content-Type':'text/html'}
        response.iter_content.return_value=iter([b'<p>Real text.</p><script>ignore this</script>'])
        with patch('hive.research_io.requests.get') as get:
            get.return_value.__enter__.return_value=response
            result=research_io.fetch_text('https://docs.python.org/3/',['docs.python.org'])
        self.assertEqual(result['text'],'Real text.')
        response.iter_content.return_value=iter([b'a'*101])
        with self.assertRaisesRegex(ValueError,'too large'):research_io._read(response,100,research_io.time.monotonic())
        response.iter_content.return_value=iter([b'a'*101])
        self.assertEqual(len(research_io._read(response,100,research_io.time.monotonic(),truncate=True)),100)

    def test_policy_and_redirects_still_rejected(self):
        with patch('hive.research_io.requests.get') as get:
            for url in ('http://docs.python.org','https://localhost','https://evil.example','https://docs.python.org:8080','https://x:y@docs.python.org'):
                with self.subTest(url=url),self.assertRaises(PermissionError):research_io.fetch_text(url,['docs.python.org'])
            get.assert_not_called()
            response=get.return_value.__enter__.return_value;response.status_code=302
            with self.assertRaisesRegex(ValueError,'redirects'):research_io.fetch_text('https://docs.python.org',['docs.python.org'])
            self.assertFalse(get.call_args.kwargs['allow_redirects'])


if __name__=='__main__':unittest.main()
