"""Causal entry filters; heuristic confirmations, not a profitability forecast."""
from .indicators import ema


def five_minute_bars(candles):
    buckets={}
    for bar in candles:
        start=bar['ts']//300000*300000
        buckets.setdefault(start,{})[bar['ts']]=bar
    result=[]
    for start,rows in sorted(buckets.items()):
        times=[start+i*60000 for i in range(5)]
        if any(t not in rows for t in times):continue
        bars=[rows[t] for t in times]
        if bars[-1]['close_ts']!=start+299999:continue
        result.append(dict(ts=start,close_ts=start+299999,open=bars[0]['open'],close=bars[-1]['close'],
            high=max(b['high'] for b in bars),low=min(b['low'] for b in bars),volume=sum(b['volume'] for b in bars)))
    return result


def entry_checks(candles,side,features,indicator,config):
    higher=five_minute_bars(candles);reasons=[];long=side=='BUY'
    trend='WARMING_UP'
    if len(higher)<60:reasons.append('Need 60 complete 5m candles for trend confirmation')
    else:
        close=[bar['close'] for bar in higher];fast=ema(close,20);slow=ema(close,50)
        up=close[-1]>fast[-1]>slow[-1] and slow[-1]>slow[-4]
        down=close[-1]<fast[-1]<slow[-1] and slow[-1]<slow[-4]
        trend='LONG' if up else 'SHORT' if down else 'MIXED'
        if not (up if long else down):reasons.append('Completed 5m EMA20/50 trend does not confirm direction')
    bar=candles[-1];average=sum(b['volume'] for b in candles[-21:-1])/max(1,len(candles[-21:-1]))
    volume=bar['volume']/average if average>0 else 0
    if volume<config.min_volume_ratio:reasons.append('Breakout volume below '+str(config.min_volume_ratio)+'x prior 20-bar average')
    atr=features['atr'];price=features['price']
    boundary=indicator.get('trend_upper' if long else 'trend_lower')
    clearance=((price-boundary) if long else (boundary-price))/atr if boundary is not None and atr>0 else 0
    if clearance<config.min_breakout_atr:reasons.append('Breakout too close to trendline')
    extension=abs(price-indicator['trama'])/atr if atr>0 else 0
    if atr<=0:reasons.append('ATR must be positive for selective entry checks')
    if extension>config.max_trama_extension_atr:reasons.append('Price overextended from TRAMA')
    rsi=features['rsi']
    if not (50<=rsi<=68 if long else 32<=rsi<=50):reasons.append('RSI does not confirm balanced momentum')
    width=bar['high']-bar['low'];body=abs(bar['close']-bar['open'])/width if width>0 else 0
    if body<.4 or not (bar['close']>bar['open'] if long else bar['close']<bar['open']):
        reasons.append('Weak or opposing breakout candle body')
    return dict(passed=not reasons,reasons=reasons,higher_timeframe='5m',higher_trend=trend,
                volume_ratio=volume,breakout_clearance_atr=clearance,trama_extension_atr=extension)
