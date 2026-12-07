import time
from dataclasses import replace
from unittest.mock import Mock,patch
from helios.engine import Engine
from helios.exchange import Binance,ExchangeError,MarketDataUnavailable
from test_system import Fixture


class PublicOutageTests(Fixture):
    def outage(self):return MarketDataUnavailable('Temporary public quote read unavailable',ambiguous=False,retryable=True)
    def protected_engine(self):
        e=Engine(self.c);e.initialize();e.executor.enter('ETHUSDT',self.plan());e.monitor=Mock(return_value=(100,100))
        e.strategy.evaluate=lambda symbol,bars:dict(side='WAIT',reason='Waiting',price=bars[-1]['close'],atr=bars[-1]['close']*.01,bar_move=0,ts=bars[-1]['ts'])
        return e
    def test_transient_public_read_has_separate_nonambiguous_type(self):
        ex=Binance('testnet')
        with patch.object(ex,'request',side_effect=ExchangeError('exhausted read',ambiguous=False,retryable=True)):
            with self.assertRaises(MarketDataUnavailable) as error:ex.market_request('/fapi/v1/ticker/bookTicker')
        self.assertFalse(error.exception.ambiguous)
    def test_permanent_public_error_not_downgraded(self):
        ex=Binance('testnet')
        with patch.object(ex,'request',side_effect=ExchangeError('Access denied',ambiguous=False)):
            with self.assertRaises(ExchangeError) as error:ex.market_request('/fapi/v1/ticker/bookTicker')
        self.assertNotIsInstance(error.exception,MarketDataUnavailable)
    def test_public_outage_preserves_positions_monitors_and_recovers(self):
        e=self.protected_engine();before=e.db.trades(active=True);original=e.data.markets
        e.data.markets=Mock(side_effect=self.outage())
        with patch.object(e.executor,'emergency') as emergency,patch.object(e.executor,'enter') as enter:
            e.step();e.step()
            self.assertEqual(e.db.get('status')['state'],'WAITING_DATA');self.assertIsNone(e.db.get('halt'))
            self.assertEqual(e.data.markets.call_count,1);self.assertEqual(e.monitor.call_count,2)
            e.data_retry_after=0;e.data.markets=original;e.step()
        self.assertEqual(e.db.get('status')['state'],'RUNNING');self.assertIsNone(e.db.get('data_pause'))
        self.assertEqual(e.db.trades(active=True),before);emergency.assert_not_called();enter.assert_not_called()
    def test_account_failure_still_propagates(self):
        e=self.protected_engine();e.monitor.side_effect=ExchangeError('Private account read failed',ambiguous=False,retryable=True)
        with self.assertRaises(ExchangeError) as error:e.step()
        self.assertNotIsInstance(error.exception,MarketDataUnavailable)
    def test_initial_price_outage_still_runs_account_monitor(self):
        e=Engine(self.c);e.data.initialize=Mock(side_effect=self.outage());e.monitor=Mock(return_value=(100,100))
        e.step();e.step()
        self.assertEqual(e.monitor.call_count,2);self.assertIsNone(e.db.get('halt'))
        self.assertEqual(e.db.get('status')['state'],'WAITING_DATA')
    def test_manual_close_remains_available_during_public_backoff(self):
        e=self.protected_engine();trade=e.db.trades(active=True)[0];e.db.queue_close(trade['id'])
        e.data_retry_after=time.monotonic()+15;e.step()
        self.assertEqual(e.db.close_requests()[0]['status'],'DONE')
        self.assertEqual(e.db.trades()[0]['close_reason'],'MANUAL')
    def test_live_mode_keeps_original_failure_policy(self):
        e=self.protected_engine();e.c=replace(e.c,mode='live');e.last_sync=time.monotonic()
        e.data.markets=Mock(side_effect=self.outage())
        with self.assertRaises(MarketDataUnavailable):e.step()
    def test_valid_json_with_invalid_prices_still_fails_closed(self):
        ex=Binance('testnet')
        values=[dict(bidPrice='nan',askPrice='10',time=100000),dict(markPrice='10',lastFundingRate='0',time=100000)]
        with patch.object(ex,'request',side_effect=values):
            with self.assertRaises(ExchangeError) as error:ex.market('XRPUSDT')
        self.assertNotIsInstance(error.exception,MarketDataUnavailable)
