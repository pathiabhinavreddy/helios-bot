from dataclasses import replace
from unittest.mock import Mock,patch
from helios.engine import Engine
from helios.exchange import ProtectionReadUnavailable,ExchangeError
from test_system import Fixture


class ProtectionReadRecoveryTests(Fixture):
    def engine(self):
        e=Engine(self.c);e.initialize();e.executor.enter('ETHUSDT',self.plan())
        e.c=replace(e.c,mode='testnet');e.last_sync=10**20
        e.monitor=Mock(return_value=(100,100))
        e.strategy.evaluate=lambda symbol,b:dict(side='WAIT',reason='Waiting',price=b[-1]['close'],atr=b[-1]['close']*.01,bar_move=0,ts=b[-1]['ts'])
        return e
    def outage(self):return ProtectionReadUnavailable('Protection read outage',ambiguous=False,retryable=True)
    def test_monitor_outage_pauses_without_closes_and_recovers(self):
        e=self.engine();before=e.db.trades(active=True)
        e.monitor.side_effect=self.outage()
        with patch.object(e.executor,'emergency') as emergency,patch.object(e.executor,'enter') as enter:
            e.step();e.step()
            self.assertEqual(e.db.get('status')['state'],'WAITING_DATA')
            self.assertIsNone(e.db.get('halt'));self.assertEqual(e.monitor.call_count,2)
            self.assertEqual(e.db.trades(active=True),before)
            e.monitor.side_effect=None;e.data_retry_after=0;e.step()
        emergency.assert_not_called();enter.assert_not_called()
        self.assertEqual(e.db.get('status')['state'],'RUNNING');self.assertIsNone(e.db.get('data_pause'))
    def test_unprotected_intent_never_downgraded(self):
        e=self.engine();t=e.db.trades(active=True)[0];t['protected']=False;e.db.trade(t)
        e.monitor.side_effect=self.outage()
        with self.assertRaises(ProtectionReadUnavailable):e.step()
    def test_setup_safety_stop_never_downgraded(self):
        e=self.engine();e.db.set('halt','Entry/protection failure')
        e.monitor.side_effect=self.outage()
        with self.assertRaises(ProtectionReadUnavailable):e.step()
    def test_live_policy_and_confirmed_missing_unchanged(self):
        e=self.engine();e.c=replace(e.c,mode='live');e.monitor.side_effect=self.outage()
        with self.assertRaises(ProtectionReadUnavailable):e.step()
        e.c=replace(e.c,mode='testnet');e.monitor.side_effect=ExchangeError('missing',code=-2013)
        with self.assertRaises(ExchangeError):e.step()
    def test_user_stop_survives_read_outage(self):
        e=self.engine();e.db.set('entry_stopped',True);e.monitor.side_effect=self.outage();e.step()
        self.assertEqual(e.db.get('status')['state'],'STOPPED');self.assertTrue(e.db.get('entry_stopped'))
