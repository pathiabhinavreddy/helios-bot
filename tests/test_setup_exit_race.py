import time
from dataclasses import replace
from types import SimpleNamespace
from helios.engine import Engine
from helios.execution import Executor
from helios.exchange import ExchangeError
from test_system import Fixture,FakeExchange
from test_minute import minute_bars


class QuickExitExchange(FakeExchange):
    def __init__(self,trigger='STOP_MARKET',open_position=False,reject_target=False,unbalanced=False,unknown=False):
        super().__init__();self.trigger=trigger;self.open_position=open_position;self.reject_target=reject_target
        self.unbalanced=unbalanced;self.unknown_exit=unknown;self.states={};self.closed=False
    def order(self,symbol,side,quantity,client_id,reduce=False):
        assert not reduce,'Normal setup exit must not issue an emergency close'
        result=super().order(symbol,side,quantity,client_id,reduce)
        self.symbol=symbol;self.entry_side=side;self.quantity=float(quantity);return result
    def protect(self,symbol,side,price,kind,cid):
        if self.reject_target and kind=='TAKE_PROFIT_MARKET':self.closed=True;raise ExchangeError('Position already closed',ambiguous=False)
        result=super().protect(symbol,side,price,kind,cid)
        self.states[str(result['algoId'])]=dict(algoStatus='NEW',orderType=kind,symbol=symbol,side=side,closePosition=True,workingType='MARK_PRICE',triggerPrice=price,actualOrderId='0')
        return result
    def request(self,method,path,params=None,signed=False):
        state=dict(self.states[str(params['algoId'])])
        if not self.open_position:self.closed=True
        state['algoStatus']='CANCELED' if self.open_position or self.unknown_exit else 'FINISHED' if state['orderType']==self.trigger else 'EXPIRED'
        state['actualOrderId']='456' if state['algoStatus']=='FINISHED' else ''
        return state
    def positions(self):
        return [] if self.closed else [dict(symbol=self.symbol,positionAmt=str(self.quantity if self.entry_side=='BUY' else -self.quantity))]
    def algos(self):return []
    def fills(self,symbol,start):
        return [dict(orderId=123,side=self.entry_side,qty=str(self.quantity),commissionAsset='USDT',commission='.001',realizedPnl='0',time=1),
                dict(orderId=456,side='SELL' if self.entry_side=='BUY' else 'BUY',qty=str(self.quantity/2 if self.unbalanced else self.quantity),commissionAsset='USDT',commission='.001',realizedPnl='-.02',time=2)]


class SetupExitRaceTests(Fixture):
    def execute(self,exchange):
        exchange.store=self.db
        return Executor(replace(self.c,mode='testnet'),self.db,exchange,self.risk,'build').enter('AAAUSDT',self.plan())
    def test_stop_fills_before_verification_is_normal_audited_close(self):
        ex=QuickExitExchange();trade=self.execute(ex)
        self.assertEqual(trade['status'],'CLOSED');self.assertTrue(trade['audit_verified'])
        self.assertTrue(trade['protection_setup_exit']);self.assertFalse(trade['protected'])
        self.assertIsNone(self.db.get('halt'));self.assertEqual(ex.order_calls,1)
    def test_take_profit_fills_before_verification_is_normal_close(self):
        trade=self.execute(QuickExitExchange(trigger='TAKE_PROFIT_MARKET'))
        self.assertEqual(trade['status'],'CLOSED');self.assertIsNone(self.db.get('halt'))
    def test_stop_fills_before_sibling_submission_rejection_is_reconciled(self):
        ex=QuickExitExchange(reject_target=True);trade=self.execute(ex)
        self.assertEqual(trade['status'],'CLOSED');self.assertEqual(ex.order_calls,1);self.assertIsNone(self.db.get('halt'))
    def test_open_unprotected_position_still_halts(self):
        with self.assertRaises(ExchangeError):self.execute(QuickExitExchange(open_position=True))
        self.assertTrue(self.db.get('halt'));self.assertEqual(len(self.db.trades(active=True)),1)
    def test_flat_without_known_protective_fill_still_halts(self):
        with self.assertRaises(ExchangeError):self.execute(QuickExitExchange(unknown=True))
        self.assertTrue(self.db.get('halt'))
    def test_incomplete_fills_are_not_falsely_marked_closed(self):
        with self.assertRaises(ExchangeError):self.execute(QuickExitExchange(unbalanced=True))
        self.assertTrue(self.db.get('halt'));self.assertNotEqual(self.db.trades()[0]['status'],'CLOSED')
    def test_unfilled_sibling_not_found_after_known_exit_does_not_false_stop(self):
        ex=QuickExitExchange();original=ex.request
        def request(method,path,params=None,signed=False):
            if str(params['algoId'])=='2':raise ExchangeError('Not found',ambiguous=False,code=-2013)
            return original(method,path,params,signed)
        ex.request=request;trade=self.execute(ex)
        self.assertEqual(trade['status'],'CLOSED');self.assertIsNone(self.db.get('halt'))
        self.assertEqual(trade['unavailable_terminal_algo_ids'],['2']);self.assertEqual(ex.order_calls,1)
    def test_engine_reports_closed_not_open_and_deduplicates_same_candle(self):
        c=replace(self.c,mode='testnet');e=Engine(c);ex=QuickExitExchange();ex.store=self.db;ex.offset=0
        e.ex=ex;e.executor.ex=ex;e.initialized=True;e.last_sync=time.monotonic();e.monitor=lambda:(100,100);e.capital=lambda:(100,100)
        end=int(time.time()*1000//60000)*60000-60000;bars=minute_bars(end)
        market=dict(ask=10,bid=10,mark=10,spread_bps=1,funding=0,stale=False)
        rules=dict(tick='.01',step='.001',min_qty='.001',max_qty='1000',min_notional=5)
        e.data=SimpleNamespace(symbols=['AAAUSDT'],refresh=lambda:None,candles=lambda s:bars,markets=lambda:{'AAAUSDT':market},market=lambda s:market,rules={'AAAUSDT':rules})
        e.strategy.evaluate=lambda s,b:dict(side='BUY',price=10,atr=.1,bar_move=0,ts=b[-1]['ts'],reason='Fixture breakout')
        e.step()
        self.assertEqual(self.db.snapshot()['signals'][0]['entry_state'],'CLOSED_ON_PROTECTION')
        self.assertEqual(self.db.get('status')['state'],'RUNNING')
        e.step();self.assertEqual(ex.order_calls,1)
