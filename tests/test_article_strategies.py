from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch
from helios.config import Config
from helios.strategy import Strategy
from helios.article_strategies import evaluate


class ArticleStrategiesTests(TestCase):
    def candles(self):
        return [dict(ts=i*60000,close_ts=i*60000+59999,open=100,high=101,
                     low=99,close=100,volume=10) for i in range(100)]

    def test_volume_uses_prior_window_and_reverses_low_volume(self):
        bars=self.candles()
        bars[-2]['close']=100.1
        bars[-1].update(close=102,volume=20)
        self.assertEqual(evaluate('volume_breakout',bars,[{},{}])[0],'BUY')
        bars[-1]['volume']=1
        self.assertEqual(evaluate('volume_breakout',bars,[{},{}])[0],'SELL')

    def test_flat_history_and_warmup_wait(self):
        self.assertEqual(evaluate('volume_breakout',self.candles(),[{},{}])[0],'WAIT')
        self.assertEqual(evaluate('ma_cross',[],[])[0],'WAIT')

    def test_rsi_crossing_not_persistent_extreme(self):
        bars=self.candles()
        self.assertEqual(evaluate('rsi_reentry',bars,[{'rsi':29},{'rsi':31}])[0],'BUY')
        self.assertEqual(evaluate('rsi_reentry',bars,[{'rsi':20},{'rsi':21}])[0],'WAIT')
        self.assertEqual(evaluate('rsi_reentry',bars,[{'rsi':71},{'rsi':69}])[0],'SELL')

    def test_config_routes_strategy_through_normal_entry_point(self):
        config=replace(Config(),strategy_mode='ma_cross',selective_entries=False)
        first=dict(price=100,ema20=99,ema50=100,atr=1,bar_move=0,ts=0)
        last=dict(first,ema20=101,ts=1)
        with patch('helios.strategy.features',return_value=[first,last]):
            result=Strategy(config).evaluate('BTCUSDT',self.candles())
        self.assertEqual(result['side'],'BUY')
        self.assertEqual(result['strategy'],'ma_cross')

    def test_bad_mode_rejected(self):
        with self.assertRaises(ValueError):
            replace(Config(),strategy_mode='unknown')
