"""Higher-timeframe analysis built only from complete, contiguous closed 1m bars."""
from .indicators import features


def aggregate(candles, minutes):
    width=minutes*60000
    buckets={}
    for bar in candles:
        buckets.setdefault(bar['ts']//width*width,{})[bar['ts']]=bar
    output=[]
    for start,rows in sorted(buckets.items()):
        timestamps=range(start,start+width,60000)
        if any(t not in rows or rows[t]['close_ts']!=t+59999 for t in timestamps):continue
        bars=[rows[t] for t in timestamps]
        output.append(dict(ts=start,close_ts=start+width-1,open=bars[0]['open'],
            close=bars[-1]['close'],high=max(b['high'] for b in bars),
            low=min(b['low'] for b in bars),volume=sum(b['volume'] for b in bars)))
    return output


def analyze(candles):
    result={}
    for minutes in (5,15):
        width=minutes*60000;bars=aggregate(candles,minutes)
        latest_expected=(candles[-1]['close_ts']+1)//width*width-width
        recent=bars[-60:]
        ready=(len(recent)==60 and recent[-1]['ts']==latest_expected and
               all(b['ts']-a['ts']==width for a,b in zip(recent,recent[1:])))
        if not ready:
            result[str(minutes)+'m']=dict(trend='WARMING_UP',ready=False,bars=len(bars))
            continue
        # Use the latest contiguous run only; do not bridge a historical data gap.
        start=len(bars)-60
        while start>0 and bars[start]['ts']-bars[start-1]['ts']==width:start-=1
        metrics=features(bars[start:]);last=metrics[-1]
        up=last['price']>last['ema20']>last['ema50'] and last['ema50']>metrics[-4]['ema50']
        down=last['price']<last['ema20']<last['ema50'] and last['ema50']<metrics[-4]['ema50']
        result[str(minutes)+'m']=dict(ready=True,trend='LONG' if up else 'SHORT' if down else 'MIXED',
            bars=len(bars)-start,close_ts=bars[-1]['close_ts'],price=last['price'],
            ema20=last['ema20'],ema50=last['ema50'],rsi=last['rsi'],macd_hist=last['macd_hist'],atr=last['atr'])
    return result


def confirms(analysis,side):
    expected='LONG' if side=='BUY' else 'SHORT'
    return all(frame['ready'] and frame['trend']==expected for frame in analysis.values())
