import math
import unittest
from unittest.mock import patch
from dataclasses import replace
from helios.config import Config
from helios.luxalgo import trama_series,trendlines_series,adaptive_series
from helios.strategy import Strategy
from helios.validation import live_status
from test_system import Fixture


def bars(values):
    return [dict(ts=i*300000,close_ts=i*300000+299999,open=v,high=v+1,low=v-1,close=v,volume=10) for i,v in enumerate(values)]

class IndicatorTests(unittest.TestCase):
    def test_trama_warmup_and_explicit_recurrence(self):
        result=trama_series(bars([10,11,12,13]),3)
        self.assertFalse(result[1]['trama_ready'])
        self.assertEqual(result[1]['trama'],11)
        self.assertAlmostEqual(result[2]['trama_tc'],4/9)
        self.assertAlmostEqual(result[2]['trama'],11+4/9)
        self.assertAlmostEqual(result[3]['trama_tc'],1)
        self.assertEqual(result[3]['trama'],13)
    def test_constant_market_trama_stays_constant(self):
        self.assertTrue(all(v['trama']==10 for v in trama_series(bars([10]*120))))
    def test_no_pivot_before_right_hand_confirmation(self):
        cs=bars([10,11,15,12,11,10]);out=trendlines_series(cs,2,0)
        self.assertFalse(any(v['upper_ready'] for v in out[:4]))
        self.assertEqual(out[4]['pivot_high'],16)
        self.assertEqual(out[4]['pivot_ts'],cs[2]['ts'])
        self.assertEqual(out[4]['trend_upper'],16)
    def test_pivot_slope_uses_confirmation_bar_atr(self):
        cs=bars([10,11,15,12,11,10]);out=trendlines_series(cs,2)
        self.assertAlmostEqual(out[4]['trend_upper'],16-out[4]['trend_slope']*2)
        self.assertAlmostEqual(out[5]['trend_upper'],out[4]['trend_upper']-out[4]['slope_high'])
    def test_break_fires_once_per_pivot(self):
        cs=bars([10,11,15,12,11,17,18]);out=trendlines_series(cs,2,0)
        self.assertTrue(out[5]['upper_break']);self.assertFalse(out[6]['upper_break'])
    def test_lower_break_is_symmetric(self):
        cs=bars([20,19,15,18,19,13,12]);out=trendlines_series(cs,2,0)
        self.assertTrue(out[5]['lower_break']);self.assertFalse(out[6]['lower_break'])
    def test_plateau_selects_rightmost_pivot(self):
        cs=bars([10,11,15,15,12,11]);out=trendlines_series(cs,2,0)
        self.assertIsNone(out[4]['pivot_high']);self.assertEqual(out[5]['pivot_ts'],cs[3]['ts'])
    def test_all_slope_formulas(self):
        cs=bars([10,11,12,13,14,15])
        atr=trendlines_series(cs,3,2,'Atr')[-1]['trend_slope']
        stdev=trendlines_series(cs,3,2,'Stdev')[-1]['trend_slope']
        linreg=trendlines_series(cs,3,2,'Linreg')[-1]['trend_slope']
        self.assertAlmostEqual(atr,4/3)
        self.assertAlmostEqual(stdev,math.sqrt(2/3)/3*2)
        self.assertAlmostEqual(linreg,1)
    def test_future_bars_do_not_change_prior_indicators(self):
        cs=bars([100+math.sin(i/7)*10+i*.02 for i in range(240)])
        short=adaptive_series(cs[:200]);long=adaptive_series(cs)
        self.assertEqual(short,long[:200])
    def test_invalid_data_and_parameters_rejected(self):
        with self.assertRaises(ValueError):adaptive_series(bars([10,math.nan]))
        with self.assertRaises(ValueError):trendlines_series(bars([10]*20),1)
        for settings in (dict(trama_length=1),dict(trend_length=0),dict(trend_slope_mult=-1),dict(trend_slope_method='bad')):
            with self.assertRaises(ValueError):replace(Config(),**settings)

class StrategyTests(unittest.TestCase):
    def evaluate(self,price,trama,up=False,down=False,ready=True):
        f=dict(price=price,atr=1,bar_move=0,ts=1)
        indicator=dict(ts=1,trama=trama,trama_ready=ready,upper_break=up,lower_break=down,upper_ready=True,lower_ready=True)
        with patch('helios.strategy.features',return_value=[f]),patch('helios.strategy.adaptive_series',return_value=[indicator]):
            return Strategy(Config(selective_entries=False)).evaluate('BTCUSDT',[{}])
    def test_long_requires_upward_break_above_trama(self):self.assertEqual(self.evaluate(110,100,up=True)['side'],'BUY')
    def test_short_requires_downward_break_below_trama(self):self.assertEqual(self.evaluate(90,100,down=True)['side'],'SELL')
    def test_wrong_direction_breakouts_are_blocked(self):
        self.assertEqual(self.evaluate(90,100,up=True)['side'],'WAIT')
        self.assertEqual(self.evaluate(110,100,down=True)['side'],'WAIT')
    def test_equality_is_neutral(self):
        self.assertEqual(self.evaluate(100,100,up=True)['side'],'WAIT')
        self.assertEqual(self.evaluate(100,100,down=True)['side'],'WAIT')
    def test_no_break_no_entry(self):self.assertEqual(self.evaluate(110,100)['side'],'WAIT')
    def test_unready_or_conflicting_no_entry(self):
        self.assertEqual(self.evaluate(110,100,up=True,ready=False)['side'],'WAIT')
        self.assertEqual(self.evaluate(110,100,up=True,down=True)['side'],'WAIT')
    def test_no_ml_probability_is_invented(self):
        s=self.evaluate(110,100,up=True);self.assertNotIn('probability',s);self.assertNotIn('metrics',s);self.assertFalse(s['backpaint'])
    def test_real_fixture_signal_and_filter(self):
        cs=bars([10,11,15,12,11,17,18])
        strategy=Strategy(replace(Config(),trama_length=3,trend_length=2,trend_slope_mult=0,selective_entries=False))
        self.assertEqual(strategy.evaluate('XUSDT',cs[:6])['side'],'BUY')
        self.assertEqual(strategy.evaluate('XUSDT',cs)['side'],'WAIT')

class LiveReadinessTests(Fixture):
    def test_live_enabled_does_not_bypass_validation(self):
        c=replace(self.c,mode='live',live_enabled=True,validation_database=self.tmp.name+'/missing.db')
        with patch.dict('os.environ',{},clear=True):r=live_status(c)
        self.assertTrue(r['enabled']);self.assertFalse(r['eligible_for_preflight'])
        self.assertFalse(r['credentials_present']);self.assertFalse(r['validation_passed'])
        self.assertTrue(any('credentials' in reason for reason in r['reasons']))

if __name__=='__main__':unittest.main()
