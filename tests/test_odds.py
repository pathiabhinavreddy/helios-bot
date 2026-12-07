import math
import unittest
from dataclasses import replace
from unittest.mock import patch
from research.legacy_odds import LegacyOddsConfig as Config
from research.legacy_odds import OddsPredictor,barrier_outcome
from helios.risk import Risk,RiskRejected
from helios.execution import Executor
from helios.storage import Store
from helios.exchange import Binance,ExchangeError
from test_system import Fixture,FakeExchange
import test_multi


def series(n=400):
    out=[]
    for i in range(n):
        p=100+3*math.sin(i/13)+.01*i
        out.append(dict(ts=i*60000,open=p,close=p,high=p+.3,low=p-.3,volume=100,close_ts=i*60000+59999))
    return out

class BarrierModelTests(unittest.TestCase):
    def test_both_touched_assumes_stop_first(self):
        bars=series(4);bars[1].update(open=100,high=104,low=98,close=101)
        outcome,ret=barrier_outcome(bars,0,2,'BUY',.01,.02)
        self.assertEqual(outcome,'stop');self.assertEqual(ret,-1)
    def test_target_hit_label(self):
        bars=series(4);bars[1].update(open=100,high=103,low=99.5,close=102)
        self.assertEqual(barrier_outcome(bars,0,2,'BUY',.01,.02),('target',2))
    def test_timeout_remains_separate(self):
        bars=[dict(open=100,high=100.1,low=99.9,close=100) for _ in range(4)]
        self.assertEqual(barrier_outcome(bars,0,2,'BUY',.01,.02)[0],'timeout')
    def test_future_beyond_horizon_cannot_change_label(self):
        bars=series(20);a=barrier_outcome(bars,2,5,'SELL',.02,.04)
        for bar in bars[8:]:bar.update(high=10000,low=.01,close=.02)
        self.assertEqual(a,barrier_outcome(bars,2,5,'SELL',.02,.04))
    def test_no_fake_probability_with_short_history(self):
        model=OddsPredictor(Config());model.update({'XUSDT':series(50)})
        self.assertIsNone(model.estimate('XUSDT','BUY',100,99,103)['probability'])
    def test_probabilities_sum_and_temporal_purge(self):
        c=replace(Config(),odds_horizon_bars=20,odds_min_samples=20)
        model=OddsPredictor(c);model.update({'XUSDT':series(500)})
        f=model.estimate('XUSDT','BUY',100,99,102.5)
        self.assertAlmostEqual(f['probability']+f['stop_probability']+f['timeout_probability'],1)
        self.assertLess(f['train_last_label_bar'],f['holdout_first_origin_bar'])
        self.assertLessEqual(f['probability_low'],f['probability']);self.assertGreaterEqual(f['probability_high'],f['probability'])
        self.assertLessEqual(f['effective_samples'],f['neighbors'])
    def test_zero_observed_hits_is_not_a_certainty_forecast(self):
        c=replace(Config(),odds_horizon_bars=20,odds_min_samples=20)
        bars=[dict(ts=i*60000,open=100,high=100,low=100,close=100,volume=10) for i in range(500)]
        model=OddsPredictor(c);model.update({'XUSDT':bars})
        f=model.estimate('XUSDT','BUY',100,99,102)
        self.assertEqual(f['raw_target_frequency'],0)
        self.assertGreater(f['probability'],0);self.assertEqual(f['status'],'experimental')

    def test_nearest_target_preferred_over_distant_chart_target(self):
        model=OddsPredictor(Config())
        with patch.object(model,'estimate',return_value=dict(status='experimental',probability=.4,validated=False)):
            c=model.choose('X','BUY',100,99,[(103,'cost_adjusted_projection'),(104,'chart_structure')])
            self.assertEqual(c['target'],103)
    def test_historical_holdout_cannot_stretch_target(self):
        model=OddsPredictor(Config())
        def forecast(symbol,side,entry,stop,target):return dict(validated=True,expected_horizon_net_r=target-103,probability=.5)
        with patch.object(model,'estimate',forecast):
            self.assertEqual(model.choose('X','BUY',100,99,[(103,'chart_structure'),(104,'chart_structure')])['target'],103)

