"""Archived predictor for historical regression tests only; never imported by the bot."""
"""Experimental chart-analogue first-barrier-hit model.
Probabilities describe TP-before-SL *within a fixed horizon*, not guaranteed
trade success. Timeout and stop outcomes remain separate. Purged temporal
holdout scores and overlap-adjusted sample counts expose weak evidence.
"""
import math
from helios.indicators import features


from dataclasses import dataclass
from helios.config import Config as BaseConfig

@dataclass(frozen=True)
class LegacyOddsConfig(BaseConfig):
    odds_horizon_bars: int = 60
    odds_min_samples: int = 30
    odds_neighbors: int = 180


def chart_context(candles,indicator_series):
    if not candles or any('high' not in b or 'low' not in b for b in candles):
        return dict(supports=[],resistances=[])
    latest=indicator_series[-1]
    highs=[v['pivot_high'] for v in indicator_series if v.get('pivot_high') is not None]
    lows=[v['pivot_low'] for v in indicator_series if v.get('pivot_low') is not None]
    recent=candles[-20:]
    return dict(supports=[v for v in (lows[-1] if lows else None,min(b['low'] for b in recent),latest.get('trama'),latest.get('trend_lower')) if v is not None],
                resistances=[v for v in (highs[-1] if highs else None,max(b['high'] for b in recent),latest.get('trama'),latest.get('trend_upper')) if v is not None])


def barrier_outcome(bars,start,horizon,side,stop_fraction,target_fraction):
    """Use next-bar open as entry; both barriers in one OHLC bar => adverse first."""
    entry=bars[start+1]['open'];long=side=='BUY'
    stop=entry*(1-stop_fraction if long else 1+stop_fraction)
    target=entry*(1+target_fraction if long else 1-target_fraction)
    distance=entry*stop_fraction
    for bar in bars[start+1:start+horizon+1]:
        sl=bar['low']<=stop if long else bar['high']>=stop
        tp=bar['high']>=target if long else bar['low']<=target
        if sl:
            exit_price=min(stop,bar['open']) if long else max(stop,bar['open'])
            return 'stop',(exit_price-entry)*(1 if long else -1)/distance
        if tp:return 'target',target_fraction/stop_fraction
    final=bars[start+horizon]['close']
    return 'timeout',(final-entry)*(1 if long else -1)/distance


def neighbors(rows,vector,count):
    ranked=sorted(rows,key=lambda r:sum((a-b)**2 for a,b in zip(r['x'],vector))/len(vector))[:count]
    if not ranked:return []
    distances=[sum((a-b)**2 for a,b in zip(r['x'],vector))/len(vector) for r in ranked]
    scale=max(.1,sum(distances)/len(distances))
    return [(row,math.exp(-distance/(2*scale))) for row,distance in zip(ranked,distances)]


