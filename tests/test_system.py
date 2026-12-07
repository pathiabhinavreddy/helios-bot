import tempfile, unittest, math, json
from unittest.mock import patch
from datetime import datetime, timezone
from dataclasses import replace
from urllib.request import urlopen, Request
from urllib.error import HTTPError, URLError
from helios.config import Config
from helios.storage import Store
from helios.risk import Risk, RiskRejected, grid
from helios.indicators import features
from research.legacy_model import Classifier
from helios.data import Collector
from helios.execution import Executor
from helios.exchange import ExchangeError, Binance
from helios.validation import validate, fingerprint
from helios.engine import Engine
from helios.env import load_dotenv
from helios.server import serve

class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.c=Config(database=self.tmp.name+'/bot.db',leverage=2,reward_ratio=5,history_bars=700,max_target_atr=0,selective_entries=False,exit_policy='legacy_chart')
        self.db=Store(self.c.database);self.risk=Risk(self.c,self.db)
    def tearDown(self): self.tmp.cleanup()
    def plan(self,equity=100,available=None,side='BUY',rules=None):
        return self.risk.plan(dict(side=side,price=10,atr=.1,bar_move=.001),
           dict(ask=10,bid=10,mark=10,spread_bps=1,funding=0),
           rules or dict(tick='.01',step='.01',min_qty='.01',max_qty='10000',min_notional=5),
           equity,equity if available is None else available)

class RiskTests(Fixture):
    def test_disabled_daily_cutoff_does_not_halt_after_three_dollars(self):
        risk=Risk(replace(self.c,daily_loss_fraction=0),self.db)
        now=datetime(2026,1,1,tzinfo=timezone.utc)
        self.assertTrue(risk.check_equity(100,now))
        self.assertTrue(risk.check_equity(96,now))
        self.assertIsNone(self.db.get('risk')['daily_loss_limit'])
        self.assertFalse(self.db.get('risk')['daily_loss_enabled'])
        self.assertEqual(self.db.get('risk')['daily_pnl'],-4)
        self.assertFalse(risk.check_equity(90,now))
        self.assertIn('Peak equity drawdown',self.db.get('halt'))

    def test_disabled_daily_cutoff_does_not_restrict_sizing_after_daily_loss(self):
        risk=Risk(replace(self.c,daily_loss_fraction=0),self.db)
        self.db.set('risk',dict(day_start=100))
        p=risk.plan(dict(side='BUY',price=10,atr=.1,bar_move=0),
            dict(ask=10,bid=10,mark=10,spread_bps=1,funding=0),
            dict(tick='.01',step='.01',min_qty='.01',max_qty='10000',min_notional=5),96,96)
        self.assertLessEqual(p['planned_loss'],.96)
        self.db.set('portfolio',dict(open_stop_risk=2.5))
        with self.assertRaisesRegex(RiskRejected,'Open-stop risk'):risk.plan(
            dict(side='BUY',price=10,atr=.1,bar_move=0),dict(ask=10,bid=10,mark=10,spread_bps=1,funding=0),
            dict(tick='.01',step='.01',min_qty='.01',max_qty='10000',min_notional=5),96,96)

    def test_compounding(self):
        a,b=self.plan(),self.plan(150)
        self.assertEqual(a['budget'],1);self.assertEqual(b['budget'],1.5)
        self.assertGreater(b['quantity'],a['quantity']);self.assertLessEqual(b['planned_loss'],1.5)
        self.assertGreaterEqual(a['reward_ratio']+1e-10,5)
    def test_daily_latch_survives_restart(self):
        now=datetime(2026,1,1,tzinfo=timezone.utc)
        self.assertTrue(self.risk.check_equity(100,now))
        other=Risk(self.c,Store(self.c.database))
        self.assertFalse(other.check_equity(97,now));self.assertFalse(other.check_equity(120,now))
    def test_day_rollover_preserves_halt(self):
        self.risk.check_equity(100,datetime(2026,1,1,tzinfo=timezone.utc))
        self.risk.check_equity(97,datetime(2026,1,1,tzinfo=timezone.utc))
        self.risk.check_equity(100,datetime(2026,1,2,tzinfo=timezone.utc))
        self.assertEqual(self.db.get('risk')['day_start'],100);self.assertTrue(self.db.get('halt'))
    def test_drawdown(self):
        self.risk.check_equity(120,datetime(2026,1,1,tzinfo=timezone.utc))
        self.assertFalse(self.risk.check_equity(108,datetime(2026,1,2,tzinfo=timezone.utc)))
    def test_nan_halts(self):self.assertFalse(self.risk.check_equity(math.nan))
    def test_minimum_filter(self):
        with self.assertRaises(RiskRejected):self.plan(rules=dict(tick='.01',step='1',min_qty='10',max_qty='100',min_notional=100))
    def test_notional_cap(self):
        self.risk=Risk(replace(self.c,max_notional_fraction=.1),self.db)
        with self.assertRaises(RiskRejected):self.plan()
    def test_margin_limit(self):
        with self.assertRaises(RiskRejected):self.plan(available=1)
    def test_danger_guards(self):
        s=dict(price=10,atr=.1,bar_move=.001);m=dict(mark=10,spread_bps=1,funding=0)
        for bad in [dict(spread_bps=100),dict(funding=.1),dict(mark=15),dict(mark=math.nan)]:
            with self.assertRaises(RiskRejected):self.risk.market_check(s,dict(m,**bad))
        with self.assertRaises(RiskRejected):self.risk.market_check(dict(s,bar_move=.05),m)
    def test_decimal_grid(self):
        self.assertEqual(grid(.123456,'.001'),.123);self.assertEqual(grid(.123456,'.001',True),.124)
    def test_short_brackets(self):
        p=self.plan(side='SELL');self.assertLess(p['target'],p['entry']);self.assertGreater(p['stop'],p['entry'])
        self.assertGreaterEqual(p['reward_ratio']+1e-10,5)
    def test_latched_cannot_enter(self):
        self.risk.halt('test')
        with self.assertRaises(RiskRejected):self.plan()

