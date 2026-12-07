from dataclasses import replace
from helios.config import Config
from helios.risk import Risk,RiskRejected,fixed_levels
from helios.execution import Executor
from helios.engine import Engine
from helios.marketdata import MarketFeed
from helios.exchange import ExchangeError
from test_system import Fixture,FakeExchange


class FixedExitTests(Fixture):
    def settings(self):return replace(self.c,exit_policy='fixed_price',leverage=15,take_profit_fraction=.0035,stop_loss_fraction=.00125)
    def new_plan(self,side='BUY',price=100,atr=.01,tick='.001',**changes):
        c=self.settings();signal=dict(side=side,price=price,atr=atr,bar_move=0,chart_context=dict(supports=[1],resistances=[100000]))
        market=dict(ask=price,bid=price,mark=price,spread_bps=1,funding=0,maintenance_margin_rate=.004)
        rules=dict(tick=tick,step='.001',min_qty='.001',max_qty='10000',min_notional=5);rules.update(changes)
        return Risk(c,self.db).plan(signal,market,rules,100,100)
    def test_exact_long_and_short_underlying_moves(self):
        long=self.new_plan();short=self.new_plan('SELL')
        self.assertEqual((long['stop'],long['target']),(99.875,100.35))
        self.assertEqual((short['stop'],short['target']),(100.125,99.65))
    def test_tick_rounding_never_widens_stop_or_target(self):
        for side in ('BUY','SELL'):
            stop,target=fixed_levels(100,side,'.01',.0035,.00125)
            self.assertLessEqual(abs(stop-100),.125+1e-10)
            self.assertLessEqual(abs(target-100),.35+1e-10)
    def test_coarse_tick_rejected(self):
        with self.assertRaises(RiskRejected):self.new_plan(tick='1')
    def test_size_caps_use_less_risk_without_widening_stop(self):
        plan=self.new_plan()
        self.assertLess(plan['planned_loss'],.5);self.assertLessEqual(plan['notional'],100)
        self.assertEqual(plan['stop'],99.875)
        self.assertLess(plan['reward_ratio'],2)
    def test_exchange_minimum_never_forces_oversizing(self):
        with self.assertRaises(RiskRejected):self.new_plan(min_notional=101)
    def test_adaptive_leverage_still_reduces_with_volatility(self):
        self.assertLess(self.new_plan(atr=1)['leverage'],self.new_plan(atr=.01)['leverage'])
    def test_protections_use_actual_fill_not_quote_for_both_sides(self):
        for index,side in enumerate(('BUY','SELL')):
            c=self.settings();plan=self.new_plan(side,price=10,tick='.000001')
            exchange=FakeExchange();exchange.store=self.db;original=exchange.order
            actual=10.001 if side=='BUY' else 9.999
            def fill(*args,**kwargs):result=original(*args,**kwargs);result['avgPrice']=actual;return result
            exchange.order=fill
            trade=Executor(replace(c,mode='testnet'),self.db,exchange,Risk(c,self.db),'test').enter('PAIR'+str(index)+'USDT',plan)
            expected=fixed_levels(actual,side,plan['tick'],.0035,.00125)
            self.assertEqual((trade['stop'],trade['target']),expected)
            self.assertEqual(trade['exit_basis'],'actual_filled_entry')
            self.assertEqual(exchange.order_calls,1);self.assertTrue(trade['protected'])
    def test_engine_and_market_feed_have_no_predictor(self):
        engine=Engine(self.settings());feed=MarketFeed()
        self.assertFalse(hasattr(engine,'odds'));self.assertFalse(hasattr(feed,'odds_predictor'))
        self.assertNotIn('odds_preview',feed.snapshot())
    def test_unrepresentable_filled_levels_raise_execution_fault_immediately(self):
        c=self.settings();plan=self.new_plan(price=1,tick='.001');exchange=FakeExchange();exchange.store=self.db
        original=exchange.order
        def fill(*args,**kwargs):result=original(*args,**kwargs);result['avgPrice']=.5;return result
        exchange.order=fill
        with self.assertRaises(ExchangeError):Executor(replace(c,mode='testnet'),self.db,exchange,Risk(c,self.db),'test').enter('BADUSDT',plan)
        self.assertTrue(self.db.get('halt'));self.assertEqual(exchange.protections,[])
    def test_default_policy_is_fixed(self):
        self.assertEqual(Config().exit_policy,'fixed_price')