class OddsPredictor:
    def __init__(self,config):
        self.c=config;self.histories={};self.cache={};self.feature_cache={}

    def update(self,histories):
        self.histories=histories

    def estimate(self,symbol,side,entry,stop,target):
        bars=self.histories.get(symbol,[]);h=self.c.odds_horizon_bars
        stop_fraction=abs(entry-stop)/entry;target_fraction=abs(target-entry)/entry
        if stop_fraction<=0:return dict(status='unavailable',probability=None,reason='Invalid bracket')
        key=(symbol,bars[-1]['ts'] if bars else 0,side,round(stop_fraction,6),round(target_fraction,6))
        if key in self.cache:return dict(self.cache[key])
        if len(bars)<150+h:return dict(status='insufficient_data',probability=None,samples=0,horizon_bars=h)
        feature_key=(symbol,bars[-1]['ts'],bars[-1]['close'])
        if feature_key not in self.feature_cache:
            self.feature_cache={k:v for k,v in self.feature_cache.items() if k[0]!=symbol}
            self.feature_cache[feature_key]=features(bars)
        fs=self.feature_cache[feature_key];stride=5
        rows=[]
        for index in range(100,len(bars)-h,stride):
            outcome,return_r=barrier_outcome(bars,index,h,side,stop_fraction,target_fraction)
            rows.append(dict(index=index,end=index+h,x=fs[index]['x'],outcome=outcome,return_r=return_r))
        if len(rows)<self.c.odds_min_samples:
            return dict(status='insufficient_data',probability=None,samples=len(rows),horizon_bars=h)
        weighted=neighbors(rows,fs[-1]['x'],self.c.odds_neighbors)
        total=sum(w for _,w in weighted)
        probabilities={kind:sum(w for row,w in weighted if row['outcome']==kind)/total for kind in ('target','stop','timeout')}
        effective=(total**2/sum(w*w for _,w in weighted))/max(1,h/stride)
        raw_probabilities=dict(probabilities)
        # Weak Jeffreys/Dirichlet smoothing avoids treating no observed hits as
        # certainty of impossibility. Raw frequencies and the prior are exposed.
        probabilities={kind:(raw_probabilities[kind]*effective+.5)/(effective+1.5) for kind in raw_probabilities}
        cost_r=(2*self.c.fee_rate+2*self.c.slippage_bps/10000)/stop_fraction
        expected=sum(w*(row['return_r']-cost_r) for row,w in weighted)/total
        # Train labels must have matured before the first holdout origin.
        cut=int(len(rows)*.65);split=rows[cut]['index']
        train=[row for row in rows[:cut] if row['end']<split]
        test=rows[cut:];brier=baseline=None
        if len(train)>=20 and test:
            prior=sum(row['outcome']=='target' for row in train)/len(train)
            errors=[];base_errors=[]
            for row in test:
                nn=neighbors(train,row['x'],self.c.odds_neighbors)
                p=sum(w*(v['outcome']=='target') for v,w in nn)/sum(w for _,w in nn)
                y=int(row['outcome']=='target');errors.append((p-y)**2);base_errors.append((prior-y)**2)
            brier=sum(errors)/len(errors);baseline=sum(base_errors)/len(base_errors)
        validated=bool(len(test)>=30 and effective>=10 and brier is not None and brier<baseline)
        p=probabilities['target'];n=max(1,effective);z=1.96
        center=(p+z*z/(2*n))/(1+z*z/n)
        half=z*math.sqrt((p*(1-p)+z*z/(4*n))/n)/(1+z*z/n)
        result=dict(status='historical_holdout_passed' if validated else 'experimental',probability=p,
                    stop_probability=probabilities['stop'],timeout_probability=probabilities['timeout'],
                    probability_low=max(0,center-half),probability_high=min(1,center+half),
                    samples=len(rows),neighbors=len(weighted),effective_samples=effective,
                    raw_target_frequency=raw_probabilities['target'],prior_per_outcome=.5,
                    horizon_bars=h,expected_horizon_net_r=expected,validated=validated,
                    holdout_samples=len(test),brier=brier,baseline_brier=baseline,
                    train_last_label_bar=max((row['end'] for row in train),default=None),
                    holdout_first_origin_bar=split,
                    definition='TP before SL within horizon; timeout is a separate outcome',
                    horizon_policy='Unresolved samples marked to market for scoring; no automatic horizon exit',
                    warning='Overlapping historical analogues; not a calibrated or guaranteed future win rate')
        # Bound cache growth to the latest bar per symbol.
        self.cache={k:v for k,v in self.cache.items() if k[0]!=symbol or k[1]==key[1]}
        self.cache[key]=dict(result)
        return result

    def choose(self,symbol,side,entry,stop,candidates):
        # Forecast the nearest qualifying target; a model score cannot stretch it.
        target,origin=min(candidates,key=lambda v:(abs(v[0]-entry),v[1]!='chart_structure'))
        return dict(target=target,origin=origin,forecast=self.estimate(symbol,side,entry,stop,target))


    def preview(self,key,candles):
        """Read-only closed-chart preview, not an executable trade recommendation."""
        if len(candles)<150+self.c.odds_horizon_bars:return dict(status='insufficient_data',probability=None)
        from helios.luxalgo import adaptive_series
        fs=features(candles);f=fs[-1]
        series=adaptive_series(candles,self.c.trama_length,self.c.trend_length,self.c.trend_slope_mult,self.c.trend_slope_method)
        context=chart_context(candles,series);entry=f['price']
        if entry==series[-1]['trama']:return dict(status='neutral',probability=None)
        side='BUY' if entry>series[-1]['trama'] else 'SELL';long=side=='BUY'
        costs=entry*(2*self.c.fee_rate+2*self.c.slippage_bps/10000)
        distance=max(1.5*f['atr'],entry*.004,entry*self.c.risk_fraction/self.c.max_notional_fraction-costs)
        supports=[v for v in context['supports'] if v<entry]
        resistances=[v for v in context['resistances'] if v>entry]
        if long and supports:distance=max(distance,entry-max(supports)+.25*f['atr'])
        if not long and resistances:distance=max(distance,min(resistances)-entry+.25*f['atr'])
        stop=entry-distance if long else entry+distance
        if stop<=0:return dict(status='unavailable',probability=None)
        minimum=self.c.reward_ratio*(distance+costs)+costs
        maximum=self.c.max_reward_ratio*(distance+costs)+costs
        candidates=[(v,'chart_structure') for v in (resistances if long else supports) if minimum<=abs(v-entry)<=maximum]
        for ratio in sorted({self.c.reward_ratio,self.c.max_reward_ratio,(self.c.reward_ratio+self.c.max_reward_ratio)/2}):
            delta=ratio*(distance+costs)+costs;target=entry+delta if long else entry-delta
            if target>0:candidates.append((target,'cost_adjusted_projection'))
        if self.c.max_target_atr:candidates=[v for v in candidates if abs(v[0]-entry)<=self.c.max_target_atr*f['atr']]
        if not candidates:return dict(status='no_realistic_target',probability=None,reason='Minimum 2:1 target exceeds volatility cap',preview_only=True)
        self.histories[key]=candles
        chosen=self.choose(key,side,entry,stop,candidates);target=chosen['target']
        return dict(**chosen['forecast'],side=side,entry=entry,stop=stop,target=target,
                    reward_ratio=(abs(target-entry)-costs)/(distance+costs),
                    gross_reward_ratio=abs(target-entry)/distance,target_origin=chosen['origin'],
                    basis_ts=candles[-1]['ts'],preview_only=True,
                    note='Closed-chart preview; breakout, exchange price, margin and risk checks still required')