class LeverageRiskTests(Fixture):
    def new_risk(self):
        c=replace(self.c,leverage=15,reward_ratio=2,max_reward_ratio=5)
        return c,Risk(c,self.db)
    def plan_new(self,risk,**changes):
        signal=dict(side='BUY',price=10,atr=.01,bar_move=0,symbol='BTCUSDT')
        signal.update(changes)
        return risk.plan(signal,dict(ask=10,bid=10,mark=10,spread_bps=1,funding=0,leverage=15,maintenance_margin_rate=.004),
            dict(tick='.001',step='.001',min_qty='.001',max_qty='1000',min_notional=5),100,100)
    def test_default_is_15x_and_two_to_one_minimum(self):
        self.assertEqual(Config().leverage,15);self.assertEqual(Config().reward_ratio,2)
    def test_stop_behind_chart_support_and_net_rr_at_least_two(self):
        c,risk=self.new_risk();p=self.plan_new(risk,chart_context=dict(supports=[9.9],resistances=[10.5]))
        self.assertLess(p['stop'],9.9);self.assertGreaterEqual(p['reward_ratio'],2-1e-10)
        self.assertGreater(p['gross_reward_ratio'],2);self.assertLessEqual(p['planned_loss'],1)
        self.assertLess(p['leverage'],15)
        self.assertLessEqual(p['estimated_stop_loss_fraction_of_margin'],.10+1e-9)
    def test_low_margin_does_not_raise_account_risk_or_exposure(self):
        c,risk=self.new_risk();p=self.plan_new(risk)
        self.assertLessEqual(p['notional'],100);self.assertLessEqual(p['notional']/p['leverage'],11)
        self.assertLessEqual(p['planned_loss'],1)
    def test_daily_risk_reservation_blocks_another_full_risk_trade(self):
        c,risk=self.new_risk()
        self.db.set('risk',dict(day_start=100));self.db.set('portfolio',dict(open_stop_risk=2.5))
        with self.assertRaisesRegex(RiskRejected,'Open-stop risk'):self.plan_new(risk)
    def test_wide_chart_stop_can_lower_preferred_leverage(self):
        c,risk=self.new_risk();p=self.plan_new(risk,chart_context=dict(supports=[9.45],resistances=[]))
        self.assertLess(p['leverage'],15);self.assertGreaterEqual(p['leverage'],1)
    def test_actual_executor_requests_selected_leverage(self):
        c,risk=self.new_risk();p=self.plan_new(risk);ex=FakeExchange();ex.store=self.db
        seen=[];ex.setup=lambda symbol,leverage:seen.append(leverage)
        t=Executor(replace(c,mode='testnet'),self.db,ex,risk,'build').enter('BTCUSDT',p)
        self.assertEqual(seen,[p['leverage']]);self.assertGreaterEqual(t['reward_ratio'],2-1e-10)
    def test_wider_stop_selects_less_leverage_without_increasing_account_risk(self):
        c,risk=self.new_risk()
        narrow=self.plan_new(risk)
        wide=self.plan_new(risk,chart_context=dict(supports=[9.7],resistances=[]))
        self.assertLess(wide['leverage'],narrow['leverage'])
        for plan in (narrow,wide):
            self.assertLessEqual(plan['planned_loss'],1)
            self.assertLessEqual(plan['leverage'],15)
            self.assertLessEqual(plan['estimated_stop_loss_fraction_of_margin'],.10+1e-9)
    def test_more_volatile_trade_uses_less_leverage(self):
        c,risk=self.new_risk()
        low=self.plan_new(risk,atr=.01)
        high=self.plan_new(risk,atr=.1)
        self.assertLess(high['leverage'],low['leverage'])
        self.assertLessEqual(high['planned_loss'],1)
    def test_symbol_bracket_can_cap_preference(self):
        ex=Binance('testnet')
        rows=[dict(brackets=[dict(notionalFloor=0,notionalCap=1000,initialLeverage=10,maintMarginRatio=.01)])]
        with patch.object(ex,'request',return_value=rows):limits=ex.symbol_limits('XUSDT',15,100)
        self.assertEqual(limits['leverage'],10);self.assertEqual(limits['maintenance_margin_rate'],.01)

class LiquidationClearanceTests(Fixture):
    def fixtures(self):return test_multi.MultiplePositionTests.fixtures(self)
    def test_normal_15x_liquidation_distance_is_not_a_ten_percent_halt(self):
        trades,ex,executor=self.fixtures()
        for p in ex.ps:p['liquidationPrice']='9.4'
        executor.reconcile()
        self.assertEqual(len(self.db.trades(active=True)),2)
    def test_stop_too_near_liquidation_is_rejected(self):
        trades,ex,executor=self.fixtures()
        for p in ex.ps:p['liquidationPrice']='9.8'
        with self.assertRaisesRegex(ExchangeError,'clearance'):executor.reconcile()

if __name__=='__main__':unittest.main()