class FakeExchange:
    def __init__(self,unknown=False,bad_stop=False):
        self.unknown=unknown;self.bad_stop=bad_stop;self.order_calls=0;self.query_calls=0;self.protections=[];self.store=None
    def setup(self,*args):pass
    def order(self,symbol,side,quantity,client_id,reduce=False):
        self.order_calls+=1
        assert self.store.trades(active=True),'Intent must exist before exchange write'
        if self.unknown:raise ExchangeError('unknown')
        return dict(orderId=123,executedQty=quantity,avgPrice=10,status='FILLED')
    def query_order(self,*args):
        self.query_calls+=1;return dict(orderId=123,executedQty='5.55',avgPrice=10,status='FILLED')
    def protect(self,symbol,side,price,kind,cid):
        if self.bad_stop:raise ExchangeError('rejected')
        self.protections.append(kind);return dict(algoId=len(self.protections))
    def request(self,*args):return dict(algoStatus='NEW')

class ExecutionTests(Fixture):
    def real_executor(self,ex):
        ex.store=self.db;return Executor(replace(self.c,mode='testnet'),self.db,ex,self.risk,'build')
    def sim(self):return Executor(self.c,self.db,None,self.risk,'build')
    def test_unknown_entry_queried_once_no_duplicate(self):
        ex=FakeExchange(unknown=True);self.real_executor(ex).enter('ABCUSDT',self.plan())
        self.assertEqual(ex.order_calls,1);self.assertEqual(ex.query_calls,1)
        self.assertEqual(ex.protections,['STOP_MARKET','TAKE_PROFIT_MARKET'])
        self.assertEqual(self.db.trades()[0]['status'],'OPEN')
    def test_failed_stop_latches(self):
        ex=FakeExchange(bad_stop=True)
        with self.assertRaises(ExchangeError):self.real_executor(ex).enter('ABCUSDT',self.plan())
        self.assertTrue(self.db.get('halt'));self.assertEqual(self.db.trades()[0]['status'],'FILLED')
    def test_same_pair_cannot_stack_protective_positions(self):
        ex=FakeExchange();e=self.real_executor(ex);e.enter('ABCUSDT',self.plan());e.enter('ABCUSDT',self.plan())
        self.assertEqual(ex.order_calls,1)
    def test_both_barriers_assumes_stop_first(self):
        e=self.sim();p=self.plan();p['entry_bar_ts']=1;e.enter('ABCUSDT',p)
        e.mark_simulated({'ABCUSDT':dict(mark=10)},{'ABCUSDT':dict(ts=2,open=10,low=1,high=20)})
        self.assertEqual(self.db.trades()[0]['close_reason'],'stop');self.assertLess(self.db.trades()[0]['pnl'],0)
    def test_entry_bar_not_used_for_stops(self):
        e=self.sim();p=self.plan();p['entry_bar_ts']=1;e.enter('ABCUSDT',p)
        e.mark_simulated({'ABCUSDT':dict(mark=10)},{'ABCUSDT':dict(ts=1,open=10,low=1,high=20)})
        self.assertEqual(self.db.trades()[0]['status'],'OPEN')
    def test_gap_exit_uses_worse_open(self):
        e=self.sim();p=self.plan();p['entry_bar_ts']=1;e.enter('ABCUSDT',p)
        e.mark_simulated({'ABCUSDT':dict(mark=9)},{'ABCUSDT':dict(ts=2,open=9,low=8,high=9.5)})
        self.assertLess(self.db.trades()[0]['exit'],9)

