"""Read-only recent-candle replay. Diagnostics, not a portfolio backtest."""
import json,sqlite3
from collections import defaultdict,Counter
from dataclasses import replace
from helios.config import Config
from helios.risk import Risk,RiskRejected
from helios.indicators import features
from helios.luxalgo import adaptive_series
from helios.chart_context import chart_context
from helios.selectivity import entry_checks
from research.compare_entries import contiguous_runs,trade_outcome

class EmptyLedger:
    def get(self,key,default=None):return default
    def trades(self,active=False):return []


def run():
    base=Config.load('config.testnet.json')
    candidate=replace(base,adaptive_calculator=True,quality_confirmation=True,leverage=30,
                      max_notional_fraction=2,leverage_margin_risk_fraction=.2)
    db=sqlite3.connect('file:'+base.database+'?mode=ro',uri=True)
    bars=defaultdict(list)
    for symbol,raw in db.execute('SELECT symbol,data FROM candles ORDER BY symbol,ts'):
        bars[symbol].append(json.loads(raw))
    ticks={t['symbol']:t['tick'] for (raw,) in db.execute('SELECT data FROM trades') if (t:=json.loads(raw)).get('tick')}
    results={'current':[],'candidate':[]};rejections=Counter()
    for symbol,rows in bars.items():
        if symbol not in ticks:continue
        for segment in contiguous_runs(rows[-5000:]):
            if len(segment)<1560:continue
            metrics=features(segment);indicators=adaptive_series(segment,base.trama_length,base.trend_length,base.trend_slope_mult,base.trend_slope_method)
            for i in range(1499,len(segment)-60):
                m=metrics[i];a=indicators[i];up=a['upper_break'];down=a['lower_break']
                if up==down:continue
                direction=1 if up else -1;side='BUY' if up else 'SELL'
                if direction*(m['price']-a['trama'])<=0:continue
                history=segment[i-1499:i+1]
                if not entry_checks(history,side,m,a,base)['passed']:continue
                outcome=trade_outcome(segment,i,side,base,ticks[symbol])
                if outcome:results['current'].append(outcome[0])
                if direction*m['macd_hist']<=0 or direction*(m['price']-m['vwap'])<=0:
                    rejections['VWAP/MACD']+=1;continue
                signal=dict(m,side=side,chart_context=chart_context(history,indicators[i-1499:i+1]))
                price=m['price']
                try:
                    p=Risk(candidate,EmptyLedger()).plan(signal,dict(ask=price,bid=price,mark=price,spread_bps=0,funding=0,maintenance_margin_rate=.005,leverage=30),dict(tick=ticks[symbol],step='.000001',min_qty='.000001',max_qty='100000000',min_notional=5),500,500)
                except RiskRejected as e:rejections[str(e)]+=1;continue
                settings=replace(base,stop_loss_fraction=p['stop_loss_fraction'],take_profit_fraction=p['take_profit_fraction'])
                outcome=trade_outcome(segment,i,side,settings,ticks[symbol])
                if outcome:results['candidate'].append(outcome[0])
    return dict(results={k:dict(trades=len(v),win_rate=sum(x>0 for x in v)/len(v) if v else None,mean_net_return=sum(v)/len(v) if v else None) for k,v in results.items()},rejections=dict(rejections),limitations='Recent last 5000 bars per symbol with recorded ticks only; 60-minute forced research exit, overlapping trades, no portfolio/cooldown/spread/funding/mark-trigger model, approximate exchange filters. Not an independent holdout or evidence of live profitability.')

if __name__=='__main__':print(json.dumps(run(),indent=2))
