import time
import unittest
from dataclasses import replace
from types import SimpleNamespace
from helios.engine import Engine
from helios.execution import Executor
from test_system import Fixture,FakeExchange

class MultiExchange:
    def __init__(self,trades):
        self.ps=[dict(symbol=t['symbol'],positionAmt=str(t['quantity']),markPrice=str(t['entry']),liquidationPrice='0') for t in trades]
        self.conditional=[];self.states={};self.fill_rows={};self.close_calls=[];self.cancelled=[]
        for t in trades:
            for key,kind,price in [('stop_algo','STOP_MARKET',t['stop']),('target_algo','TAKE_PROFIT_MARKET',t['target'])]:
                aid=t[key]
                self.conditional.append(dict(algoId=aid,symbol=t['symbol'],clientAlgoId=t['id']+key))
                self.states[aid]=dict(algoStatus='NEW',symbol=t['symbol'],orderType=kind,closePosition=True,
                    workingType='MARK_PRICE',side='SELL',triggerPrice=str(price),actualOrderId='0')
    def positions(self):return self.ps
    def open_orders(self):return []
    def algos(self):return self.conditional
    def request(self,method,path,params=None,signed=False):
        if path=='/fapi/v1/algoOrder':return self.states[str(params['algoId'])]
        return {}
    def cancel_algo(self,aid):
        a=next(v for v in self.conditional if str(v['algoId'])==str(aid))
        assert not any(p['symbol']==a['symbol'] for p in self.ps),'Cannot cancel protection on an open symbol'
        self.cancelled.append(str(aid));self.conditional=[v for v in self.conditional if str(v['algoId'])!=str(aid)]
    def fills(self,symbol,start):return self.fill_rows[symbol]
    def order(self,symbol,side,quantity,client_id,reduce=False):
        assert reduce,'Emergency writes must be reduce-only'
        self.close_calls.append(symbol);self.ps=[p for p in self.ps if p['symbol']!=symbol]
        return dict(orderId='close'+symbol,status='FILLED',executedQty=quantity,avgPrice='10')

