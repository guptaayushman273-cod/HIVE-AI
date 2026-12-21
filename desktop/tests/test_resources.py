"""Resource lifecycle regressions with isolated data and no real model process."""
import threading
import time
import unittest
from unittest.mock import Mock, patch

import test_guardian as fixtures
from hive.app import Runtime
from hive.common import CONFIG
from hive.engine import Engine, Interrupted


class ResourceTests(unittest.TestCase):
    def setUp(self):
        fixtures.GuardianTests.setUp(self)
        self.runtime=Runtime()
        self.control={'mode':'ready','epoch':0,'learning_enabled':False}
        self.runtime.engine.control=Mock(side_effect=lambda: self.control.copy())
        self.runtime.engine.guard=Mock()
        self.runtime.model=Mock()
        self.runtime.model.poll.return_value=None
        self.runtime.model.terminate.side_effect=lambda: setattr(self.runtime.model.poll,'return_value',0)
        self.runtime.model_state='Loaded'
        self.runtime.last_model_use=time.monotonic()-301

    def test_idle_unloads_and_next_inference_wakes_without_owner_resume(self):
        runtime=self.runtime
        runtime.release_idle_model()
        runtime.model.terminate.assert_called_once()
        self.assertTrue(runtime.model_sleeping)
        self.assertIn('Sleeping',runtime.model_state)
        runtime.start_model=Mock()
        runtime.owner=Mock()
        with runtime.model_session(0):
            self.assertEqual(runtime.active_model_calls,1)
        runtime.start_model.assert_called_once_with(0)
        runtime.owner.assert_not_called()
        self.assertEqual(runtime.active_model_calls,0)
        self.assertLess(time.monotonic()-runtime.last_model_use,1)

    def test_newly_used_model_and_disabled_timeout_stay_loaded(self):
        runtime=self.runtime
        runtime.last_model_use=time.monotonic()
        runtime.release_idle_model()
        runtime.last_model_use-=1000
        with patch.dict(CONFIG,model_idle_unload_seconds=0): runtime.release_idle_model()
        runtime.model.terminate.assert_not_called()

    def test_work_and_learning_keep_model_resident(self):
        runtime=self.runtime
        runtime.engine.busy=True
        runtime.release_idle_model()
        runtime.engine.busy=False
        self.control['learning_enabled']=True
        runtime.release_idle_model()
        self.control['learning_enabled']=False
        with patch('hive.app.rows',return_value=[{'id':'queued-work'}]): runtime.release_idle_model()
        runtime.model.terminate.assert_not_called()

    def test_pause_unloads_after_active_call_even_when_task_is_waiting(self):
        runtime=self.runtime
        self.control['mode']='paused'
        runtime.engine.busy=True
        runtime.active_model_calls=1
        runtime.release_idle_model()
        runtime.model.terminate.assert_not_called()
        runtime.active_model_calls=0
        runtime.release_idle_model()
        runtime.model.terminate.assert_called_once()
        self.assertEqual(runtime.model_state,'Unloaded while paused')

    def test_active_session_prevents_idle_eviction_and_releases_on_error(self):
        runtime=self.runtime
        runtime.start_model=Mock()
        with self.assertRaisesRegex(RuntimeError,'request failed'):
            with runtime.model_session(0):
                runtime.release_idle_model()
                runtime.model.terminate.assert_not_called()
                raise RuntimeError('request failed')
        self.assertEqual(runtime.active_model_calls,0)

    def test_stale_lease_and_shutdown_never_start_model(self):
        runtime=self.runtime
        runtime.start_model=Mock()
        self.control.update(epoch=1,mode='ready')
        with self.assertRaises(Interrupted):
            with runtime.model_session(0): self.fail('Stale lease entered model session')
        self.control['epoch']=0
        runtime.closed.set()
        with self.assertRaises(Interrupted):
            with runtime.model_session(0): self.fail('Closed runtime entered model session')
        runtime.start_model.assert_not_called()

    def test_stop_during_automatic_wake_cannot_resume_or_enter_inference(self):
        runtime=self.runtime
        began=threading.Event(); release=threading.Event(); errors=[]; entered=[]
        def load(ticket):
            began.set()
            if not release.wait(3): raise RuntimeError('Test coordination timed out')
        def owner(kind,payload):
            self.control.update(mode=payload['mode'],epoch=1)
            return self.control.copy()
        runtime.start_model=Mock(side_effect=load)
        runtime.stop_model=Mock()
        runtime.owner=Mock(side_effect=owner)
        def generate():
            try:
                with runtime.model_session(0): entered.append(True)
            except Interrupted as error: errors.append(str(error))
        thread=threading.Thread(target=generate)
        thread.start()
        try:
            self.assertTrue(began.wait(2))
            runtime.change_mode('stopped')
        finally:
            release.set(); thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertFalse(entered)
        self.assertTrue(errors)
        runtime.owner.assert_called_once_with('control',{'mode':'stopped'})
        self.assertEqual(runtime.active_model_calls,0)

    def test_monitor_does_not_block_on_startup_lock(self):
        runtime=self.runtime
        began=threading.Event(); release=threading.Event()
        def hold():
            with runtime.model_lock:
                began.set(); release.wait(3)
        thread=threading.Thread(target=hold); thread.start()
        try:
            self.assertTrue(began.wait(2))
            runtime.release_idle_model()
            runtime.engine.control.assert_not_called()
        finally:
            release.set(); thread.join(3)

    def test_pause_during_wake_waits_until_explicit_resume(self):
        runtime=self.runtime
        paused=threading.Event(); resume=threading.Event(); entered=[]; errors=[]
        def guard(epoch):
            if self.control['mode']=='paused':
                paused.set()
                if not resume.wait(3): raise RuntimeError('Test coordination timed out')
        def load(ticket):
            if runtime.start_model.call_count==1:
                runtime.transition+=1
                self.control['mode']='paused'
                raise ValueError('Model loading cancelled by owner control')
        runtime.engine.guard=Mock(side_effect=guard)
        runtime.start_model=Mock(side_effect=load)
        def generate():
            try:
                with runtime.model_session(0): entered.append(True)
            except Exception as error: errors.append(error)
        thread=threading.Thread(target=generate); thread.start()
        try:
            self.assertTrue(paused.wait(2))
            self.assertFalse(entered)
            self.assertEqual(runtime.active_model_calls,0)
            self.control['mode']='ready'; runtime.transition+=1
        finally:
            resume.set(); thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors,[])
        self.assertEqual(entered,[True])
        self.assertEqual(runtime.start_model.call_count,2)


