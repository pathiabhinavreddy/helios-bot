"""Closed-bar TRAMA direction filter + first confirmed trendline breakout.
Indicator adaptation attribution/license: see luxalgo.py and THIRD_PARTY_NOTICES.md.
"""
from .indicators import features
from .luxalgo import adaptive_series
from .chart_context import chart_context
from .selectivity import entry_checks
from .article_strategies import evaluate as article_signal
from .timeframes import analyze, confirms

class Strategy:
    def __init__(self,config):
        self.c=config
        self.cache={}

    def evaluate(self,symbol,candles):
        if not candles:raise ValueError('No candles supplied')
        stamp=(candles[-1].get('ts'),candles[-1].get('close'))
        cached=self.cache.get(symbol)
        if cached and cached[0]==stamp:return dict(cached[1])
        metrics=features(candles)
        f=metrics[-1]
        series=adaptive_series(candles,self.c.trama_length,self.c.trend_length,
                               self.c.trend_slope_mult,self.c.trend_slope_method)
        indicator=series[-1]
        context=chart_context(candles,series)
        side='WAIT';bias='LONG' if f['price']>indicator['trama'] else 'SHORT' if f['price']<indicator['trama'] else 'NEUTRAL'
        breakout='UP' if indicator['upper_break'] else 'DOWN' if indicator['lower_break'] else 'NONE'
        if not indicator['trama_ready']:
            reason='TRAMA warm-up incomplete'
        elif indicator['upper_break'] and indicator['lower_break']:
            reason='Conflicting breakout signals'
        elif indicator['upper_break'] and bias=='LONG':
            side='BUY';reason='Confirmed upward break; close above TRAMA'
        elif indicator['lower_break'] and bias=='SHORT':
            side='SELL';reason='Confirmed downward break; close below TRAMA'
        elif breakout!='NONE':
            reason='Breakout blocked by TRAMA direction filter'
        elif not (indicator['upper_ready'] or indicator['lower_ready']):
            reason='Waiting for confirmed swing pivots'
        else:
            reason='Waiting for a new trendline break'
        if self.c.strategy_mode != 'trama':
            side,reason=article_signal(self.c.strategy_mode,candles,metrics)
        candidate_side=side;selection=None
        if side!='WAIT' and self.c.selective_entries:
            selection=entry_checks(candles,side,f,indicator,self.c)
            if not selection['passed']:
                side='WAIT';reason='Selective entry blocked: '+'; '.join(selection['reasons'])
            else:reason+='; 5m trend, volume and momentum confirmed'
        if side!='WAIT' and self.c.quality_confirmation:
            long=side=='BUY'
            aligned=(f['price']>f['vwap'] and f['macd_hist']>0) if long else (f['price']<f['vwap'] and f['macd_hist']<0)
            if not aligned:
                side='WAIT';reason='Quality entry blocked: session VWAP and MACD momentum must agree'
        timeframes=analyze(candles) if self.c.multi_timeframe else {}
        if side!='WAIT' and self.c.multi_timeframe and not confirms(timeframes,side):
            side='WAIT';reason='Timeframe confirmation blocked: '+', '.join(k+' '+v['trend'] for k,v in timeframes.items())
        result=dict(**f,**{k:v for k,v in indicator.items() if k!='ts'},
                    side=side,trend_bias=bias,breakout=breakout,reason=reason,
                    candidate_side=candidate_side,selection=selection,timeframes=timeframes,
                    strategy=('TRAMA + Trendlines with Breaks' if self.c.strategy_mode=='trama'
                              else self.c.strategy_mode),chart_context=context,
                    
                    signal_mode='closed_candle',backpaint=False)

        self.cache[symbol]=(stamp,dict(result))
        return result