class ModelDataTests(Fixture):
    def data(self):d=Collector(None,self.c);d.initialize();return d
    def test_pair_count_and_history(self):
        d=self.data();self.assertEqual(len(d.symbols),30);self.assertEqual(len(d.candles('BTCUSDT')),700)
    def test_causal_indicators(self):
        cs=self.data().candles('BTCUSDT');self.assertEqual(features(cs[:650])[-1],features(cs)[649])
    def test_purged_holdout(self):
        fs=features(self.data().candles('BTCUSDT'));m=Classifier();r=m.fit(fs)
        self.assertGreaterEqual(r['test_samples'],60);self.assertLess(r['train_end_ts'],fs[-r['test_samples']-3]['ts'])
        self.assertTrue(0<m.predict(fs[-1]['x'])<1)
    def test_model_rejects_short_history(self):
        self.assertIsNone(Classifier().fit(features(self.data().candles('BTCUSDT')[:150])))
    def test_safety_config_validation(self):
        for kw in [dict(pair_count=10),dict(risk_fraction=.02),dict(daily_loss_fraction=.1),dict(leverage=21)]:
            with self.assertRaises(ValueError):replace(self.c,**kw)
    def test_demo_cannot_validate_live(self):
        r=validate(self.c.database,fingerprint(self.c));self.assertFalse(r['passed']);self.assertEqual(r['trades'],0)
    def test_live_default_disabled(self):
        with self.assertRaisesRegex(ValueError,'disabled'):Engine(replace(self.c,mode='live')).initialize()
    def test_mode_databases_separate(self):
        Engine(self.c)
        with self.assertRaises(ValueError):Engine(replace(self.c,mode='paper'))
    def test_changed_build_blocks_reuse(self):
        Engine(self.c)
        with self.assertRaises(ValueError):Engine(replace(self.c,ml_threshold=.65))
    def test_no_mutation_retry(self):
        ex=Binance('testnet');ex.key='test';ex.secret='test'
        with patch('helios.exchange.urlopen',side_effect=URLError('failed')) as mock:
            with self.assertRaises(ExchangeError):ex.order('ABCUSDT','BUY','1','id')
            self.assertEqual(mock.call_count,1)
    def test_testnet_url(self):self.assertEqual(Binance('testnet').base,'https://demo-fapi.binance.com')

class ServerTests(Fixture):
    def test_dashboard_and_rebinding_guard(self):
        s=serve(self.c.database,0,True)
        try:
            with urlopen(f'http://127.0.0.1:{s.server_port}/api/state') as r:
                self.assertIn('risk',json.load(r));self.assertIn("default-src 'self'",r.headers['Content-Security-Policy'])
            with self.assertRaises(HTTPError) as caught:
                urlopen(Request(f'http://127.0.0.1:{s.server_port}/api/state',headers={'Host':'attacker.example'}))
            caught.exception.close()
        finally:s.shutdown();s.server_close()