class MemoryGateTests(unittest.TestCase):
    def test_memory_waits_for_recovery_margin_before_restarting_work(self):
        engine=Engine('test','test')
        engine.control=Mock(return_value={'mode':'ready','epoch':0})
        engine.shutdown=Mock(); engine.shutdown.is_set.return_value=False
        readings=[Mock(available=mb*1024**2) for mb in (1799,1801,2055,2056)]
        with patch.dict(CONFIG,minimum_free_ram_mb=1800,memory_recovery_margin_mb=256), patch('hive.engine.psutil.virtual_memory',side_effect=readings):
            engine.guard(0)
        self.assertEqual(engine.shutdown.wait.call_count,3)
        self.assertFalse(engine.memory_waiting)
        self.assertIn('2056 MB needed',engine.note)

    def test_stop_interrupts_memory_wait(self):
        engine=Engine('test','test')
        engine.control=Mock(side_effect=[{'mode':'ready','epoch':0},{'mode':'stopped','epoch':1}])
        engine.shutdown=Mock(); engine.shutdown.is_set.return_value=False
        with patch('hive.engine.psutil.virtual_memory',return_value=Mock(available=1)):
            with self.assertRaises(Interrupted): engine.guard(0)
        engine.shutdown.wait.assert_called_once_with(1)

    def test_generation_releases_lease_before_waiting_at_post_call_guard(self):
        from contextlib import contextmanager
        engine=Engine('test','test'); order=[]
        @contextmanager
        def session(epoch):
            order.append('enter')
            try: yield
            finally: order.append('release')
        engine.model_session=session
        engine.guard=Mock(side_effect=lambda epoch: order.append('guard'))
        engine._generate=Mock(side_effect=lambda *args: order.append('generate') or 'answer')
        self.assertEqual(engine.generate('system','user',0),'answer')
        self.assertEqual(order,['guard','enter','generate','release','guard'])


if __name__=='__main__': unittest.main()
