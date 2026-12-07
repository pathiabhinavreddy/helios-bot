from dataclasses import replace
from test_system import Fixture
from helios.risk import Risk,RiskRejected
from helios.config import Config

class CalculatorTests(Fixture):
    def calculate(self,side='BUY',atr=.1,cap=30,available=500):
        c=replace(self.c,mode='testnet',adaptive_calculator=True,leverage=30,
                  max_notional_fraction=2,leverage_margin_risk_fraction=.2)
        return Risk(c,self.db).plan(dict(side=side,price=100,atr=atr,bar_move=0),
            dict(ask=100,bid=100,mark=100,spread_bps=1,funding=0,leverage=cap,maintenance_margin_rate=.005),
            dict(tick='.001',step='.001',min_qty='.001',max_qty='100000',min_notional=5),500,available)
    def test_long_short_budget_margin_and_protection(self):
        for side in ('BUY','SELL'):
            p=self.calculate(side)
            self.assertLessEqual(p['planned_loss'],5)
            self.assertLessEqual(p['notional'],1000)
            self.assertGreater(p['notional'],500)
            self.assertEqual(p['leverage'],30)
            self.assertAlmostEqual(p['estimated_margin'],p['notional']/30)
            self.assertGreaterEqual(p['reward_ratio'],1)
            self.assertTrue(p['stop']<p['entry']<p['target'] if side=='BUY' else p['target']<p['entry']<p['stop'])
    def test_volatility_widens_stop_reduces_size_and_leverage(self):
        calm=self.calculate();volatile=self.calculate(atr=.3)
        self.assertGreater(volatile['stop_loss_fraction'],calm['stop_loss_fraction'])
        self.assertLess(volatile['quantity'],calm['quantity'])
        self.assertLess(volatile['leverage'],calm['leverage'])
    def test_exchange_leverage_cap_and_available_margin(self):
        p=self.calculate(cap=20,available=10)
        self.assertEqual(p['leverage'],20)
        self.assertLessEqual(p['estimated_margin'],9)
    def test_too_small_volatility_rejects_unreachable_cost_target(self):
        with self.assertRaises(RiskRejected):self.calculate(atr=.01)
    def test_expanded_profile_cannot_run_live(self):
        for settings in ({'leverage':30},{'max_notional_fraction':2},{'adaptive_calculator':True}):
            with self.assertRaises(ValueError):replace(Config(),mode='live',**settings)