class LifecycleExchange(FakeExchange):
    def __init__(self):
        super().__init__();self.ps=[];self.standard=[];self.conditional=[];self.fill_rows=[];self.states={};self.closed=False
    def positions(self):return self.ps
    def open_orders(self):return self.standard
    def algos(self):return self.conditional
    def fills(self,*args):return self.fill_rows
    def request(self,method,path,params=None,signed=False):
        if path=='/fapi/v1/algoOrder':return self.states[str(params['algoId'])]
        return {}
    def cancel_algo(self,id):
        assert not self.ps,'Must not cancel protection before flat'
        self.conditional=[a for a in self.conditional if str(a['algoId'])!=str(id)]
    def order(self,symbol,side,quantity,client_id,reduce=False):
        self.order_calls+=1
        if reduce:self.ps=[];self.closed=True
        return dict(orderId=456,executedQty=quantity,avgPrice=10,status='FILLED')

class ReconciliationTests(Fixture):
    def build(self):
        self.ex=LifecycleExchange();self.e=Executor(replace(self.c,mode='testnet'),self.db,self.ex,self.risk,'build')
        self.t=dict(self.plan(),id='test',mode='testnet',symbol='ABCUSDT',status='OPEN',opened=1,
                    entry_order_id='123',stop_algo='1',target_algo='2',protected=True)
        self.db.trade(self.t)
        self.ex.ps=[dict(symbol='ABCUSDT',positionAmt=str(self.t['quantity']),markPrice='10',liquidationPrice='0')]
        self.ex.conditional=[dict(algoId=i,symbol='ABCUSDT',clientAlgoId='test'+str(i)) for i in ('1','2')]
        for i,kind,price in [('1','STOP_MARKET',self.t['stop']),('2','TAKE_PROFIT_MARKET',self.t['target'])]:
            self.ex.states[i]=dict(algoStatus='NEW',symbol='ABCUSDT',orderType=kind,closePosition=True,
                                  workingType='MARK_PRICE',side='SELL',triggerPrice=str(price),actualOrderId='0')
        return self.e
    def test_restart_reconciles_protected_position(self):
        self.build().reconcile();self.assertEqual(self.db.trades()[0]['status'],'OPEN')
    def test_missing_stop_fails_closed(self):
        e=self.build();self.ex.states['1']['algoStatus']='CANCELED'
        with self.assertRaises(ExchangeError):e.reconcile()
    def test_altered_stop_fails_closed(self):
        e=self.build();self.ex.states['1']['triggerPrice']='1'
        with self.assertRaises(ExchangeError):e.reconcile()
    def test_unknown_account_exposure_rejected(self):
        e=self.build();self.ex.ps.append(dict(symbol='OTHERUSDT',positionAmt='1'))
        with self.assertRaises(ExchangeError):e.reconcile()
    def test_external_orders_rejected(self):
        e=self.build();self.ex.standard=[dict(orderId=999)]
        with self.assertRaises(ExchangeError):e.reconcile()
    def test_flat_audits_exchange_fills_and_cancels_siblings(self):
        e=self.build();self.ex.ps=[];self.ex.states['1'].update(algoStatus='FINISHED',actualOrderId='456')
        q=str(self.t['quantity'])
        self.ex.fill_rows=[dict(orderId='123',side='BUY',qty=q,commissionAsset='USDT',commission='.01',realizedPnl='0',time=1100),
                           dict(orderId='456',side='SELL',qty=q,commissionAsset='USDT',commission='.01',realizedPnl='-.9',time=2100)]
        e.reconcile();t=self.db.trades()[0]
        self.assertEqual(t['status'],'CLOSED');self.assertTrue(t['audit_verified']);self.assertAlmostEqual(t['pnl'],-.92)
        self.assertEqual(self.ex.conditional,[])
    def test_incomplete_fill_history_refuses_audit(self):
        e=self.build();self.ex.ps=[]
        with self.assertRaises(ExchangeError):e.reconcile()
        self.assertEqual(self.db.trades()[0]['status'],'OPEN')
    def test_emergency_uses_reduce_only_and_confirms_flat(self):
        e=self.build()
        q=str(self.t['quantity'])
        self.ex.fill_rows=[dict(orderId='123',side='BUY',qty=q,commissionAsset='USDT',commission='.01',realizedPnl='0',time=1100),
                           dict(orderId='456',side='SELL',qty=q,commissionAsset='USDT',commission='.01',realizedPnl='-.9',time=2100)]
        e.emergency();self.assertTrue(self.ex.closed);self.assertEqual(self.ex.order_calls,1)
        self.assertEqual(self.db.trades()[0]['status'],'CLOSED')
    def test_nonfinite_config_refused(self):
        with self.assertRaises(ValueError):replace(self.c,starting_capital=math.nan)
    def test_engine_records_all_pairs_and_equity(self):
        e=Engine(self.c);e.step()
        s=self.db.snapshot();self.assertEqual(len(s['signals']),30);self.assertEqual(s['status']['state'],'RUNNING')
        self.assertGreater(len(s['equity']),0);self.assertEqual(s['risk']['risk_budget'],1)

