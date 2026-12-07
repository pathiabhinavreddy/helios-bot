import json
from dataclasses import replace
from unittest.mock import patch
from helios.config import Config
from helios.selectivity import five_minute_bars,entry_checks
from helios.strategy import Strategy
from helios.engine import Engine
from test_system import Fixture


def candles(down=False):
    result=[]
    for i in range(600):
        p=100+(-1 if down else 1)*i*.01
        result.append(dict(ts=i*60000,close_ts=i*60000+59999,open=p+(.06 if down else -.06),
            high=p+.1 if down else p+.02,low=p-.02 if down else p-.1,close=p,volume=100))
    result[-1]['volume']=150
    return result


class SelectionTests(Fixture):
    def values(self,down=False):
        bars=candles(down);p=bars[-1]['close']
        return bars,dict(price=p,atr=.1,rsi=42 if down else 58,bar_move=0,ts=bars[-1]['ts']),dict(
            trama=p+(.1 if down else -.1),trend_upper=p-.05,trend_lower=p+.05)
    def checks(self,bars,f,indicator,side='BUY'):
        return entry_checks(bars,side,f,indicator,replace(self.c,selective_entries=True))
    def test_incomplete_higher_candle_is_ignored(self):
        bars=candles();self.assertEqual(len(five_minute_bars(bars[:-1])),119)
        self.assertEqual(len(five_minute_bars(bars)),120)
    def test_missing_minute_cannot_form_higher_candle(self):
        bars=candles();del bars[2]
        self.assertEqual(len(five_minute_bars(bars)),119)
    def test_future_buckets_do_not_change_completed_higher_bars(self):
        bars=candles();short=five_minute_bars(bars[:500]);long=five_minute_bars(bars)
        self.assertEqual(short,long[:len(short)])
    def test_confirmed_long_and_short_pass(self):
        for down in (False,True):
            bars,f,indicator=self.values(down)
            self.assertTrue(self.checks(bars,f,indicator,'SELL' if down else 'BUY')['passed'])
    def test_opposing_higher_trend_rejected(self):
        bars,f,indicator=self.values(True);f['rsi']=58
        self.assertIn('5m EMA20/50',';'.join(self.checks(bars,f,indicator)['reasons']))
    def test_low_breakout_volume_rejected(self):
        bars,f,indicator=self.values();bars[-1]['volume']=50
        self.assertIn('volume',';'.join(self.checks(bars,f,indicator)['reasons']))
    def test_volume_helper_accepts_lower_threshold_but_not_zero_volume(self):
        from helios.profiles import entry_config
        bars,f,indicator=self.values();bars[-1]['volume']=90
        active=entry_config(replace(self.c,mode='testnet',selective_entries=True,aggressive_until=1000),999)
        self.assertTrue(entry_checks(bars,'BUY',f,indicator,active)['passed'])
        bars[-1]['volume']=0
        self.assertFalse(entry_checks(bars,'BUY',f,indicator,active)['passed'])
    def test_overbought_or_oversold_chase_rejected(self):
        for down in (False,True):
            bars,f,indicator=self.values(down);f['rsi']=10 if down else 90
            self.assertIn('RSI',';'.join(self.checks(bars,f,indicator,'SELL' if down else 'BUY')['reasons']))
    def test_marginal_break_rejected(self):
        bars,f,indicator=self.values();indicator['trend_upper']=f['price']-.001
        self.assertIn('too close',';'.join(self.checks(bars,f,indicator)['reasons']))
    def test_zero_atr_diagnostics_remain_json_serializable(self):
        bars,f,indicator=self.values();f['atr']=0
        result=self.checks(bars,f,indicator);self.assertFalse(result['passed']);json.dumps(result,allow_nan=False)
    def test_strategy_preserves_filtered_candidate_and_reason(self):
        bars,f,indicator=self.values();bars[-1]['volume']=50
        indicator.update(ts=bars[-1]['ts'],trama_ready=True,upper_break=True,lower_break=False,upper_ready=True,lower_ready=True)
        with patch('helios.strategy.features',return_value=[f]),patch('helios.strategy.adaptive_series',return_value=[indicator]):
            result=Strategy(replace(self.c,selective_entries=True)).evaluate('BTCUSDT',bars)
        self.assertEqual(result['candidate_side'],'BUY');self.assertEqual(result['side'],'WAIT')
        self.assertIn('volume',result['reason'])


class CooldownTests(Fixture):
    def test_engine_blocks_second_pair_but_keeps_monitoring_and_scanning(self):
        engine=Engine(replace(self.c,selective_entries=True));engine.initialize()
        def signal(symbol,bars):
            return dict(side='BUY' if symbol in ('ETHUSDT','SOLUSDT') else 'WAIT',reason='Fixture breakout',
                price=bars[-1]['close'],atr=bars[-1]['close']*.01,bar_move=0,ts=bars[-1]['ts'])
        engine.strategy.evaluate=signal
        engine.step()
        self.assertEqual(len(self.db.trades(active=True)),1)
        sol=next(s for s in self.db.snapshot()['signals'] if s['symbol']=='SOLUSDT')
        self.assertEqual(sol['entry_state'],'COOLDOWN')
        self.assertEqual(self.db.get('status')['state'],'RUNNING')
        self.assertEqual(len(self.db.snapshot()['signals']),30)
    def engine(self):return Engine(replace(self.c,selective_entries=True))
    def trade(self,**changes):
        value=dict(id='history',mode='demo',symbol='AAAUSDT',status='CLOSED',opened=100000,closed=100100,pnl=1,entry_filled=True)
        value.update(changes);self.db.trade(value)
    def test_global_spacing_applies_across_pairs(self):
        self.trade();reason,until=self.engine().entry_cooldown('BBBUSDT',100500)
        self.assertIn('Portfolio',reason);self.assertEqual(until,101200)
    def test_same_pair_has_longer_cooldown(self):
        self.trade();reason,until=self.engine().entry_cooldown('AAAUSDT',101500)
        self.assertIn('Pair',reason);self.assertEqual(until,103600)
    def test_loss_causes_portfolio_pause(self):
        self.trade(pnl=-1);reason,until=self.engine().entry_cooldown('BBBUSDT',101500)
        self.assertIn('Post-loss',reason);self.assertEqual(until,101900)
    def test_failed_unfilled_entry_does_not_start_cooldown(self):
        self.trade(entry_filled=False);self.assertEqual(self.engine().entry_cooldown('AAAUSDT',101500),(None,None))
    def test_cooldown_expires_without_state_reset(self):
        self.trade();self.assertEqual(self.engine().entry_cooldown('AAAUSDT',104000),(None,None))
