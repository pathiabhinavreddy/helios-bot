"""Python adaptation of user-supplied LuxAlgo TRAMA and Trendlines with Breaks.
Original indicators © LuxAlgo. Adaptations licensed CC BY-NC-SA 4.0:
https://creativecommons.org/licenses/by-nc-sa/4.0/
Changes: causal Python series, explicit None warm-up, confirmed pivots, no
backpainting, and structured outputs. Not affiliated with or endorsed by LuxAlgo.
See THIRD_PARTY_NOTICES.md. No TradingView parity claim without reference exports.
"""
import math
import statistics


def trama_series(candles,length=99):
    if length<2:raise ValueError('TRAMA length must be >=2')
    events=[];output=[];previous_high=previous_low=None;ama=None
    for i,bar in enumerate(candles):
        window=candles[max(0,i-length+1):i+1]
        highest=max(b['high'] for b in window)
        lowest=min(b['low'] for b in window)
        # Pine's initial na boolean condition selects the false branch: event=0.
        event=int(previous_high is not None and (highest>previous_high or lowest<previous_low))
        events.append(event)
        tc=(sum(events[-length:])/length)**2 if i>=length-1 else None
        source=float(bar['close'])
        # nz(ama[1] + tc * (src-ama[1]), src), including SMA warm-up.
        ama=source if ama is None or tc is None else ama+tc*(source-ama)
        output.append(dict(trama=ama,trama_tc=tc,trama_ready=tc is not None))
        previous_high,previous_low=highest,lowest
    return output


def trendlines_series(candles,length=14,mult=1.0,method='Atr'):
    if length<2 or mult<0 or not math.isfinite(mult) or method not in ('Atr','Stdev','Linreg'):
        raise ValueError('Invalid trendline parameters')
    upper=lower=slope_ph=slope_pl=0.0
    upos=dnos=0
    high_confirmed=low_confirmed=False
    tr_values=[];atr=None;output=[]
    for i,bar in enumerate(candles):
        previous=candles[i-1]['close'] if i else bar['close']
        tr=max(bar['high']-bar['low'],abs(bar['high']-previous),abs(bar['low']-previous))
        tr_values.append(tr)
        if i==length-1:atr=sum(tr_values)/length
        elif i>=length:atr=(atr*(length-1)+tr)/length
        slope=None
        if i>=length-1:
            values=[b['close'] for b in candles[i-length+1:i+1]]
            if method=='Atr':slope=atr/length*mult
            elif method=='Stdev':slope=statistics.pstdev(values)/length*mult
            else:
                n=list(range(length));mean_n=(length-1)/2
                covariance=sum(v*j for v,j in zip(values,n))/length-statistics.mean(values)*mean_n
                slope=abs(covariance)/statistics.pvariance(n)/2*mult
        ph=pl=None
        pivot_index=i-length
        if i>=2*length:
            candidate=candles[pivot_index]
            left=candles[pivot_index-length:pivot_index]
            right=candles[pivot_index+1:i+1]
            # Select the rightmost equal extreme on plateaus. Only closed bars <=i
            # participate: no pivot is known at its historical pivot timestamp.
            if candidate['high']>=max(b['high'] for b in left) and candidate['high']>max(b['high'] for b in right):
                ph=float(candidate['high'])
            if candidate['low']<=min(b['low'] for b in left) and candidate['low']<min(b['low'] for b in right):
                pl=float(candidate['low'])
        prev_upos,prev_dnos=upos,dnos
        if ph is not None:
            slope_ph=slope;upper=ph;upos=0;high_confirmed=True
        else:
            upper-=slope_ph
            if high_confirmed and bar['close']>upper-slope_ph*length:upos=1
        if pl is not None:
            slope_pl=slope;lower=pl;dnos=0;low_confirmed=True
        else:
            lower+=slope_pl
            if low_confirmed and bar['close']<lower+slope_pl*length:dnos=1
        output.append(dict(trend_upper=upper-slope_ph*length if high_confirmed else None,
                           trend_lower=lower+slope_pl*length if low_confirmed else None,
                           upper_break=upos>prev_upos,lower_break=dnos>prev_dnos,
                           pivot_high=ph,pivot_low=pl,
                           pivot_ts=candles[pivot_index]['ts'] if ph is not None or pl is not None else None,
                           slope_high=slope_ph,slope_low=slope_pl,trend_slope=slope,
                           upper_ready=high_confirmed,lower_ready=low_confirmed))
    return output


def adaptive_series(candles,trama_length=99,trend_length=14,slope_mult=1.0,slope_method='Atr'):
    for bar in candles:
        for name in ('open','high','low','close'):
            if not math.isfinite(float(bar[name])) or bar[name]<=0:raise ValueError('Invalid indicator candle')
    trama=trama_series(candles,trama_length)
    trend=trendlines_series(candles,trend_length,slope_mult,slope_method)
    return [dict(ts=bar['ts'],**a,**b) for bar,a,b in zip(candles,trama,trend)]
