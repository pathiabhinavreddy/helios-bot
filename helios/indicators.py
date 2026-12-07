"""Causal indicators. Every feature at t uses only candles <= t."""
import math
import statistics

def ema(values, period):
    out = [values[0]]
    alpha = 2 / (period + 1)
    for x in values[1:]:
        out.append(out[-1] + alpha * (x - out[-1]))
    return out

def features(candles):
    close = [c['close'] for c in candles]
    fast, slow = ema(close, 12), ema(close, 26)
    e20, e50 = ema(close, 20), ema(close, 50)
    macd = [a-b for a,b in zip(fast, slow)]
    macds = ema(macd, 9)
    gain = loss = atr = 0.0
    out = []
    day = None
    pv = vol = 0.0
    for i,c in enumerate(candles):
        prev = close[max(0, i-1)]
        d = c['close'] - prev
        gain = (gain * 13 + max(d, 0)) / 14
        loss = (loss * 13 + max(-d, 0)) / 14
        rsi = 100 - 100/(1+gain/loss) if loss else (100 if gain else 50)
        tr = max(c['high']-c['low'], abs(c['high']-prev), abs(c['low']-prev))
        atr = (atr*13+tr)/14
        candle_day = c['ts'] // 86400000
        if candle_day != day:
            pv = vol = 0.0
            day = candle_day
        pv += ((c['high']+c['low']+c['close'])/3)*c['volume']
        vol += c['volume']
        vwap = pv/vol if vol else c['close']
        win = close[max(0, i-19):i+1]
        mid = statistics.mean(win)
        sd = statistics.pstdev(win)
        p = c['close']
        hist = macd[i]-macds[i]
        # Normalized, bounded input scale without using future population statistics.
        x = [(rsi-50)/50, (e20[i]/e50[i]-1)*100,
             hist/p*1000, (p/vwap-1)*100,
             (p-mid)/(2*sd) if sd else 0,
             (p/prev-1)*100, atr/p*100]
        x = [max(-5, min(5, v)) for v in x]
        out.append(dict(x=x, price=p, rsi=rsi, ema20=e20[i], ema50=e50[i],
                        macd=macd[i], macd_hist=hist, vwap=vwap,
                        bb_upper=mid+2*sd, bb_lower=mid-2*sd, atr=atr,
                        bar_move=abs(p/prev-1), ts=c['ts']))
    return out
