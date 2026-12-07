"""Persist intent before submitting; bracket fills; reconcile on every heartbeat.
Multiple symbols on a dedicated account; one protected position per symbol. Circuit breakers latch.
"""
import time
import uuid
from .risk import number, grid, fixed_levels, RiskRejected
from .exchange import ExchangeError

class Executor:
    def __init__(self, config, store, exchange, risk, fingerprint):
        self.c, self.db, self.ex, self.risk = config, store, exchange, risk
        self.fingerprint = fingerprint
        self.real = config.mode in ('testnet', 'live')

    def enter(self, symbol, plan):
        if any(t['symbol']==symbol for t in self.db.trades(active=True)) or self.db.get('halt') or self.db.get('entry_stopped'):
            return
        t = dict(plan, id='h'+uuid.uuid4().hex[:24], symbol=symbol, mode=self.c.mode,
                 opened=time.time(), status='INTENT', fingerprint=self.fingerprint)
        t.setdefault('leverage',self.c.leverage)
        t['opened_server'] = t['opened'] + getattr(self.ex,'offset',0)/1000 if self.real else t['opened']
        self.db.trade(t)  # Durable intent before any network mutation.
        submitted=False
        rejected=False
        try:
            if self.real:
                self.ex.setup(symbol, t['leverage'])
                if self.db.get('entry_stopped'):
                    t.update(status='CLOSED',closed=time.time(),entry_filled=False,pnl=0,close_reason='STOPPED_BEFORE_SUBMISSION')
                    self.db.trade(t);return
                try:
                    submitted=True
                    fill = self.ex.order(symbol, t['side'], number(t['quantity']), t['id'])
                except ExchangeError as error:
                    if not error.ambiguous:
                        rejected=True
                        raise
                    # A timed-out POST can have filled. Query its unique ID; never repeat POST.
                    fill = self.ex.query_order(symbol, t['id'])
                # Persist the ACK identifier before reading optional fill fields.
                # Some demo responses omit avgPrice, even with RESULT requested.
                t['entry_order_id'] = str(fill['orderId'])
                self.db.trade(t)
                for attempt in range(4):
                    quantity=float(fill.get('executedQty',0))
                    average=float(fill.get('avgPrice',0) or 0)
                    if average<=0 and quantity>0 and float(fill.get('cumQuote',0) or 0)>0:
                        average=float(fill['cumQuote'])/quantity
                    if fill.get('status')=='FILLED' and quantity>0 and average>0:break
                    if fill.get('status') in ('CANCELED','EXPIRED','REJECTED') and quantity==0:
                        rejected=True
                        raise ExchangeError('Entry reached a terminal unfilled state',ambiguous=False)
                    if attempt==3:raise ExchangeError('Entry fill/price not confirmed after bounded reads')
                    fill=self.ex.query_order(symbol,t['id'])
                    if fill.get('status')!='FILLED':time.sleep(.2)
                t['quantity']=quantity
                t['entry']=average
                t['status']='FILLED'
                self.db.trade(t)
                t['entry_filled']=True
                if t.get('exit_policy')=='fixed_price':
                    try:t['stop'],t['target']=fixed_levels(t['entry'],t['side'],t['tick'],t['take_profit_fraction'],t['stop_loss_fraction'])
                    except RiskRejected:
                        raise ExchangeError('Filled entry cannot represent fixed TP/SL on the exchange tick') from None
                    costs=t['entry']*(2*self.c.fee_rate+2*self.c.slippage_bps/10000)
                    distance=abs(t['entry']-t['stop'])
                    t.update(planned_loss=t['quantity']*(distance+costs),gross_reward_ratio=abs(t['target']-t['entry'])/distance,
                        reward_ratio=(abs(t['target']-t['entry'])-costs)/(distance+costs),exit_basis='actual_filled_entry')
                    self.db.trade(t)
                if t.get('calculator') and (t['reward_ratio'] < t['calculator_min_net_rr']-1e-8 or abs(t['target']-t['entry']) > t['calculator_max_target_atr']*t['calculator_atr']+1e-8):
                    raise ExchangeError('Filled calculator trade fails cost-adjusted target constraints')
                cost = t['quantity']*(abs(t['entry']-t['stop']) +
                       t['entry']*(2*self.c.fee_rate+self.c.slippage_bps/10000))
                if cost > t['budget']*1.001 or t['quantity']*t['entry'] > t['max_notional']:
                    raise ExchangeError('Fill exceeds planned risk/exposure')
                if not (t['stop']<t['entry']<t['target'] if t['side']=='BUY' else t['target']<t['entry']<t['stop']):
                    raise ExchangeError('Entry filled beyond protection prices')
                distance = abs(t['entry']-t['stop'])
                if t.get('exit_policy')=='fixed_price':
                    if t['planned_loss']>t['budget']*1.001:raise ExchangeError('Fixed-exit fill exceeds planned risk budget')
                elif t.get('rr_basis')=='net_estimated_costs':
                    costs=t['entry']*(2*self.c.fee_rate+2*self.c.slippage_bps/10000)
                    delta=t['min_reward_ratio']*(distance+costs)+costs
                    floor=grid(t['entry']+delta if t['side']=='BUY' else t['entry']-delta,t['tick'],up=t['side']=='BUY')
                    t['target']=max(t['target'],floor) if t['side']=='BUY' else min(t['target'],floor)
                    t['gross_reward_ratio']=abs(t['target']-t['entry'])/distance
                    t['reward_ratio']=(abs(t['target']-t['entry'])-costs)/(distance+costs)
                    t['odds_estimate_basis']='pre-fill quote; actual fill can adjust target'
                else:
                    delta=self.c.reward_ratio*distance
                    t['target']=grid(t['entry']+delta if t['side']=='BUY' else t['entry']-delta,t['tick'],up=t['side']=='BUY')
                    t['reward_ratio']=abs(t['target']-t['entry'])/distance
                if t['target']<=0:
                    raise ExchangeError('Invalid filled-entry target')
                if t.get('max_target_distance') and abs(t['target']-t['entry'])>t['max_target_distance']:
                    raise ExchangeError('Fill requires target beyond volatility cap')
                other = 'SELL' if t['side']=='BUY' else 'BUY'
                sl = self.ex.protect(symbol, other, number(t['stop']), 'STOP_MARKET', t['id']+'s')
                t['stop_algo'] = str(sl['algoId'])
                self.db.trade(t)
                tp = self.ex.protect(symbol, other, number(t['target']), 'TAKE_PROFIT_MARKET', t['id']+'t')
                t['target_algo'] = str(tp['algoId'])
                self.db.trade(t)
                # Verify both protections using independent reads, not just submission ACKs.
                for key in ('stop_algo','target_algo'):
                    state = self._query_protection(t,key)
                    if state['algoStatus'] != 'NEW':
                        if self._finish_setup_exit(t):return t
                        raise ExchangeError('Protection not confirmed active')
                t['protected'] = True
            else:
                t['protected'] = True
                t['entry_filled']=True
                t['entry_fee'] = t['quantity']*t['entry']*self.c.fee_rate
            t['status'] = 'OPEN'
            self.db.trade(t)
            self.db.event('INFO', f"{self.c.mode.upper()} {symbol} {t['side']}: protected position opened")
            return t
        except Exception as e:
            # A stop may fill while the sibling is submitted/verified. Confirm
            # flat plus an actual protective fill before treating it as failure.
            if self.real and t.get('stop_algo'):
                try:
                    if self._finish_setup_exit(t):return t
                except Exception:
                    pass  # Original failure remains fatal if reconciliation fails.
            # Log a bounded reason; never interpolate network request URLs or environment values.
            if t['status']=='INTENT' and (not submitted or rejected):
                t.update(status='CLOSED',closed=time.time(),pnl=0,entry_filled=False,
                         audit_verified=False,close_reason='ENTRY_NOT_OPENED')
                self.db.trade(t)
            reason=str(e) if isinstance(e,ExchangeError) else type(e).__name__
            self.risk.halt('Entry/protection failure: '+reason)
            raise

    def _query_protection(self,t,key):
        if hasattr(self.ex,'query_algo'):
            return self.ex.query_algo(t[key],t['id']+('s' if key=='stop_algo' else 't'),t['symbol'])
        return self.ex.request('GET','/fapi/v1/algoOrder',dict(algoId=t[key]),True)

    def _finish_setup_exit(self,t):
        if any(p['symbol']==t['symbol'] for p in self.ex.positions()):return False
        states=[];triggered=False
        for key,kind,level in (('stop_algo','STOP_MARKET',t['stop']),('target_algo','TAKE_PROFIT_MARKET',t['target'])):
            if not t.get(key):continue
            try:state=self._query_protection(t,key)
            except ExchangeError as error:
                if error.code!=-2013:raise
                states.append(dict(algo_id=t[key],status='NOT_VISIBLE_AFTER_FLAT',actual_order_id=None));continue
            if state.get('symbol')!=t['symbol'] or state.get('orderType',state.get('type'))!=kind or not state.get('closePosition') or state.get('workingType')!='MARK_PRICE' or state.get('side')!=('SELL' if t['side']=='BUY' else 'BUY') or abs(float(state.get('triggerPrice',0))-level)>float(t['tick'])/2:
                return False
            actual=state.get('actualOrderId')
            if state.get('algoStatus')=='FINISHED' and actual not in (None,'',0,'0'):triggered=True
            states.append(dict(algo_id=t[key],status=state.get('algoStatus'),actual_order_id=actual))
        if not triggered:return False
        t.update(protection_setup_exit=True,protected=False,close_reason='PROTECTION_TRIGGERED_DURING_SETUP',protection_setup_states=states)
        self.db.trade(t)
        self._finish_real(t)  # Requires matching full entry/exit fills and fees.
        self.db.event('INFO',t['symbol']+': protective exit filled during setup; account flat and fills reconciled, no shutdown required')
        return True

    def manual_close(self,trade_id,market=None):
        trades=[t for t in self.db.trades(active=True) if t['id']==trade_id]
        if not trades:return
        t=trades[0];symbol=t['symbol']
        t['close_reason']='MANUAL';self.db.trade(t)
        if not self.real:
            price=market['mark']*(1-self.c.slippage_bps/10000 if t['side']=='BUY' else 1+self.c.slippage_bps/10000)
            pnl=(price-t['entry'])*t['quantity']*(1 if t['side']=='BUY' else -1)-t.get('entry_fee',0)-price*t['quantity']*self.c.fee_rate
            t.update(status='CLOSED',closed=time.time(),exit=price,pnl=pnl,audit_verified=False)
            self.db.trade(t);self.db.event('INFO',symbol+': simulated manual close confirmed')
            return
        positions=[p for p in self.ex.positions() if p['symbol']==symbol]
        if positions:
            q=float(positions[0]['positionAmt'])
            if abs(abs(q)-t['quantity'])>1e-8 or (q>0)!=(t['side']=='BUY'):raise ExchangeError('Manual close position differs from ledger')
            client_id=t['id']+'m'
            t['manual_close_client_id']=client_id;self.db.trade(t)
            try:result=self.ex.order(symbol,'SELL' if q>0 else 'BUY',number(abs(q)),client_id,True)
            except ExchangeError as error:
                if not error.ambiguous:raise
                result=self.ex.query_order(symbol,client_id)
            t['manual_close_order_id']=str(result['orderId']);self.db.trade(t)
            if any(p['symbol']==symbol for p in self.ex.positions()):
                raise ExchangeError('Manual close not confirmed flat; protections retained')
        self._finish_real(t)
        self.db.event('INFO',symbol+': manual close confirmed; sibling protections cleaned after flat confirmation')

    def emergency(self):
        if not self.real:
            return  # Simulated positions are closed by the engine with current marks.
        # Flatten only owned symbols; startup rejects an account with unrelated exposure.
        for t in self.db.trades(active=True):
            s = t['symbol']
            try:
                # Cancels uncertain pending entry, but never cancels protective algo stops first.
                try:
                    self.ex.request('DELETE', '/fapi/v1/allOpenOrders', dict(symbol=s), True)
                except ExchangeError:
                    self.db.event('CRITICAL', 'Pending-entry cancellation uncertain; reconciliation required')
                positions = [p for p in self.ex.positions() if p['symbol']==s]
                for p in positions:
                    q = float(p['positionAmt'])
                    close_id = t['id']+'x'
                    # Exactly one reduce-only close attempt; ambiguous result is not blindly retried.
                    t['emergency_client_id'] = close_id
                    self.db.trade(t)
                    close = self.ex.order(s, 'SELL' if q>0 else 'BUY', number(abs(q)), close_id, True)
                    t['emergency_order_id'] = str(close['orderId'])
                    self.db.trade(t)
                if any(p['symbol']==s for p in self.ex.positions()):
                    raise ExchangeError('Emergency close not yet confirmed flat')
                self._finish_real(t)
                self.db.event('WARNING', f'{s} emergency flatten confirmed')
            except Exception:
                self.db.event('CRITICAL', f'{s}: FLAT STATE UNCONFIRMED. Exchange stops retained; inspect account immediately')

    def _cleanup(self, t):
        # Flat is confirmed before siblings are canceled. Discover by client ID too, for
        # a crash between exchange ACK and local persistence of an algo ID.
        algos = self.ex.algos()
        for a in algos:
            if a['symbol']==t['symbol'] and str(a.get('clientAlgoId', '')).startswith(t['id']):
                self.ex.cancel_algo(a['algoId'])

    def _finish_real(self, t):
        if any(p['symbol']==t['symbol'] for p in self.ex.positions()):
            raise ExchangeError('Exit accounting requires confirmed flat position')
        self._cleanup(t)
        # Reconcile fills by exchange order IDs. A completed algo exposes actualOrderId.
        ids = {str(t[k]) for k in ('entry_order_id','emergency_order_id','manual_close_order_id') if t.get(k)}
        if t.get('manual_close_client_id') and not t.get('manual_close_order_id'):
            ids.add(str(self.ex.query_order(t['symbol'],t['manual_close_client_id'])['orderId']))
        missing=[]
        for key in ('stop_algo','target_algo'):
            if t.get(key):
                try:a = self._query_protection(t,key)
                except ExchangeError as error:
                    if error.code!=-2013:raise
                    missing.append(t[key]);continue
                if a.get('actualOrderId') not in (None,'',0,'0'):
                    ids.add(str(a['actualOrderId']))
        if t.get('emergency_client_id') and not t.get('emergency_order_id'):
            o = self.ex.query_order(t['symbol'], t['emergency_client_id'])
            ids.add(str(o['orderId']))
        fills = self.ex.fills(t['symbol'], t.get('opened_server',t['opened'])-1)
        relevant = [f for f in fills if str(f['orderId']) in ids]
        # No fills can mean setup failed before entry submission. Mark separately, never as validated.
        bought = sum(float(f['qty']) for f in relevant if f['side']=='BUY')
        sold = sum(float(f['qty']) for f in relevant if f['side']=='SELL')
        if abs(bought-sold)>1e-8 or len(relevant)<2 or any(f['commissionAsset']!='USDT' for f in relevant):
            raise ExchangeError('Incomplete/unsupported fill accounting; manual reconciliation required')
        first_fill = min(float(f['time']) for f in relevant)
        if any(str(f['orderId']) not in ids and float(f['time'])>=first_fill for f in fills):
            raise ExchangeError('Unattributed fills on dedicated account')
        t.update(status='CLOSED', closed=time.time(), audit_verified=True,
                 pnl=sum(float(f['realizedPnl'])-float(f['commission']) for f in relevant), fills=relevant,
                 unavailable_terminal_algo_ids=missing)
        self.db.trade(t)
        self.db.event('INFO', f"{t['symbol']} closed; net fill P&L {t['pnl']:.4f} USDT (funding in equity)")

    def reconcile(self):
        if not self.real:
            return
        trades = self.db.trades(active=True)
        positions = self.ex.positions()
        if len({t['symbol'] for t in trades})!=len(trades):
            raise ExchangeError('Multiple active ledger entries for the same symbol are unsupported')
        if self.ex.open_orders():
            raise ExchangeError('Unexpected pending standard orders on dedicated account')
        known_algos = {str(t[k]) for t in trades for k in ('stop_algo','target_algo') if t.get(k)}
        if any(str(a['algoId']) not in known_algos for a in self.ex.algos()):
            raise ExchangeError('Unmanaged conditional orders on dedicated account')
        owned = {t['symbol'] for t in trades}
        if any(p['symbol'] not in owned for p in positions):
            raise ExchangeError('Unmanaged account exposure detected')
        for t in trades:
            ps = [p for p in positions if p['symbol']==t['symbol']]
            if not ps:
                if t['status']=='INTENT':
                    raise ExchangeError('Unresolved entry intent from a previous process')
                self._finish_real(t)
                continue
            if t['status']!='OPEN' or not t.get('protected'):
                raise ExchangeError('Position is not known to be protected')
            p = ps[0]
            amt = float(p['positionAmt'])
            if len(ps)!=1 or abs(abs(amt)-t['quantity'])>1e-8 or (amt>0)!=(t['side']=='BUY'):
                raise ExchangeError('Exchange position differs from local ledger')
            liquidation=float(p.get('liquidationPrice',0))
            buffer=float(p['markPrice'])*t.get('liquidation_buffer_fraction',self.c.liquidation_buffer_fraction)
            if liquidation>0 and ((amt>0 and t['stop']<=liquidation+buffer) or (amt<0 and t['stop']>=liquidation-buffer)):
                raise ExchangeError('Stop lacks required clearance ahead of liquidation')
            for key,kind in (('stop_algo','STOP_MARKET'),('target_algo','TAKE_PROFIT_MARKET')):
                a = self._query_protection(t,key)
                if a['algoStatus']!='NEW' or a['symbol']!=t['symbol'] or a.get('orderType',a.get('type'))!=kind or not a.get('closePosition') or a.get('workingType')!='MARK_PRICE' or a['side']!=('SELL' if t['side']=='BUY' else 'BUY') or abs(float(a['triggerPrice'])-t['stop' if key=='stop_algo' else 'target'])>float(t['tick'])/2:
                    # A trigger may have just fired: verify flat before treating as protection failure.
                    if not any(x['symbol']==t['symbol'] for x in self.ex.positions()):
                        self._finish_real(t)
                        break
                    raise ExchangeError('Missing/triggering protection while position is still open')

    def mark_simulated(self, markets, candles=None, force=False, only_symbol=None):
        if self.real:
            return
        for t in self.db.trades(active=True):
            s = t['symbol']
            if (only_symbol is not None and s!=only_symbol) or s not in markets:continue
            m = markets[s]
            bar = (candles or {}).get(s)
            long = t['side']=='BUY'
            low,high = (bar['low'],bar['high']) if bar and bar['ts']>t.get('entry_bar_ts',0) else (m['mark'],m['mark'])
            stop_hit = low <= t['stop'] if long else high >= t['stop']
            target_hit = high >= t['target'] if long else low <= t['target']
            if not (stop_hit or target_hit or force):
                continue
            # When OHLC touches both barriers, assume the adverse barrier happened first.
            price = t['stop'] if stop_hit else t['target'] if target_hit else m['mark']
            if stop_hit and bar:
                price = min(price,bar['open']) if long else max(price,bar['open'])
            price *= 1-self.c.slippage_bps/10000 if long else 1+self.c.slippage_bps/10000
            pnl = (price-t['entry'])*t['quantity']*(1 if long else -1)
            pnl -= t.get('entry_fee',0)+price*t['quantity']*self.c.fee_rate
            t.update(status='CLOSED', closed=time.time(), pnl=pnl, exit=price, audit_verified=False,
                     close_reason='stop' if stop_hit else 'target' if target_hit else 'shutdown')
            self.db.trade(t)
            self.db.event('INFO', f'{s} simulated close: {pnl:+.4f} USDT')