class MultiplePositionTests(Fixture):
    def fixtures(self):
        trades=[]
        for index,symbol in enumerate(('AAAUSDT','BBBUSDT')):
            t=dict(self.plan(),id='trade'+str(index),mode='testnet',symbol=symbol,status='OPEN',
                   opened=1,entry_order_id='entry'+symbol,stop_algo=str(index*2+1),target_algo=str(index*2+2),protected=True)
            self.db.trade(t);trades.append(t)
        ex=MultiExchange(trades)
        executor=Executor(replace(self.c,mode='testnet'),self.db,ex,self.risk,'build')
        return trades,ex,executor
    def fill(self,t,exit_id):
        return [dict(orderId=t['entry_order_id'],side='BUY',qty=str(t['quantity']),commissionAsset='USDT',commission='.01',realizedPnl='0',time=1000),
                dict(orderId=exit_id,side='SELL',qty=str(t['quantity']),commissionAsset='USDT',commission='.01',realizedPnl='.1',time=2000)]
    def test_two_distinct_symbols_can_enter(self):
        ex=FakeExchange();ex.store=self.db
        executor=Executor(replace(self.c,mode='testnet'),self.db,ex,self.risk,'build')
        executor.enter('AAAUSDT',self.plan());executor.enter('BBBUSDT',self.plan());executor.enter('AAAUSDT',self.plan())
        self.assertEqual(ex.order_calls,2);self.assertEqual(len(self.db.trades(active=True)),2)
        self.assertTrue(all(t['protected'] for t in self.db.trades(active=True)))
    def test_reconcile_preserves_two_protected_positions(self):
        trades,ex,executor=self.fixtures();executor.reconcile()
        self.assertEqual(len(self.db.trades(active=True)),2);self.assertEqual(ex.cancelled,[])
    def test_one_symbol_exit_does_not_cancel_other_protection(self):
        trades,ex,executor=self.fixtures();a,b=trades
        ex.ps=[p for p in ex.ps if p['symbol']!=a['symbol']]
        ex.states[a['stop_algo']].update(algoStatus='FINISHED',actualOrderId='exitA')
        ex.fill_rows[a['symbol']]=self.fill(a,'exitA')
        executor.reconcile()
        self.assertEqual([t['symbol'] for t in self.db.trades(active=True)],[b['symbol']])
        self.assertEqual(set(ex.cancelled),{a['stop_algo'],a['target_algo']})
        self.assertEqual({a['symbol'] for a in ex.algos()},{b['symbol']})
    def test_emergency_flattens_all_symbols_independently(self):
        trades,ex,executor=self.fixtures()
        for t in trades:ex.fill_rows[t['symbol']]=self.fill(t,'close'+t['symbol'])
        executor.emergency()
        self.assertEqual(set(ex.close_calls),{'AAAUSDT','BBBUSDT'})
        self.assertEqual(ex.positions(),[]);self.assertEqual(self.db.trades(active=True),[])
    def test_other_testnet_wallet_funds_cannot_expand_allocation(self):
        trades,ex,executor=self.fixtures()
        e=Engine(replace(self.c,mode='testnet'))
        usdt=dict(asset='USDT',walletBalance='10000',unrealizedProfit='0',availableBalance='10000',positionInitialMargin='0',openOrderInitialMargin='0')
        def request(method,path,**kwargs):
            return dict(multiAssetsMargin=False) if 'multiAssets' in path else dict(dualSidePosition=False)
        e.ex=SimpleNamespace(account=lambda:dict(assets=[usdt]),request=request)
        self.db.set('account_baseline',10000);self.db.set('income_cursor',int(time.time()*1000)+10000)
        equity,free=e.capital()
        self.assertEqual(equity,100)
        self.assertAlmostEqual(free,100-sum(t['notional']/self.c.leverage for t in trades))
        self.assertLess(free,50)
        usdt['positionInitialMargin']='70'
        self.assertEqual(e.capital(),(100,30))
    def test_simulated_exit_only_touches_selected_symbol(self):
        executor=Executor(self.c,self.db,None,self.risk,'build')
        p=self.plan();p['entry_bar_ts']=1
        executor.enter('AAAUSDT',p);executor.enter('BBBUSDT',p)
        executor.mark_simulated({'AAAUSDT':dict(mark=9)},{'AAAUSDT':dict(ts=2,open=9,low=8,high=9.5)},only_symbol='AAAUSDT')
        self.assertEqual([t['symbol'] for t in self.db.trades(active=True)],['BBBUSDT'])
        executor.mark_simulated({'BBBUSDT':dict(mark=10)},only_symbol='BBBUSDT')
        self.assertEqual(len(self.db.trades(active=True)),1)


    def test_engine_submits_two_distinct_qualified_pairs(self):
        from test_minute import minute_bars
        c=replace(self.c,mode='testnet');e=Engine(c)
        ex=FakeExchange();ex.store=self.db;ex.offset=0
        original=ex.request
        def request(method,path,*args,**kwargs):
            if 'multiAssets' in path:return dict(multiAssetsMargin=False)
            if 'positionSide' in path:return dict(dualSidePosition=False)
            return original(method,path,*args,**kwargs)
        ex.request=request
        ex.account=lambda:dict(assets=[dict(asset='USDT',walletBalance='10000',unrealizedProfit='0',availableBalance='10000')])
        e.ex=ex;e.executor.ex=ex;e.initialized=True;e.last_sync=time.monotonic();e.last_monitor_time=time.monotonic()
        e.monitor=lambda:(100,100)
        self.db.set('account_baseline',10000);self.db.set('income_cursor',int(time.time()*1000)+10000)
        symbols=[f'COIN{i}USDT' for i in range(20)]
        end=int(time.time()*1000//60000)*60000-60000;cs=minute_bars(end)
        market=dict(ask=10,bid=10,mark=10,spread_bps=1,funding=0,stale=False)
        rules=dict(tick='.01',step='.01',min_qty='.01',max_qty='10000',min_notional=5)
        e.data=SimpleNamespace(symbols=symbols,refresh=lambda:None,candles=lambda symbol:cs,
            markets=lambda:{symbol:dict(market) for symbol in symbols},market=lambda symbol:dict(market),
            rules={symbol:dict(rules) for symbol in symbols})
        e.strategy.evaluate=lambda symbol,rows:dict(side='BUY' if symbol in symbols[:2] else 'WAIT',
            price=10,atr=.1,bar_move=0,ts=cs[-1]['ts'],reason='Confirmed breakout above TRAMA')
        e.step()
        self.assertEqual(ex.order_calls,2);self.assertEqual(len(self.db.trades(active=True)),2)
        equity,free=e.capital();self.assertEqual(equity,100);self.assertAlmostEqual(free,44.5)

if __name__=='__main__':unittest.main()
