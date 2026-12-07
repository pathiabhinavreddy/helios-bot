import hashlib
import time
import math
import json
from .config import Config
from .storage import Store
from .exchange import Binance, ExchangeError, MarketDataUnavailable, ProtectionReadUnavailable
from .data import Collector
from .strategy import Strategy
from .risk import Risk, RiskRejected
from .execution import Executor
from .profiles import entry_config
from .validation import fingerprint, validate

class Engine:
    def __init__(self, config):
        self.base_c=config
        self.c = entry_config(config)
        self.db = Store(config.database)
        existing = self.db.get('config')
        if existing and existing['mode'] != config.mode:
            raise ValueError('Use a separate database for each mode')
        self.fingerprint = fingerprint(config)
        if self.db.get('build') not in (None,self.fingerprint):
            raise ValueError('Build/config changed: use a new database after reconciling the old one')
        self.db.set('build', self.fingerprint)
        self.db.set('config', self.c.public())
        self.ex = Binance(config.mode)
        self.data = Collector(self.ex, self.c)
        self.risk = Risk(self.c, self.db)
        self.strategy = Strategy(self.c)
        self.executor = Executor(self.c, self.db, self.ex, self.risk, self.fingerprint)
        self.cursor = 0
        self.last_sync = 0
        self.last_income_check = 0
        self.last_mode_check = 0
        self.markets = {}
        self.initialized = False
        self.last_monitor_time=0
        self.saved_candles={}
        self.data_retry_after=0

    def sync_entry_profile(self,now=None):
        if not self.base_c.aggressive_until:return
        effective=entry_config(self.base_c,now)
        if effective==self.c:return
        self.c=effective
        for component in (self.data,self.risk,self.strategy,self.executor):component.c=effective
        self.strategy.cache.clear()
        self.db.set('config',effective.public())
        self.db.event('INFO','Entry profile updated: '+('aggressive today' if effective!=self.base_c else 'normal selective settings restored'))

    def initialize(self):
        if self.c.mode=='live':
            if not self.c.live_enabled:
                raise ValueError('Live trading disabled in config')
            report = validate(self.c.validation_database, self.fingerprint)
            if not report['passed']:
                raise ValueError('Live validation gate failed: '+'; '.join(report['reasons']))
        self.data.initialize()
        if self.executor.real:
            account_id = hashlib.sha256(self.ex.key.encode()).hexdigest()
            if self.db.get('account_binding', account_id)!=account_id:
                raise ValueError('API key changed: reconcile and use a new database')
            self.db.set('account_binding',account_id)
            self.executor.reconcile()
            allowed = {t['symbol'] for t in self.db.trades(active=True)}
            if self.ex.open_orders():
                raise ExchangeError('Pending standard orders on account; resolve before starting')
            if any(a['symbol'] not in allowed for a in self.ex.algos()):
                raise ExchangeError('Unmanaged conditional orders on account')
            equity,available = self.capital()
            if self.c.mode=='live' and not self.db.get('live_initialized'):
                # Keep the first real-money account near the requested $100 allocation.
                balance = self._account_equity
                if balance < self.c.starting_capital or balance > 110:
                    raise ValueError('First live launch requires dedicated USDT equity between $100 and $110')
                self.db.set('live_initialized',True)
        self.initialized = True
        self.db.event('INFO', f'{self.c.mode.upper()} initialized: scanning {len(self.data.symbols)} pairs; no per-trade prompts')
        self.publish('READY')

    def capital(self):
        if self.executor.real:
            a = self.ex.account()
            assets = a['assets']
            # Demo wallets can hold unused assets. Verify actual margin/position modes
            # instead of treating unrelated wallet balances as cross-asset collateral.
            if time.monotonic()-self.last_mode_check>=60:
                multi = self.ex.request('GET','/fapi/v1/multiAssetsMargin',signed=True)
                position_mode = self.ex.request('GET','/fapi/v1/positionSide/dual',signed=True)
                if multi.get('multiAssetsMargin') is not False or position_mode.get('dualSidePosition') is not False:
                    raise ExchangeError('One-way positions and single-asset margin required')
                self.last_mode_check = time.monotonic()
            usdt = next(v for v in assets if v['asset']=='USDT')
            total = float(usdt['walletBalance'])+float(usdt['unrealizedProfit'])
            self._account_equity = total
            baseline = self.db.get('account_baseline')
            if baseline is None:
                if total < self.c.starting_capital:
                    raise ExchangeError('Insufficient USDT equity for starting allocation')
                baseline = total
                self.db.set('account_baseline', baseline)
                self.db.set('income_cursor',int(time.time()*1000))
            # Dedicated account delta includes fees, realized/unrealized P&L, and funding.
            equity = self.c.starting_capital+total-baseline
            if time.monotonic()-self.last_income_check>60:
                start = self.db.get('income_cursor')
                end = int(time.time()*1000)-1000
                if end>start:
                    rows = self.ex.request('GET','/fapi/v1/income',dict(startTime=start,endTime=end,limit=1000),True)
                    if len(rows)>=1000:
                        raise ExchangeError('Income ledger pagination required')
                    if any(r['incomeType']=='TRANSFER' and float(r['income'])!=0 for r in rows):
                        raise ExchangeError('External capital transfer detected; allocation baseline invalid')
                    self.db.set('income_cursor',end+1)
                self.last_income_check = time.monotonic()
            # The testnet wallet may contain much more than the bot's allocation.
            # Reserve collateral for every owned position so extra virtual funds
            # cannot silently finance unbounded exposure against a $100 budget.
            ledger_margin=sum(max(t.get('notional',0),t['quantity']*t['entry'])/t.get('leverage',self.c.leverage)
                              for t in self.db.trades(active=True))
            used_margin=max(float(usdt.get('positionInitialMargin',0)),ledger_margin)
            used_margin+=float(usdt.get('openOrderInitialMargin',0))
            free=max(0,equity-used_margin)
            available=min(float(usdt['availableBalance']),free)
            owned={t['symbol'] for t in self.db.trades(active=True)}
            positive_pnl=sum(max(0,float(v.get('unrealizedProfit',0))) for v in a.get('positions',[]) if v.get('symbol') in owned)
            open_risk=sum(t.get('planned_loss',t.get('budget',0)) for t in self.db.trades(active=True))+positive_pnl
            self.db.set('portfolio',dict(open_positions=len(owned),reserved_margin=used_margin,
                        free_margin=available,equity=equity,open_stop_risk=open_risk))
            return equity,available
        trades = self.db.trades()
        equity = self.c.starting_capital+sum(t.get('pnl',0) for t in trades if t['status']=='CLOSED')
        margin = 0
        for t in self.db.trades(active=True):
            mark = self.markets.get(t['symbol'],{}).get('mark', t['entry'])
            equity += (mark-t['entry'])*t['quantity']*(1 if t['side']=='BUY' else -1)-t.get('entry_fee',0)
            margin += t['notional']/t.get('leverage',self.c.leverage)
        free=max(0,equity-margin)
        open_risk=sum(t.get('planned_loss',t.get('budget',0))+max(0,(self.markets.get(t['symbol'],{}).get('mark',t['entry'])-t['entry'])*t['quantity']*(1 if t['side']=='BUY' else -1)) for t in self.db.trades(active=True))
        self.db.set('portfolio',dict(open_positions=len(self.db.trades(active=True)),reserved_margin=margin,free_margin=free,equity=equity,open_stop_risk=open_risk))
        return equity,free

    def monitor(self):
        if self.executor.real:
            self.executor.reconcile()
        else:
            for t in self.db.trades(active=True):self.markets[t['symbol']]=self.data.market(t['symbol'])
            for t in self.db.trades(active=True):
                s = t['symbol']
                cs = self.data.candles(s)
                # Process closed bars in time order. No future candle used for an earlier entry.
                for bar in cs:
                    if bar['ts']>t.get('last_bar_ts',t.get('entry_bar_ts',0)):
                        self.executor.mark_simulated(self.markets,{s:bar},only_symbol=s)
                for current in self.db.trades(active=True):
                    if current['id']==t['id']:
                        current['last_bar_ts'] = cs[-1]['ts']
                        self.db.trade(current)
                self.executor.mark_simulated(self.markets,only_symbol=s)
        equity,available = self.capital()
        if self.executor.real and self.db.get('emergency_attempted') and self.db.trades(active=True):
            self.risk.halt('Unconfirmed emergency state: exchange reconciliation required')
        allowed = self.risk.check_equity(equity)
        self.db.equity(equity)
        if not allowed:
            if self.executor.real:
                # One attempt per halt, then reconciliation only. Never blindly repeat close writes.
                if not self.db.get('emergency_attempted'):
                    self.db.set('emergency_attempted',True)
                    self.executor.emergency()
            else:
                self.executor.mark_simulated(self.markets,force=True)
        self.last_monitor_time=time.monotonic()
        return equity,available

    def decision(self,symbol,signal):
        self.db.signal(symbol,signal)
        if signal.get('setup_side') not in ('BUY','SELL'):return
        key=f"{signal['ts']}:{signal.get('entry_state')}:{signal['reason']}"
        state_key='last_decision:'+symbol
        if self.db.get(state_key)!=key:
            self.db.event('INFO',f"{symbol} {self.c.interval} {signal['setup_side']}: {signal.get('entry_state')} — {signal['reason']}")
            self.db.set(state_key,key)

    def entry_cooldown(self,symbol,now=None):
        if not self.c.selective_entries:return None,None
        now=time.time() if now is None else now
        trades=[t for t in self.db.trades() if t.get('entry_filled',t.get('protected',False))]
        if not trades:return None,None
        rules=[(max((t['opened'] for t in trades),default=0)+self.c.entry_cooldown_seconds,
                'Portfolio entry cooldown: '+str(self.c.entry_cooldown_seconds//60)+'m between fills'),
               (max((t['opened'] for t in trades if t['symbol']==symbol),default=0)+self.c.symbol_cooldown_seconds,
                'Pair entry cooldown: '+str(self.c.symbol_cooldown_seconds//60)+'m between fills'),
               (max((t.get('closed',0) for t in trades if t['status']=='CLOSED' and t.get('pnl',0)<0),default=0)+self.c.loss_cooldown_seconds,
                'Post-loss cooldown: '+str(self.c.loss_cooldown_seconds//60)+'m before another entry')]
        until,reason=max(rules)
        return (reason,until) if until>now else (None,None)

    def quote_stale(self,market):
        if not market or market.get('stale'):return True
        now=time.time()*1000+(self.ex.offset if self.c.mode!='demo' else 0)
        return any(not -5000<=now-market[key]<=15000 for key in ('book_time','mark_time') if key in market)

    def pause_for_data(self,reason):
        if self.db.get('data_pause')!=reason:
            self.db.event('WARNING',reason+'; entries paused, existing positions and exchange SL/TP retained')
        self.db.set('data_pause',reason)
        self.publish('WAITING_DATA')

    def process_engine_control(self):
        command=self.db.get('engine_command')
        if not command or command['status']!='PENDING':return
        try:
            if command['action']=='stop':
                self.db.set('entry_stopped',True)
                self.db.event('INFO','Entries stopped by user; existing positions and exchange SL/TP remain monitored')
            else:
                if self.executor.real:
                    self.ex.sync();self.executor.reconcile()
                    settings=self.ex.request('GET','/fapi/v1/accountConfig',signed=True)
                    if settings.get('canTrade') is not True or settings.get('dualSidePosition') is not False or settings.get('multiAssetsMargin') is not False:
                        raise ValueError('Account trading permissions or margin modes are not ready')
                    if self.db.get('halt') and (self.db.trades(active=True) or self.ex.positions() or self.ex.open_orders() or self.ex.algos()):
                        raise ValueError('Safety stop requires fully reconciled flat account before Start')
                equity,_=self.capital()
                if not math.isfinite(equity) or equity<=0:raise ValueError('Allocated equity is invalid')
                self.risk.check_equity(equity)
                state=self.db.get('risk')
                if equity<=state['peak']*(1-self.c.max_drawdown_fraction)+1e-9:
                    raise ValueError('Peak drawdown limit remains exceeded')
                if self.c.daily_loss_fraction and equity<=state['day_start']*(1-self.c.daily_loss_fraction)+1e-9:
                    raise ValueError('Daily loss limit remains exceeded')
                with self.db.connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    current=db.execute("SELECT value FROM state WHERE key='engine_command'").fetchone()
                    if not current or json.loads(current[0])['id']!=command['id']:return
                    for key,value in (('halt','null'),('emergency_attempted','false'),('entry_stopped','false')):
                        db.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(key,value))
                self.db.event('INFO','Start accepted after account/risk reconciliation; original loss counters retained')
            command.update(status='DONE',completed=time.time())
        except Exception as error:
            self.db.set('entry_stopped',True)
            reason=str(error) if isinstance(error,(ValueError,ExchangeError)) else type(error).__name__
            command.update(status='FAILED',reason=reason,completed=time.time())
            self.db.event('WARNING','Start/Stop request failed: '+reason)
        self.db.finish_engine_control(command)

    def process_manual_closes(self):
        for command in self.db.close_requests():
            if command['status'] in ('SUBMITTED','UNCERTAIN'):
                self.monitor()
                if any(t['id']==command['trade_id'] for t in self.db.trades(active=True)):
                    self.pause_for_data('Manual close outcome unresolved; exchange reconciliation required, no duplicate close sent');return False
                command.update(status='DONE',completed=time.time());self.db.set('manual_close:'+command['trade_id'],command)
            if command['status']!='PENDING':continue
            key='manual_close:'+command['trade_id']
            command['status']='SUBMITTED';self.db.set(key,command)
            try:
                if self.executor.real:self.executor.reconcile()
                trade=next((t for t in self.db.trades(active=True) if t['id']==command['trade_id']),None)
                market=self.data.market(trade['symbol']) if trade and not self.executor.real else None
                self.executor.manual_close(command['trade_id'],market)
                command.update(status='DONE',completed=time.time());self.db.set(key,command)
            except Exception:
                command['status']='UNCERTAIN';self.db.set(key,command)
                raise
        return True

    def step(self):
        try:self._step_with_data_recovery()
        except ProtectionReadUnavailable as error:
            # Only established, exchange-protected TESTNET positions qualify.
            # Entry/setup errors still latch; no writes are repeated or assumed safe.
            if self.c.mode!='testnet' or not self.initialized or self.db.get('halt') or any(
                t['status']!='OPEN' or not t.get('protected') for t in self.db.trades(active=True)):
                raise
            self.data_retry_after=time.monotonic()+15
            self.pause_for_data(str(error)+'; new entries paused, Binance-held SL/TP retained; protection checks retry automatically')
            if self.db.get('entry_stopped'):self.publish('STOPPED')

    def _step_with_data_recovery(self):
        self.sync_entry_profile()
        self.process_engine_control()
        if time.monotonic()<self.data_retry_after:
            if self.initialized and not self.process_manual_closes():return
            self.monitor()
            self.publish('STOPPED' if self.db.get('halt') or self.db.get('entry_stopped') else 'WAITING_DATA')
            return
        try:self._step()
        except MarketDataUnavailable as error:
            if self.c.mode=='live':raise
            if not self.initialized:self.monitor()
            if self.db.get('halt'):
                self.publish('HALTED');return
            self.data_retry_after=time.monotonic()+15
            self.pause_for_data(str(error))

    def _step(self):
        if not self.initialized:self.initialize()
        if not self.process_manual_closes():return
        if self.c.mode=='demo':self.data.advance_demo()
        if self.c.mode!='demo' and time.monotonic()-self.last_sync>600:
            self.ex.sync();self.last_sync=time.monotonic()
        equity,available=self.monitor()
        if self.db.get('halt') or self.db.get('entry_stopped'):
            self.publish('STOPPED');return
        self.data.refresh()
        snapshots=self.data.markets()
        # Reconcile protections before this point; stale public quotes alone are
        # a recoverable entry pause, not a request to liquidate protected trades.
        critical={t['symbol'] for t in self.db.trades(active=True)}
        if 'BTCUSDT' in self.data.symbols:critical.add('BTCUSDT')
        for symbol in sorted(critical):
            if self.quote_stale(snapshots.get(symbol)):
                snapshots[symbol]=self.data.market(symbol)
                if self.quote_stale(snapshots[symbol]):
                    self.pause_for_data(symbol+': execution quote still stale after targeted refresh')
                    return
                self.db.event('INFO',symbol+': stale bulk quote recovered with targeted REST refresh')
        if self.c.mode!='demo':
            now=time.time()*1000+self.ex.offset
            for symbol in self.data.symbols:
                bars=self.data.candles(symbol)
                if bars and now-bars[-1]['close_ts']>self.c.interval_ms+15000:
                    self.pause_for_data(symbol+': closed candle feed is stale');return
        if self.db.get('data_pause'):
            self.db.event('INFO','Execution data recovered; entry scanning resumed')
            self.db.set('data_pause',None)
        # Check every pair on each pass. Closed-bar histories are cached and the
        # whole universe is refreshed concurrently once per candle, not rotated.
        for symbol in self.data.symbols:
            candles=self.data.candles(symbol)
            if len(candles)<500:raise ExchangeError('Insufficient candle history')
            now_ms=time.time()*1000+(self.ex.offset if self.c.mode!='demo' else 0)
            age_ms=now_ms-candles[-1]['close_ts']
            if self.c.mode!='demo' and age_ms>self.c.interval_ms+15000:
                self.pause_for_data(symbol+': closed candle feed is stale');return
            if self.saved_candles.get(symbol)!=candles[-1]['ts']:
                self.db.candle(symbol,candles);self.saved_candles[symbol]=candles[-1]['ts']
            signal=self.strategy.evaluate(symbol,candles)
            signal.update(symbol=symbol,setup_side=signal.get('candidate_side',signal['side']),strategy_reason=signal['reason'],
                timeframe=self.c.interval,signal_age_seconds=max(0,age_ms/1000),
                entry_state='WAITING_SIGNAL' if signal['side']=='WAIT' else 'QUALIFIED')
            if signal.get('selection') and not signal['selection']['passed']:signal['entry_state']='FILTERED_SETUP'
            expected=int(now_ms//self.c.interval_ms)*self.c.interval_ms-1
            if self.c.mode!='demo' and candles[-1]['close_ts']<expected:
                signal.update(side='WAIT',entry_state='WAITING_DATA',reason='Waiting for the latest closed candle')
                self.decision(symbol,signal);continue
            active=self.db.trades(active=True)
            exposed=any(t['symbol']==symbol for t in active)
            market=snapshots.get(symbol)
            if self.quote_stale(market):
                signal.update(side='WAIT',entry_state='BLOCKED_MARKET',reason='Stale or unavailable execution-market quote')
                self.decision(symbol,signal)
                if exposed or symbol=='BTCUSDT':
                    self.pause_for_data(symbol+': execution quote became stale during scan');return
                continue
            self.markets[symbol]=market
            signal.update(spread_bps=market['spread_bps'],funding=market['funding'])
            try:self.risk.market_check(signal,market)
            except RiskRejected as rejection:
                signal.update(side='WAIT',entry_state='BLOCKED_MARKET',reason=str(rejection))
                if exposed and not rejection.shutdown:
                    signal['reason']+='; existing position and SL/TP retained'
                    if not self.db.get('spread_hold:'+symbol):
                        self.db.event('WARNING',symbol+': spread too wide for entries; existing position and protective orders retained')
                        self.db.set('spread_hold:'+symbol,True)
                self.decision(symbol,signal)
                systemic=rejection.shutdown and (symbol=='BTCUSDT' or str(rejection)=='Invalid market data')
                if systemic or (exposed and rejection.shutdown):
                    self.risk.halt(f'{symbol}: {rejection}');self.monitor();break
                continue
            if self.db.get('spread_hold:'+symbol):self.db.set('spread_hold:'+symbol,False)
            if self.executor.real and active and time.monotonic()-self.last_monitor_time>=self.c.poll_seconds:
                equity,available=self.monitor()
            if self.db.get('halt') or self.db.get('entry_stopped'):break
            if signal['side']=='WAIT':
                self.decision(symbol,signal);continue
            if any(t['symbol']==symbol for t in self.db.trades(active=True)):
                signal.update(side='WAIT',entry_state='SYMBOL_ALREADY_OPEN',reason='This pair already has a protected position; other pairs remain eligible')
                self.decision(symbol,signal);continue
            cooldown,until=self.entry_cooldown(symbol)
            if cooldown:
                signal.update(side='WAIT',entry_state='COOLDOWN',reason=cooldown,next_entry_after=until)
                self.decision(symbol,signal);continue
            key=symbol+':'+str(signal['ts'])
            if self.db.get('last_signal:'+symbol)==key:
                signal.update(side='WAIT',entry_state='ALREADY_TRADED',reason='This candle signal was already submitted')
                self.decision(symbol,signal);continue
            try:
                equity,available=self.capital()
                if not self.risk.check_equity(equity):break
                # Refresh the chosen symbol immediately before an actual order.
                fresh=self.data.market(symbol)
                if self.executor.real and hasattr(self.ex,'symbol_limits'):
                    fresh.update(self.ex.symbol_limits(symbol,self.c.leverage,equity*self.c.max_notional_fraction))
                plan=self.risk.plan(signal,fresh,self.data.rules[symbol],equity,available)
                signal.update(planned_stop=plan['stop'],planned_target=plan['target'],
                              planned_reward_ratio=plan['reward_ratio'],planned_gross_reward_ratio=plan['gross_reward_ratio'],
                              planned_leverage=plan['leverage'])
                plan.update(entry_bar_ts=signal['ts'],signal_ts=signal['ts'],
                            timeframe=self.c.interval,strategy=signal.get('strategy'))
                signal.update(entry_state='SUBMITTING',reason='Qualified signal; sending a protected order to '+self.c.mode.upper())
                self.decision(symbol,signal)
                self.db.set('last_signal:'+symbol,key)
                trade=self.executor.enter(symbol,plan)
                if trade and trade['status']=='CLOSED':
                    signal.update(side='WAIT',entry_state='CLOSED_ON_PROTECTION',reason='Protective exit filled during setup; flat state and fills confirmed',
                                  trade_id=trade['id'],entry_order_id=trade.get('entry_order_id'))
                elif trade:
                    signal.update(entry_state='OPEN',reason='Exchange fill and protective orders confirmed' if self.executor.real else 'Simulated position opened',
                                  trade_id=trade['id'],entry_order_id=trade.get('entry_order_id'))
                else:
                    signal.update(side='WAIT',entry_state='BLOCKED',reason='Entry rejected by execution state guard')
                self.decision(symbol,signal)
            except RiskRejected as rejection:
                signal.update(side='WAIT',entry_state='BLOCKED_RISK',reason=str(rejection))
                self.decision(symbol,signal)
        self.publish('STOPPED' if self.db.get('halt') or self.db.get('entry_stopped') else 'RUNNING')

    def publish(self, state):
        if state=='HALTED':state='STOPPED'
        self.db.set('status',dict(state=state,mode=self.c.mode,updated=time.time(),
                                 halt_reason=self.db.get('halt'),pairs=len(self.data.symbols),
                                 stop_reason=self.db.get('halt') or ('Stopped by user; positions remain protected' if self.db.get('entry_stopped') else None),
                                 pause_reason=self.db.get('data_pause') if state=='WAITING_DATA' else None,
                                 read_retry_count=getattr(self.ex,'read_retries',0),
                                 entry_profile='aggressive_today' if self.c!=self.base_c else 'selective' if self.c.selective_entries else 'basic',
                                 profile_expires_at=self.base_c.aggressive_until or None,
                                 build=self.fingerprint[:12],simulation=self.c.mode=='demo',interval=self.c.interval))

    def fail(self, e):
        reason=str(e) if isinstance(e,ExchangeError) else type(e).__name__
        self.risk.halt('Engine failure: '+reason)
        # Preserve exchange-held stops when network access is unavailable.
        if not self.db.get('emergency_attempted'):
            self.db.set('emergency_attempted',True)
            self.executor.emergency()
        self.publish('HALTED')
