import json,time
from dataclasses import replace
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from helios.server import serve
from helios.engine import Engine
from helios.risk import Risk,RiskRejected
from helios.exchange import ExchangeError
from test_system import Fixture
import test_multi


class ManualHTTPTests(Fixture):
    def setUp(self):
        super().setUp();self.db.set('config',self.c.public());self.db.set('status',dict(updated=time.time()))
        self.db.trade(dict(id='trade1',mode='demo',symbol='ETHUSDT',status='OPEN',opened=1))
        self.server=serve(self.c.database,0,background=True,controls=True)
        self.base='http://127.0.0.1:'+str(self.server.server_port)
    def tearDown(self):
        self.server.shutdown();self.server.server_close();super().tearDown()
    def post(self,origin=None,token=None):
        return urlopen(Request(self.base+'/api/close',data=b'{"trade_id":"trade1"}',headers={
            'Content-Type':'application/json','Origin':origin or self.base,'X-Helios-Token':self.server.control_token if token is None else token}),timeout=3)
    def test_request_is_queued_and_duplicate_click_is_idempotent(self):
        for _ in range(2):
            with self.post() as response:self.assertEqual(json.load(response)['status'],'PENDING')
        self.assertEqual(len(self.db.close_requests()),1)
        self.assertEqual(self.db.trades(active=True)[0]['status'],'OPEN')
    def test_cross_origin_rejected(self):
        with self.assertRaises(HTTPError) as error:self.post(origin='https://attacker.invalid')
        self.assertEqual(error.exception.code,403);error.exception.close()
        self.assertEqual(self.db.close_requests(),[])
    def test_engine_stop_is_queued_without_exchange_execution(self):
        request=Request(self.base+'/api/engine',data=b'{"action":"stop"}',headers={'Content-Type':'application/json','Origin':self.base,'X-Helios-Token':self.server.control_token})
        with urlopen(request) as response:self.assertEqual(json.load(response)['status'],'PENDING')
        self.assertTrue(self.db.get('entry_stopped'));self.assertEqual(self.db.trades()[0]['status'],'OPEN')
    def test_engine_command_rejects_untrusted_origin(self):
        request=Request(self.base+'/api/engine',data=b'{"action":"start"}',headers={'Content-Type':'application/json','Origin':'https://untrusted.invalid','X-Helios-Token':self.server.control_token})
        with self.assertRaises(HTTPError) as error:urlopen(request)
        self.assertEqual(error.exception.code,403);error.exception.close();self.assertIsNone(self.db.get('engine_command'))
    def test_stop_is_available_even_when_engine_heartbeat_is_old(self):
        self.db.set('status',dict(updated=time.time()-60))
        request=Request(self.base+'/api/engine',data=b'{"action":"stop"}',headers={'Content-Type':'application/json','Origin':self.base,'X-Helios-Token':self.server.control_token})
        with urlopen(request) as response:self.assertEqual(response.status,202)
        self.assertTrue(self.db.get('entry_stopped'))
    def test_missing_token_rejected(self):
        with self.assertRaises(HTTPError) as error:self.post(token='')
        self.assertEqual(error.exception.code,403);error.exception.close()
    def test_old_engine_heartbeat_rejected(self):
        self.db.set('status',dict(updated=time.time()-60))
        with self.assertRaises(HTTPError) as error:self.post()
        self.assertEqual(error.exception.code,409);error.exception.close()
    def test_closed_trade_cannot_enqueue_new_order(self):
        trade=self.db.trades()[0];trade['status']='CLOSED';self.db.trade(trade)
        with self.assertRaises(HTTPError) as error:self.post()
        self.assertEqual(error.exception.code,409);error.exception.close()
    def test_read_only_dashboard_cannot_enqueue_close(self):
        self.server.shutdown();self.server.server_close()
        self.server=serve(self.c.database,0,background=True)
        self.base='http://127.0.0.1:'+str(self.server.server_port)
        with self.assertRaises(HTTPError) as error:self.post()
        self.assertEqual(error.exception.code,403);error.exception.close()