class EnvTests(unittest.TestCase):
    def test_load_dotenv(self):
        import os
        with tempfile.NamedTemporaryFile('w', delete=False) as f:
            f.write("# comment\nTEST_KEY_FOO=hello_world\nTEST_KEY_QUOTED=\"spaced val\"\n")
            f_name = f.name
        try:
            self.assertTrue(load_dotenv(f_name))
            self.assertEqual(os.environ.get('TEST_KEY_FOO'), 'hello_world')
            self.assertEqual(os.environ.get('TEST_KEY_QUOTED'), 'spaced val')
        finally:
            os.remove(f_name)
            os.environ.pop('TEST_KEY_FOO', None)
            os.environ.pop('TEST_KEY_QUOTED', None)

    def test_load_dotenv_missing_file(self):
        self.assertFalse(load_dotenv('nonexistent_file_path.env'))


class AccountAllocationTests(Fixture):
    def engine(self,multi=False,hedge=False):
        from types import SimpleNamespace
        import time
        e=Engine(replace(self.c,mode='testnet'))
        assets=[dict(asset='USDT',walletBalance='1000',unrealizedProfit='0',availableBalance='1000'),
                dict(asset='BTC',walletBalance='1',unrealizedProfit='0',availableBalance='1')]
        def request(method,path,**kwargs):
            if path=='/fapi/v1/multiAssetsMargin':return dict(multiAssetsMargin=multi)
            if path=='/fapi/v1/positionSide/dual':return dict(dualSidePosition=hedge)
            raise AssertionError('Unexpected endpoint')
        e.ex=SimpleNamespace(account=lambda:dict(assets=assets),request=request)
        self.db.set('income_cursor',int(time.time()*1000)+10000)
        self.db.set('account_baseline',1000)
        return e
    def test_unrelated_demo_wallet_assets_do_not_inflate_allocation(self):
        self.assertEqual(self.engine().capital(),(100,100))
    def test_multi_asset_margin_still_rejected(self):
        with self.assertRaises(ExchangeError):self.engine(multi=True).capital()
    def test_hedge_mode_still_rejected(self):
        with self.assertRaises(ExchangeError):self.engine(hedge=True).capital()
    def test_missing_mode_flags_fail_closed(self):
        e=self.engine();e.ex.request=lambda *args,**kwargs:{}
        with self.assertRaises(ExchangeError):e.capital()


class SpreadPolicyTests(Fixture):
    def test_wide_spread_rejects_entry_without_global_danger(self):
        with self.assertRaises(RiskRejected) as result:
            self.risk.market_check(dict(price=10,atr=.1,bar_move=0),dict(mark=10,spread_bps=100,funding=0))
        self.assertFalse(result.exception.shutdown)
    def test_extreme_volatility_is_classified_as_dangerous(self):
        with self.assertRaises(RiskRejected) as result:
            self.risk.market_check(dict(price=10,atr=1,bar_move=0),dict(mark=10,spread_bps=0,funding=0))
        self.assertTrue(result.exception.shutdown)
    def test_scanner_skips_unowned_illiquid_pairs(self):
        e=Engine(self.c);e.initialize()
        original=e.data.market
        def wide(symbol):
            return dict(original(symbol),spread_bps=100)
        e.data.market=wide;e.step()
        self.assertIsNone(e.db.get('halt'))
        self.assertEqual(len(e.db.snapshot()['signals']),30)
        self.assertEqual(e.db.trades(),[])
        self.assertTrue(all(s['side']=='WAIT' for s in e.db.snapshot()['signals']))


