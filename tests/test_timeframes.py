import unittest
from helios.timeframes import aggregate,analyze,confirms
class TimeframeTests(unittest.TestCase):
    def bars(self,n=1500):
        return [dict(ts=i*60000,close_ts=i*60000+59999,open=100+i*.1,close=100+(i+1)*.1,high=101+i*.1,low=99+i*.1,volume=1) for i in range(n)]
    def test_closed_aggregation_ignores_partial_bucket(self):
        b=self.bars(17);a=aggregate(b,15)
        self.assertEqual(len(a),1);self.assertEqual(a[0]['volume'],15)
        self.assertEqual(a[0]['close'],b[14]['close'])
    def test_both_frames_confirm_long_not_short(self):
        a=analyze(self.bars())
        self.assertTrue(confirms(a,'BUY'));self.assertFalse(confirms(a,'SELL'))
        self.assertEqual(set(a),{'5m','15m'})
    def test_gap_and_short_history_cannot_confirm(self):
        b=self.bars();del b[-20]
        self.assertFalse(confirms(analyze(b),'BUY'))
        self.assertFalse(confirms(analyze(self.bars(500)),'BUY'))
    def test_partial_bar_changes_do_not_change_higher_analysis(self):
        b=self.bars(1501);a=analyze(b);b[-1]['close']=100000
        self.assertEqual(a,analyze(b))
    def test_strategy_blocks_opposing_higher_trends(self):
        from unittest.mock import patch
        from dataclasses import replace
        from helios.config import Config
        from helios.strategy import Strategy
        config=replace(Config(),strategy_mode='ma_cross',multi_timeframe=True,selective_entries=False)
        with patch('helios.strategy.article_signal',return_value=('SELL','test short')):
            result=Strategy(config).evaluate('TESTUSDT',self.bars())
        self.assertEqual(result['side'],'WAIT')
        self.assertIn('Timeframe confirmation blocked',result['reason'])
        self.assertEqual(result['timeframes']['15m']['trend'],'LONG')
