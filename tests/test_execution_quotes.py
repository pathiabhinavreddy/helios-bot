from unittest.mock import patch
from helios.engine import Engine
from helios.exchange import Binance,ExchangeError
from helios.risk import RiskRejected
from test_system import Fixture


class ExecutionQuoteTests(Fixture):
    def payloads(self):
        return dict(bidPrice='10',askPrice='10.01',time=100000),dict(markPrice='10',lastFundingRate='0',time=100000)

    def test_old_book_recovers_via_depth_without_relaxing_age_limit(self):
        ex=Binance('testnet');book,mark=self.payloads();book['time']=70000
        depth=dict(E=100000,bids=[['10','2']],asks=[['10.01','2']])
        with patch('helios.exchange.time.time',return_value=100),patch.object(ex,'request',side_effect=[book,mark,depth]) as request:
            quote=ex.market('XRPUSDT')
        self.assertFalse(quote['stale']);self.assertEqual(quote['book_time'],100000)
        self.assertEqual(request.call_args.args[1],'/fapi/v1/depth')

    def test_unrecovered_mark_is_explicitly_stale(self):
        ex=Binance('testnet');book,mark=self.payloads();mark['time']=70000
        with patch('helios.exchange.time.time',return_value=100),patch.object(ex,'request',side_effect=[book,mark,mark]):
            quote=ex.market('XRPUSDT')
        self.assertTrue(quote['stale']);self.assertEqual(quote['mark_age_seconds'],30)
        with self.assertRaises(RiskRejected):self.risk.market_check(dict(price=10,atr=.1,bar_move=0),quote)

    def protected_engine(self):
        e=Engine(self.c);e.initialize();e.executor.enter('ETHUSDT',self.plan())
        e.monitor=lambda:(100,100)
        e.strategy.evaluate=lambda symbol,bars:dict(side='WAIT',reason='Waiting',price=bars[-1]['close'],atr=bars[-1]['close']*.01,bar_move=0,ts=bars[-1]['ts'])
        return e

    def test_stale_owned_quote_pauses_and_recovers_without_closing(self):
        e=self.protected_engine();before=e.db.trades(active=True);original=e.data.market
        stale=[True]
        e.data.market=lambda symbol:dict(original(symbol),stale=stale[0] and symbol=='ETHUSDT')
        with patch.object(e.executor,'emergency') as emergency,patch.object(e.executor,'enter') as entry:
            e.step();self.assertEqual(e.db.get('status')['state'],'WAITING_DATA')
            e.step();self.assertIsNone(e.db.get('halt'))
            stale[0]=False;e.step()
        emergency.assert_not_called();entry.assert_not_called()
        self.assertEqual(e.db.trades(active=True),before)
        self.assertEqual(e.db.get('status')['state'],'RUNNING')
        self.assertIsNone(e.db.get('data_pause'))

    def test_stale_benchmark_also_pauses_without_liquidating(self):
        e=self.protected_engine();original=e.data.market
        e.data.market=lambda symbol:dict(original(symbol),stale=symbol=='BTCUSDT')
        with patch.object(e.executor,'emergency') as emergency:e.step()
        emergency.assert_not_called();self.assertIsNone(e.db.get('halt'))
        self.assertEqual(e.db.get('status')['state'],'WAITING_DATA')
        self.assertEqual(len(e.db.trades(active=True)),1)

    def test_stale_bulk_refresh_success_allows_scan(self):
        e=self.protected_engine();original=e.data.markets
        def bulk():
            values=original();values['ETHUSDT']['stale']=True;return values
        e.data.markets=bulk
        e.step()
        self.assertEqual(e.db.get('status')['state'],'RUNNING')
        self.assertEqual(len(e.db.trades(active=True)),1)

    def test_api_failure_during_refresh_still_propagates(self):
        e=self.protected_engine();original=e.data.markets
        values=original();values['ETHUSDT']['stale']=True;e.data.markets=lambda:values
        e.data.market=lambda symbol:(_ for _ in ()).throw(ExchangeError('Read failed'))
        with self.assertRaises(ExchangeError):e.step()

    def test_quote_can_expire_during_a_scan(self):
        e=self.protected_engine()
        self.assertTrue(e.quote_stale(dict(stale=False,book_time=1,mark_time=1)))

    def test_delayed_closed_candles_pause_without_flattening(self):
        import time
        from dataclasses import replace
        e=self.protected_engine();e.c=replace(e.c,mode='testnet')
        e.last_sync=time.monotonic()
        e.data.histories['BTCUSDT']=[dict(bar,close_ts=1) for bar in e.data.histories['BTCUSDT']]
        with patch.object(e.executor,'emergency') as emergency:e.step()
        emergency.assert_not_called();self.assertIsNone(e.db.get('halt'))
        self.assertEqual(e.db.get('status')['state'],'WAITING_DATA')
        self.assertEqual(len(e.db.trades(active=True)),1)
