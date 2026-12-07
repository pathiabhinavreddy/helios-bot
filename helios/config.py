from dataclasses import dataclass, asdict
import json
import math

@dataclass(frozen=True)
class Config:
    adaptive_calculator: bool = False
    quality_confirmation: bool = False
    multi_timeframe: bool = False
    strategy_mode: str = 'trama'
    mode: str = 'demo'
    database: str = 'state/demo.sqlite3'
    starting_capital: float = 100.0
    risk_fraction: float = 0.01
    risk_usdt: float = 0.0
    exit_policy: str = 'fixed_price'
    take_profit_fraction: float = 0.0035
    stop_loss_fraction: float = 0.00125
    reward_ratio: float = 2.0
    max_reward_ratio: float = 5.0
    max_target_atr: float = 12.0
    daily_loss_fraction: float = 0.03
    max_drawdown_fraction: float = 0.10
    max_notional_fraction: float = 1.0
    leverage: int = 15
    leverage_margin_risk_fraction: float = 0.10
    liquidation_buffer_fraction: float = 0.01
    max_portfolio_risk_fraction: float = 0.03
    history_bars: int = 1500
    pair_count: int = 30
    interval: str = '1m'
    poll_seconds: int = 5
    selective_entries: bool = True
    aggressive_until: float = 0.0
    entry_cooldown_seconds: int = 1200
    symbol_cooldown_seconds: int = 3600
    loss_cooldown_seconds: int = 1800
    min_volume_ratio: float = 1.2
    min_breakout_atr: float = 0.2
    max_trama_extension_atr: float = 2.5
    max_spread_bps: float = 12.0
    spread_filter_enabled: bool = True
    max_atr_fraction: float = 0.025
    max_bar_move: float = 0.04
    max_funding_fraction: float = 0.001
    fee_rate: float = 0.0005
    slippage_bps: float = 10.0
    trama_length: int = 99
    trend_length: int = 14
    trend_slope_mult: float = 1.0
    trend_slope_method: str = 'Atr'
    ml_threshold: float = 0.58
    ml_min_accuracy: float = 0.52
    live_enabled: bool = False
    validation_database: str = 'state/testnet.sqlite3'

    def __post_init__(self):
        from .article_strategies import MODES
        if not isinstance(self.adaptive_calculator,bool) or not isinstance(self.quality_confirmation,bool):
            raise ValueError('Calculator and quality switches must be boolean')
        if not self.adaptive_calculator and (self.leverage>20 or self.max_notional_fraction>1):
            raise ValueError('Expanded leverage/exposure requires the adaptive calculator')
        if self.mode=='live' and (self.adaptive_calculator or self.leverage>20 or self.max_notional_fraction>1):
            raise ValueError('Expanded calculator profile is restricted to simulation/testnet')
        if not isinstance(self.multi_timeframe,bool):raise ValueError('multi_timeframe must be boolean')
        if self.multi_timeframe and (self.interval!='1m' or self.history_bars<915):
            raise ValueError('Multi-timeframe analysis requires 1m data and at least 915 history bars')
        if self.strategy_mode not in MODES:
            raise ValueError('Unknown strategy_mode')
        for key,value in asdict(self).items():
            if isinstance(value,(int,float)) and not math.isfinite(value):
                raise ValueError('Nonfinite numeric config: '+key)
        if not isinstance(self.history_bars,int) or not 500<=self.history_bars<=1500:
            raise ValueError('History must contain 500–1500 bars')
        if not isinstance(self.trama_length,int) or not 2<=self.trama_length<=500:
            raise ValueError('TRAMA length must be an integer from 2 to 500')
        if not isinstance(self.trend_length,int) or not 2<=self.trend_length<=200:
            raise ValueError('Trend lookback must be an integer from 2 to 200')
        if self.trend_slope_mult<0 or self.trend_slope_method not in ('Atr','Stdev','Linreg'):
            raise ValueError('Invalid trendline slope settings')
        if self.mode not in ('demo', 'paper', 'testnet', 'live'):
            raise ValueError('Unknown mode')
        if not 20 <= self.pair_count <= 50:
            raise ValueError('pair_count must be 20–50')
        if self.risk_usdt < 0:
            raise ValueError('Fixed risk in USDT cannot be negative')
        if self.risk_usdt == 0 and self.risk_fraction != 0.01:
            raise ValueError('Percentage risk must remain 1% unless a fixed USDT risk is configured')
        if not 2<=self.reward_ratio<=self.max_reward_ratio<=10:
            raise ValueError('A minimum reward/risk ratio of at least 2 is required')
        if not .005<=self.liquidation_buffer_fraction<=.05 or not 0<self.max_portfolio_risk_fraction<=.03:
            raise ValueError('Invalid liquidation buffer or portfolio risk ceiling')
        if not .01<=self.leverage_margin_risk_fraction<=.25:
            raise ValueError('Leverage margin-risk fraction must be 1%–25%')
        if not 0<=self.max_target_atr<=50:raise ValueError('Target ATR cap must be 0 (disabled) to 50')
        if self.exit_policy not in ('fixed_price','legacy_chart'):raise ValueError('Unknown exit policy')
        if not 0<self.stop_loss_fraction<self.take_profit_fraction<.1:raise ValueError('Invalid fixed price-movement exits')
        if not isinstance(self.selective_entries,bool):raise ValueError('Selective entries must be boolean')
        if not isinstance(self.spread_filter_enabled,bool) or (self.mode=='live' and not self.spread_filter_enabled):
            raise ValueError('Live trading requires the spread entry filter')
        if self.aggressive_until<0 or (self.aggressive_until and self.mode!='testnet'):
            raise ValueError('Temporary aggressive profile is supported only on testnet')
        if self.selective_entries and self.interval!='1m':raise ValueError('Selective entry policy requires 1m candles for completed 5m confirmation')
        if any(not isinstance(v,int) or not 0<=v<=86400 for v in (self.entry_cooldown_seconds,self.symbol_cooldown_seconds,self.loss_cooldown_seconds)):
            raise ValueError('Entry cooldowns must be integer seconds from 0 to 86400')
        if not .5<=self.min_volume_ratio<=5 or not 0<=self.min_breakout_atr<=2 or not 1<=self.max_trama_extension_atr<=10:
            raise ValueError('Invalid selective-entry thresholds')
        if not 0 <= self.daily_loss_fraction <= .03 or not 0 < self.max_drawdown_fraction <= .10:
            raise ValueError('Daily loss limit must be 0 (disabled) to 3%; peak drawdown must be greater than 0 and at most 10%')
        if not 0 < self.max_notional_fraction <= 2 or not isinstance(self.leverage,int) or not 1<=self.leverage<=30:
            raise ValueError('Per-trade exposure limited to 2x equity; isolated leverage must be 1–30x')
        if self.starting_capital <= 0 or self.poll_seconds < 2 or self.interval not in ('1m','5m'):
            raise ValueError('Positive capital, >=2s polling, and 1m or 5m candles required')
        if not 0 <= self.fee_rate < .01 or not 0 <= self.slippage_bps <= 100:
            raise ValueError('Invalid cost assumptions')
        if not .5 < self.ml_threshold < 1 or not .5 <= self.ml_min_accuracy < 1:
            raise ValueError('Invalid model thresholds')
        if any(v <= 0 for v in (self.max_spread_bps, self.max_atr_fraction,
                                self.max_bar_move, self.max_funding_fraction)):
            raise ValueError('Market limits must be positive')

    @classmethod
    def load(cls, path=None):
        if not path:return cls()
        with open(path,encoding='utf-8') as source:
            settings=json.load(source)
        for obsolete in ('odds_horizon_bars','odds_min_samples','odds_neighbors'):settings.pop(obsolete,None)
        return cls(**settings)

    @property
    def interval_ms(self):
        return {'1m':60000,'5m':300000}[self.interval]

    def public(self):
        return asdict(self)
