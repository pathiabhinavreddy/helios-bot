import time
from dataclasses import replace
from helios.config import Config
from helios.engine import Engine
from helios.profiles import entry_config
from helios.risk import Risk,RiskRejected
from test_system import Fixture


class TemporaryProfileTests(Fixture):
    def base(self):
        return replace(self.c,mode='testnet',selective_entries=True,aggressive_until=1000,
            entry_cooldown_seconds=1200,symbol_cooldown_seconds=3600,loss_cooldown_seconds=1800,
            min_volume_ratio=1.2,min_breakout_atr=.2,max_trama_extension_atr=2.5,max_spread_bps=8)
    def test_profile_increases_entry_frequency(self):
        value=entry_config(self.base(),999)
        self.assertEqual(value.entry_cooldown_seconds,0)
        self.assertEqual(value.symbol_cooldown_seconds,0)
        self.assertEqual(value.loss_cooldown_seconds,0)
        self.assertFalse(value.selective_entries);self.assertFalse(value.spread_filter_enabled)
    def test_spread_entry_filter_disabled_only_in_temporary_profile(self):
        value=entry_config(replace(self.base(),exit_policy='fixed_price'),999)
        risk=Risk(value,self.db);signal=dict(side='BUY',price=100,atr=.01,bar_move=0)
        market=dict(bid=99.9,ask=100.1,mark=100,spread_bps=20,funding=0,maintenance_margin_rate=.004)
        plan=risk.plan(signal,market,dict(tick='.001',step='.001',min_qty='.001',max_qty='1000',min_notional=5),100,100)
        self.assertLessEqual(plan['planned_loss'],1)
        risk.market_check(signal,dict(market,spread_bps=21))
        self.assertTrue(entry_config(self.base(),1001).spread_filter_enabled)
    def test_relaxed_spread_does_not_bypass_fixed_trigger_check(self):
        value=entry_config(replace(self.base(),exit_policy='fixed_price'),999)
        with self.assertRaisesRegex(RiskRejected,'outside fixed protection'):
            Risk(value,self.db).plan(dict(side='BUY',price=100,atr=.01,bar_move=0),
                dict(bid=99.9,ask=100.1,mark=99.9,spread_bps=20,funding=0),
                dict(tick='.001',step='.001',min_qty='.001',max_qty='1000',min_notional=5),100,100)
    def test_disabled_spread_filter_still_rejects_invalid_quotes(self):
        active=entry_config(self.base(),999)
        with self.assertRaisesRegex(RiskRejected,'Invalid market data'):
            Risk(active,self.db).market_check(dict(price=100,atr=.1,bar_move=0),dict(mark=100,spread_bps=float('nan'),funding=0))
    def test_today_profile_bypasses_added_signal_filters(self):
        from unittest.mock import patch
        from helios.strategy import Strategy
        import test_selectivity
        bars=test_selectivity.candles();bars[-1]['volume']=0;p=bars[-1]['close']
        f=dict(price=p,atr=.1,rsi=99,bar_move=0,ts=bars[-1]['ts'])
        indicator=dict(ts=bars[-1]['ts'],trama=p-.1,trama_ready=True,upper_break=True,lower_break=False,upper_ready=True,lower_ready=True)
        with patch('helios.strategy.features',return_value=[f]),patch('helios.strategy.adaptive_series',return_value=[indicator]):
            result=Strategy(entry_config(self.base(),999)).evaluate('BTCUSDT',bars)
        self.assertEqual(result['side'],'BUY');self.assertIsNone(result['selection'])
    def test_today_profile_has_no_entry_or_loss_cooldown(self):
        base=replace(self.base(),aggressive_until=time.time()+60)
        engine=Engine(base)
        self.db.trade(dict(id='recent',mode='testnet',symbol='AAAUSDT',status='CLOSED',opened=time.time(),closed=time.time(),pnl=-1,entry_filled=True))
        self.assertEqual(engine.entry_cooldown('AAAUSDT'),(None,None))
    def test_exact_expiry_restores_original_settings(self):
        base=self.base();self.assertEqual(entry_config(base,1000),base)
        self.assertEqual(entry_config(base,1001),base)
    def test_capital_risk_and_exit_settings_are_unchanged(self):
        base=self.base();value=entry_config(base,999)
        for key in ('risk_fraction','leverage','max_notional_fraction','max_portfolio_risk_fraction',
            'max_drawdown_fraction','reward_ratio','max_reward_ratio','max_target_atr','poll_seconds'):
            self.assertEqual(getattr(value,key),getattr(base,key))
    def test_live_profile_is_rejected(self):
        with self.assertRaises(ValueError):replace(self.base(),mode='live')
        with self.assertRaises(ValueError):Config(mode='live',spread_filter_enabled=False)
    def test_restart_after_expiry_does_not_reactivate(self):
        engine=Engine(self.base())
        self.assertEqual(engine.c.entry_cooldown_seconds,1200)
    def test_expiry_rebinds_all_entry_components_without_touching_positions(self):
        base=replace(self.base(),aggressive_until=time.time()+60)
        engine=Engine(base);engine.strategy.cache['sentinel']=1
        trade=dict(id='preserve',symbol='AAAUSDT',mode='testnet',status='OPEN',opened=1,leverage=7,stop=9,target=12)
        self.db.trade(trade);self.db.set('risk',dict(peak=100,equity=99))
        engine.sync_entry_profile(base.aggressive_until)
        for component in (engine.data,engine.risk,engine.strategy,engine.executor):self.assertEqual(component.c,base)
        self.assertEqual(engine.strategy.cache,{})
        self.assertEqual(self.db.trades(),[trade]);self.assertEqual(self.db.get('risk'),dict(peak=100,equity=99))
