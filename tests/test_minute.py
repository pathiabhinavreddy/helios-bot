import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from dataclasses import replace
from helios.config import Config
from helios.data import Collector
from helios.engine import Engine
from helios.exchange import Binance
from helios.marketdata import MarketFeed
from test_system import Fixture,FakeExchange


def minute_bars(end,price=10):
    return [dict(ts=end-(699-i)*60000,close_ts=end-(699-i)*60000+59999,
                 open=price,high=price+.01,low=price-.01,close=price,volume=100) for i in range(700)]

class MinuteTests(Fixture):
    def test_default_interval_is_one_minute(self):
        self.assertEqual(self.c.interval,'1m');self.assertEqual(self.c.interval_ms,60000)
        self.assertEqual(self.c.poll_seconds,5)
    def test_demo_candles_advance_one_minute(self):
        d=Collector(None,self.c);d.initialize();start=d.candles('BTCUSDT')[-1]['ts'];d.advance_demo()
        self.assertEqual(d.candles('BTCUSDT')[-1]['ts']-start,60000)
    def test_candle_adapter_passes_timeframe(self):
        ex=Binance('testnet')
        with patch.object(ex,'request',return_value=[]) as request:
            ex.candles('BTCUSDT','1m',3)
            self.assertEqual(request.call_args.args[2]['interval'],'1m')
            self.assertEqual(request.call_args.args[2]['limit'],3)
    def test_history_is_cached_and_incrementally_refreshed(self):
        calls=[];clock=[1800000000.0]
        def candles(symbol,interval,limit):
            calls.append((symbol,interval,limit))
            end=int(clock[0]*1000//60000)*60000-60000
            return minute_bars(end)[-limit:]
        ex=SimpleNamespace(offset=0,candles=candles)
        data=Collector(ex,replace(self.c,mode='testnet'));data.symbols=['BTCUSDT','ETHUSDT']
        with patch('helios.data.time.time',lambda:clock[0]):
            data.refresh();data.refresh()
            self.assertEqual(len(calls),2)
            clock[0]+=61;data.refresh()
        self.assertEqual(len(calls),4);self.assertTrue(all(c[1]=='1m' for c in calls))
        self.assertEqual(calls[-1][2],3);self.assertEqual(len(data.candles('BTCUSDT')),700)
        self.assertEqual(data.candles('BTCUSDT')[-1]['ts']-data.candles('BTCUSDT')[-2]['ts'],60000)
    def test_narrow_minute_stop_fits_cap_and_one_percent_risk(self):
        p=self.risk.plan(dict(side='BUY',price=10,atr=.01,bar_move=0),
                        dict(ask=10,bid=10,mark=10,spread_bps=1,funding=0),
                        dict(tick='.001',step='.001',min_qty='.001',max_qty='1000',min_notional=5),100,100)
        self.assertLessEqual(p['notional'],100);self.assertLessEqual(p['planned_loss'],1)
        self.assertGreaterEqual(p['planned_loss'],.99);self.assertGreaterEqual(p['reward_ratio'],5-1e-10)
        self.assertGreater(10-p['stop'],.04)
    def test_chart_default_accepts_one_minute_not_five(self):
        feed=MarketFeed();payload=dict(e='kline',s='BTCUSDT',E=1000,
            k=dict(i='5m',t=0,T=299999,o='10',h='11',l='9',c='10',v='2',x=True))
        feed.ingest('testnet',payload);self.assertEqual(feed.snapshot('testnet')['candles'],[])
        payload['k'].update(i='1m',T=59999)
        feed.ingest('testnet',payload)
        self.assertEqual(feed.snapshot('testnet')['interval'],'1m')
        self.assertEqual(len(feed.snapshot('testnet')['candles']),1)
    def test_full_universe_scan_reaches_real_order_adapter(self):
        c=replace(self.c,mode='testnet');engine=Engine(c)
        ex=FakeExchange();ex.store=self.db;ex.offset=0
        engine.ex=ex;engine.executor.ex=ex
        engine.initialized=True;engine.last_sync=time.monotonic()
        engine.monitor=lambda:(100,100);engine.capital=lambda:(100,100)
        engine.last_monitor_time=time.monotonic()
        symbols=[f'COIN{i}USDT' for i in range(20)]
        end=int(time.time()*1000//60000)*60000-60000
        cs=minute_bars(end)
        market=dict(ask=10,bid=10,mark=10,spread_bps=1,funding=0,stale=False)
        rules=dict(tick='.001',step='.001',min_qty='.001',max_qty='1000',min_notional=5)
        engine.data=SimpleNamespace(symbols=symbols,refresh=lambda:None,candles=lambda symbol:cs,
            markets=lambda:{s:dict(market) for s in symbols},market=lambda symbol:dict(market),
            rules={s:dict(rules) for s in symbols})
        # Put the only qualified signal at the end of the universe. A five-pair
        # rotation would miss it here; a full scan must reach the order adapter.
        engine.strategy.evaluate=lambda symbol,rows:dict(side='BUY' if symbol==symbols[-1] else 'WAIT',
            price=10,atr=.01,bar_move=0,ts=cs[-1]['ts'],reason='Confirmed breakout above TRAMA',
            strategy='TRAMA + Trendlines with Breaks')
        engine.step()
        self.assertEqual(len(self.db.snapshot()['signals']),20)
        self.assertEqual(ex.order_calls,1)
        self.assertEqual(ex.protections,['STOP_MARKET','TAKE_PROFIT_MARKET'])
        trade=self.db.trades()[0]
        self.assertEqual(trade['mode'],'testnet');self.assertEqual(trade['status'],'OPEN')
        self.assertEqual(trade['timeframe'],'1m');self.assertEqual(trade['entry_order_id'],'123')
        self.assertEqual(next(s for s in self.db.snapshot()['signals'] if s['symbol']==symbols[-1])['entry_state'],'OPEN')


class EntryFailureTests(Fixture):
    def test_known_rejection_never_queries_or_fakes_a_fill(self):
        from helios.execution import Executor
        from helios.exchange import ExchangeError
        ex=FakeExchange();ex.store=self.db
        def rejected(*args,**kwargs):
            ex.order_calls+=1
            raise ExchangeError('Minimum notional rejected',ambiguous=False,code=-4164)
        ex.order=rejected
        executor=Executor(replace(self.c,mode='testnet'),self.db,ex,self.risk,'build')
        with self.assertRaises(ExchangeError):executor.enter('BTCUSDT',self.plan())
        self.assertEqual(ex.query_calls,0);self.assertEqual(self.db.trades(active=True),[])
        self.assertFalse(self.db.trades()[0]['entry_filled'])
        self.assertFalse(self.db.trades()[0]['audit_verified'])
    def test_setup_failure_leaves_no_false_position(self):
        from helios.execution import Executor
        from helios.exchange import ExchangeError
        ex=FakeExchange();ex.store=self.db
        def fail(*args):raise ExchangeError('Setup denied',ambiguous=False)
        ex.setup=fail
        executor=Executor(replace(self.c,mode='testnet'),self.db,ex,self.risk,'build')
        with self.assertRaises(ExchangeError):executor.enter('BTCUSDT',self.plan())
        self.assertEqual(ex.order_calls,0);self.assertEqual(self.db.trades(active=True),[])
    def test_read_error_is_actionable_without_secret_echo(self):
        from urllib.error import HTTPError
        import io
        from helios.exchange import ExchangeError
        ex=Binance('testnet');ex.key='sensitive-key';ex.secret='sensitive-secret'
        error=HTTPError('https://example.invalid?signature=secret',401,'Denied',{},io.BytesIO(b'{"code":-2015,"msg":"sensitive-key"}'))
        with patch('helios.exchange.urlopen',side_effect=error):
            with self.assertRaises(ExchangeError) as result:ex.account()
        message=str(result.exception)
        self.assertIn('-2015',message);self.assertNotIn('sensitive',message)
        self.assertNotIn('outcome unknown',message);self.assertFalse(result.exception.ambiguous)


class FillAcknowledgementTests(Fixture):
    def executor(self,ex):
        from helios.execution import Executor
        ex.store=self.db
        return Executor(replace(self.c,mode='testnet'),self.db,ex,self.risk,'build')
    def test_missing_ack_average_queries_original_order_once(self):
        ex=FakeExchange()
        def ack(symbol,side,quantity,client_id,reduce=False):
            ex.order_calls+=1
            return dict(orderId=123,status='FILLED',executedQty=quantity)
        ex.order=ack
        original_query=ex.query_order
        def query(symbol,client_id):
            self.assertEqual(self.db.trades()[0]['entry_order_id'],'123')
            return original_query(symbol,client_id)
        ex.query_order=query
        trade=self.executor(ex).enter('BTCUSDT',self.plan())
        self.assertEqual(ex.order_calls,1);self.assertEqual(ex.query_calls,1)
        self.assertEqual(trade['status'],'OPEN');self.assertTrue(trade['protected'])
        self.assertEqual(trade['entry'],10)
    def test_cumulative_quote_can_supply_average_without_reposting(self):
        ex=FakeExchange()
        def ack(symbol,side,quantity,client_id,reduce=False):
            ex.order_calls+=1
            return dict(orderId=123,status='FILLED',executedQty=quantity,cumQuote=str(float(quantity)*10))
        ex.order=ack
        trade=self.executor(ex).enter('BTCUSDT',self.plan())
        self.assertEqual(trade['entry'],10);self.assertEqual(ex.order_calls,1);self.assertEqual(ex.query_calls,0)

class ProtectiveTriggerTests(Fixture):
    def test_never_open_if_mark_already_crossed_planned_stop(self):
        from helios.risk import RiskRejected
        with self.assertRaisesRegex(RiskRejected,'protective triggers'):
            self.risk.plan(dict(side='BUY',price=10,atr=.001,bar_move=0),
                dict(ask=10,bid=10,mark=9.92,spread_bps=1,funding=0),
                dict(tick='.001',step='.001',min_qty='.001',max_qty='1000',min_notional=5),100,100)

if __name__=='__main__':unittest.main()