class MarketHazardScopeTests(Fixture):
    def make_engine(self,hazard_symbol):
        e=Engine(self.c);e.initialize()
        original=e.data.market
        strategy=e.strategy.evaluate
        def market(symbol):
            return dict(original(symbol),funding=.01 if symbol==hazard_symbol else 0)
        def waiting(symbol,candles):
            return dict(strategy(symbol,candles),side='WAIT')
        e.data.market=market;e.strategy.evaluate=waiting
        return e
    def test_unowned_altcoin_extreme_funding_skipped(self):
        e=self.make_engine('ETHUSDT');e.step()
        self.assertIsNone(e.db.get('halt'));self.assertEqual(e.db.trades(),[])
        eth=next(s for s in e.db.snapshot()['signals'] if s['symbol']=='ETHUSDT')
        self.assertEqual(eth['side'],'WAIT');self.assertEqual(eth['reason'],'Extreme funding')
    def test_benchmark_extreme_funding_halts(self):
        e=self.make_engine('BTCUSDT');e.step()
        self.assertIn('Extreme funding',e.db.get('halt'))
        self.assertEqual(e.db.trades(),[])


class OwnedHazardTests(Fixture):
    def test_owned_pair_dangerous_hazards_latch_even_with_wide_spread(self):
        for index,change in enumerate((dict(funding=.01,spread_bps=100),dict(mark=1,spread_bps=100))):
            with self.subTest(hazard=change):
                c=replace(self.c,database=self.tmp.name+f'/owned{index}.db')
                e=Engine(c);e.initialize()
                e.executor.enter('ETHUSDT',self.plan())
                e.monitor=lambda:(100,100)
                original=e.data.market
                def market(symbol):
                    return dict(original(symbol),**change) if symbol=='ETHUSDT' else original(symbol)
                e.data.market=market
                e.strategy.evaluate=lambda symbol,bars:dict(side='WAIT',reason='Fixture waits for a signal',price=bars[-1]['close'],
                    atr=bars[-1]['close']*.01,bar_move=0,ts=bars[-1]['ts'])
                e.step()
                self.assertTrue(e.db.get('halt').startswith('ETHUSDT:'))
                self.assertEqual(e.db.get('status')['state'],'STOPPED')

    def test_owned_pair_wide_spread_retains_position_and_protections(self):
        e=Engine(self.c);e.initialize()
        e.executor.enter('ETHUSDT',self.plan())
        before=e.db.trades(active=True)
        e.monitor=lambda:(100,100)
        original=e.data.market
        def market(symbol):
            value=original(symbol)
            return dict(value,spread_bps=100) if symbol=='ETHUSDT' else value
        e.data.market=market
        e.strategy.evaluate=lambda symbol,bars:dict(side='WAIT',reason='Waiting',price=bars[-1]['close'],
            atr=bars[-1]['close']*.01,bar_move=0,ts=bars[-1]['ts'])
        with patch.object(e.executor,'emergency') as emergency,patch.object(e.executor,'enter') as entry:
            e.step();e.step()
        emergency.assert_not_called();entry.assert_not_called()
        self.assertIsNone(e.db.get('halt'))
        self.assertEqual(e.db.get('status')['state'],'RUNNING')
        self.assertEqual(e.db.trades(active=True),before)
        signal=next(s for s in e.db.snapshot()['signals'] if s['symbol']=='ETHUSDT')
        self.assertEqual(signal['entry_state'],'BLOCKED_MARKET')
        self.assertIn('SL/TP retained',signal['reason'])
        warnings=[v for v in e.db.snapshot()['events'] if 'protective orders retained' in v['message']]
        self.assertEqual(len(warnings),1)

if __name__=='__main__':unittest.main()