class ManualExecutorTests(Fixture):
    def setup_real(self):
        trades,exchange,executor=test_multi.MultiplePositionTests.fixtures(self)
        exchange.fill_rows[trades[0]['symbol']]=test_multi.MultiplePositionTests.fill(self,trades[0],'close'+trades[0]['symbol'])
        return trades,exchange,executor
    def test_manual_close_is_reduce_only_and_preserves_other_symbol(self):
        trades,exchange,executor=self.setup_real();executor.manual_close(trades[0]['id'])
        self.assertEqual(exchange.close_calls,[trades[0]['symbol']])
        self.assertEqual([t['symbol'] for t in self.db.trades(active=True)],[trades[1]['symbol']])
        self.assertEqual(set(exchange.cancelled),{trades[0]['stop_algo'],trades[0]['target_algo']})
        closed=next(t for t in self.db.trades() if t['id']==trades[0]['id'])
        self.assertEqual(closed['close_reason'],'MANUAL')
    def test_ambiguous_manual_write_queries_original_id_without_reposting(self):
        trades,exchange,executor=self.setup_real();original=exchange.order;queries=[]
        def ambiguous(*args,**kwargs):original(*args,**kwargs);raise ExchangeError('Unknown write',ambiguous=True)
        exchange.order=ambiguous
        exchange.query_order=lambda symbol,client_id:(queries.append(client_id) or dict(orderId='close'+symbol))
        executor.manual_close(trades[0]['id'])
        self.assertEqual(len(exchange.close_calls),1);self.assertEqual(queries,[trades[0]['id']+'m'])
    def test_engine_consumes_close_once_and_simulates_market_exit(self):
        engine=Engine(self.c);engine.initialize()
        trade=engine.executor.enter('ETHUSDT',self.plan());self.db.queue_close(trade['id'])
        engine.monitor=lambda:(100,100)
        engine.strategy.evaluate=lambda symbol,bars:dict(side='WAIT',reason='Waiting',price=bars[-1]['close'],atr=bars[-1]['close']*.01,bar_move=0,ts=bars[-1]['ts'])
        engine.step();engine.step()
        self.assertEqual(self.db.close_requests()[0]['status'],'DONE')
        self.assertEqual(self.db.trades()[0]['close_reason'],'MANUAL')
        self.assertEqual(self.db.trades()[0]['status'],'CLOSED')
    def test_unconfirmed_close_never_cancels_protection(self):
        trades,exchange,executor=self.setup_real()
        exchange.order=lambda *args,**kwargs:dict(orderId='pending')
        with self.assertRaises(ExchangeError):executor.manual_close(trades[0]['id'])
        self.assertEqual(exchange.cancelled,[])
        self.assertEqual(len(self.db.trades(active=True)),2)
    def test_submitted_command_is_not_blindly_reposted_after_restart(self):
        engine=Engine(self.c);engine.initialize();trade=engine.executor.enter('ETHUSDT',self.plan())
        command=self.db.queue_close(trade['id']);command['status']='SUBMITTED';self.db.set('manual_close:'+trade['id'],command)
        engine.monitor=lambda:(100,100)
        from unittest.mock import patch
        with patch.object(engine.executor,'manual_close') as close:engine.step()
        close.assert_not_called();self.assertEqual(self.db.get('status')['state'],'WAITING_DATA')
        self.assertEqual(len(self.db.trades(active=True)),1)


class NearTargetTests(Fixture):
    def plan_new(self,atr):
        config=replace(self.c,reward_ratio=2,max_reward_ratio=2.5,max_target_atr=12,leverage=15)
        return Risk(config,self.db).plan(dict(side='BUY',price=10,atr=atr,bar_move=0),
            dict(ask=10,bid=10,mark=10,spread_bps=1,funding=0,maintenance_margin_rate=.004),
            dict(tick='.001',step='.001',min_qty='.001',max_qty='1000',min_notional=5),100,100)
    def test_target_is_near_minimum_and_within_volatility_cap(self):
        plan=self.plan_new(.1)
        self.assertGreaterEqual(plan['reward_ratio']+1e-10,2)
        self.assertLess(plan['reward_ratio'],2.01)
        self.assertLessEqual(abs(plan['target']-plan['entry']),1.2)
    def test_quiet_market_is_skipped_instead_of_projecting_distant_target(self):
        with self.assertRaisesRegex(RiskRejected,'volatility cap'):self.plan_new(.01)
