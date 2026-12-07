import contextlib,io,math
from unittest.mock import Mock,patch
from helios.engine import Engine
from helios.__main__ import main
from helios.exchange import ExchangeError
from helios.execution import Executor
from dataclasses import replace
from types import SimpleNamespace
from test_system import Fixture,FakeExchange


class EngineControlTests(Fixture):
    def engine(self):
        e=Engine(self.c);e.initialize();e.monitor=Mock(return_value=(100,100));e.capital=Mock(return_value=(100,100))
        e.strategy.evaluate=lambda symbol,b:dict(side='WAIT',price=b[-1]['close'],atr=b[-1]['close']*.01,bar_move=0,ts=b[-1]['ts'],reason='Waiting')
        e.risk.check_equity(100)
        return e
    def test_stop_retains_positions_and_monitoring(self):
        e=self.engine();e.executor.enter('ETHUSDT',self.plan());before=self.db.trades()
        self.db.queue_engine_control('stop')
        with patch.object(e.executor,'emergency') as emergency:e.step()
        self.assertEqual(self.db.get('status')['state'],'STOPPED');self.assertEqual(self.db.trades(),before)
        self.assertEqual(e.monitor.call_count,1);emergency.assert_not_called()
    def test_start_clears_reconciled_stop_without_resetting_peak(self):
        e=self.engine();self.db.set('halt','Prior reconciled failure');self.db.set('entry_stopped',True)
        self.db.queue_engine_control('start');e.step()
        self.assertIsNone(self.db.get('halt'));self.assertFalse(self.db.get('entry_stopped'))
        self.assertEqual(self.db.get('risk')['peak'],100);self.assertEqual(self.db.get('engine_command')['status'],'DONE')
        self.assertEqual(self.db.get('status')['state'],'RUNNING')
    def test_start_does_not_override_drawdown(self):
        e=self.engine();e.capital.return_value=(89,89)
        self.db.queue_engine_control('start');e.step()
        self.assertEqual(self.db.get('engine_command')['status'],'FAILED');self.assertTrue(self.db.get('entry_stopped'))
        self.assertEqual(self.db.get('risk')['peak'],100);self.assertEqual(self.db.get('status')['state'],'STOPPED')
    def test_start_rejects_nonfinite_equity(self):
        e=self.engine();e.capital.return_value=(math.nan,math.nan)
        self.db.queue_engine_control('start');e.step()
        self.assertEqual(self.db.get('engine_command')['status'],'FAILED');self.assertTrue(self.db.get('entry_stopped'))
    def test_later_stop_cannot_be_overwritten_by_slow_start(self):
        e=self.engine();self.db.set('halt','Previous failure')
        def capital():self.db.queue_engine_control('stop');return 100,100
        e.capital.side_effect=capital
        self.db.queue_engine_control('start');e.step()
        self.assertTrue(self.db.get('entry_stopped'));self.assertEqual(self.db.get('engine_command')['action'],'stop')
        self.assertEqual(self.db.get('halt'),'Previous failure');self.assertEqual(self.db.get('status')['state'],'STOPPED')
    def test_cli_stop_only_queues_control(self):
        with patch('sys.argv',['helios','stop']),patch('helios.__main__.Config.load',return_value=self.c),patch('helios.__main__.Engine') as engine,contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(),0)
        engine.assert_not_called();self.assertTrue(self.db.get('entry_stopped'))
    def test_stop_arriving_during_setup_prevents_entry_submission(self):
        ex=FakeExchange();ex.store=self.db;ex.setup=lambda *args:self.db.queue_engine_control('stop')
        result=Executor(replace(self.c,mode='testnet'),self.db,ex,self.risk,'build').enter('AAAUSDT',self.plan())
        self.assertIsNone(result);self.assertEqual(ex.order_calls,0);self.assertIsNone(self.db.get('halt'))
        self.assertFalse(self.db.trades()[0]['entry_filled'])
    def test_start_cannot_clear_failed_state_with_unresolved_position(self):
        e=self.engine();e.executor.enter('ETHUSDT',self.plan());e.executor.real=True
        e.ex=SimpleNamespace(sync=lambda:None,request=lambda *args,**kwargs:dict(canTrade=True,dualSidePosition=False,multiAssetsMargin=False))
        e.executor.reconcile=Mock();self.db.set('halt','Unresolved position')
        self.db.queue_engine_control('start');e.process_engine_control()
        self.assertEqual(self.db.get('halt'),'Unresolved position');self.assertEqual(self.db.get('engine_command')['status'],'FAILED')
    def test_cli_start_can_launch_new_worker(self):
        fake=Mock();fake.executor.real=False
        with patch('sys.argv',['helios','start','--no-dashboard','--steps','1']),patch('helios.__main__.Config.load',return_value=self.c),patch('helios.__main__.Engine',return_value=fake),patch('helios.__main__.signal.signal'),contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(),0)
        fake.step.assert_called_once();self.assertEqual(self.db.get('engine_command')['action'],'start')
    def test_old_command_ack_cannot_overwrite_new_stop(self):
        old=self.db.queue_engine_control('start');self.db.queue_engine_control('stop')
        old['status']='DONE';self.db.finish_engine_control(old)
        self.assertEqual(self.db.get('engine_command')['action'],'stop');self.assertEqual(self.db.get('engine_command')['status'],'PENDING')
    def test_cli_start_uses_running_engine_instead_of_duplicate(self):
        with patch('sys.argv',['helios','start']),patch('helios.__main__.Config.load',return_value=self.c),patch('helios.__main__.fcntl.flock',side_effect=BlockingIOError),patch('helios.__main__.Engine') as engine,contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(),0)
        engine.assert_not_called();self.assertEqual(self.db.get('engine_command')['action'],'start')
    def test_service_stays_alive_after_error(self):
        fake=Mock();fake.executor.real=False;fake.step.side_effect=[ExchangeError('Temporary fault'),None]
        with patch('sys.argv',['helios','run','--no-dashboard','--steps','2']),patch('helios.__main__.Config.load',return_value=self.c),patch('helios.__main__.Engine',return_value=fake),patch('helios.__main__.signal.signal'),patch('helios.__main__.time.monotonic',side_effect=[0,100]),contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(),0)
        self.assertEqual(fake.step.call_count,2);fake.fail.assert_called_once()
