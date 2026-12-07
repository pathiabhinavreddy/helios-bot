from decimal import Decimal, ROUND_FLOOR, ROUND_CEILING
from datetime import datetime, timezone
import math

class RiskRejected(ValueError):
    def __init__(self,message,shutdown=False):
        super().__init__(message)
        self.shutdown=shutdown

def grid(value, step, up=False):
    v, s = Decimal(str(value)), Decimal(str(step))
    return float((v/s).to_integral_value(rounding=ROUND_CEILING if up else ROUND_FLOOR)*s)

def number(value):
    return format(Decimal(str(value)), 'f')

def fixed_levels(entry,side,tick,tp,sl):
    price=Decimal(str(entry));long=side=='BUY'
    target=grid(price*(1+Decimal(str(tp)) if long else 1-Decimal(str(tp))),tick,up=not long)
    stop=grid(price*(1-Decimal(str(sl)) if long else 1+Decimal(str(sl))),tick,up=long)
    if not (0<stop<entry<target if long else 0<target<entry<stop):
        raise RiskRejected('Exchange tick cannot represent fixed TP/SL distances')
    return stop,target

class Risk:
    def __init__(self, config, store):
        self.c, self.db = config, store

    def check_equity(self, equity, now=None):
        if not math.isfinite(equity) or equity <= 0:
            self.halt('Nonpositive or invalid allocated equity')
            return False
        day = (now or datetime.now(timezone.utc)).strftime('%Y-%m-%d')
        r = self.db.get('risk', {})
        if r.get('day') != day:
            r.update(day=day, day_start=equity)
        r['peak'] = max(equity, r.get('peak', equity))
        r['equity'] = equity
        r['daily_pnl'] = equity-r['day_start']
        r['daily_loss_limit'] = r['day_start']*self.c.daily_loss_fraction if self.c.daily_loss_fraction else None
        r['daily_loss_enabled'] = self.c.daily_loss_fraction>0
        r['risk_budget'] = self.c.risk_usdt if self.c.risk_usdt > 0 else equity*self.c.risk_fraction
        self.db.set('risk', r)
        if self.c.daily_loss_fraction and equity <= r['day_start']*(1-self.c.daily_loss_fraction)+1e-9:
            self.halt('Daily equity loss limit reached (UTC, includes unrealized P&L)')
        if equity <= r['peak']*(1-self.c.max_drawdown_fraction)+1e-9:
            self.halt('Peak equity drawdown limit reached')
        return not self.db.get('halt')

    def halt(self, reason):
        if not self.db.get('halt'):
            self.db.event('CRITICAL', reason)
            self.db.set('halt', reason)

    def market_check(self, signal, market):
        if market.get('stale'):raise RiskRejected('Stale execution-market quote; waiting for fresh data')
        p = signal['price']
        values = [p, signal['atr'], signal['bar_move'], market['mark'], market['spread_bps'], market['funding']]
        if not all(math.isfinite(v) for v in values) or min(p, market['mark'])<=0:
            raise RiskRejected('Invalid market data',shutdown=True)
        if signal['atr']/p > self.c.max_atr_fraction or signal['bar_move'] > self.c.max_bar_move:
            raise RiskRejected('Dangerous volatility',shutdown=True)
        if abs(market['funding']) > self.c.max_funding_fraction:
            raise RiskRejected('Extreme funding',shutdown=True)
        if abs(market['mark']/p-1) > .02:
            raise RiskRejected('Mark price dislocated from closed candle',shutdown=True)
        # Entry liquidity filter must not hide a more severe simultaneous hazard.
        if self.c.spread_filter_enabled and market['spread_bps'] > self.c.max_spread_bps:
            raise RiskRejected('Spread too wide')

    def plan(self, signal, market, rules, equity, available):
        if self.db.get('halt'):raise RiskRejected('Circuit breaker is latched')
        self.market_check(signal,market)
        if self.c.adaptive_calculator:
            from .trade_calculator import calculate
            return calculate(self,signal,market,rules,equity,available)
        if self.c.exit_policy=='fixed_price':return self.fixed_plan(signal,market,rules,equity,available)
        long=signal['side']=='BUY';entry=market['ask'] if long else market['bid']
        allowance=entry*(2*self.c.fee_rate+2*self.c.slippage_bps/10000)
        budget=self.c.risk_usdt if self.c.risk_usdt > 0 else equity*self.c.risk_fraction
        context=signal.get('chart_context',{})
        supports=[v for v in context.get('supports',[]) if math.isfinite(v) and v<entry]
        resistances=[v for v in context.get('resistances',[]) if math.isfinite(v) and v>entry]
        base_distance=max(1.5*signal['atr'],entry*.004)
        if long and supports:base_distance=max(base_distance,entry-max(supports)+.25*signal['atr'])
        if not long and resistances:base_distance=max(base_distance,min(resistances)-entry+.25*signal['atr'])
        preferred=min(self.c.leverage,int(market.get('leverage',self.c.leverage)))
        maintenance=float(market.get('maintenance_margin_rate',.025))
        if not 0<=maintenance<.25:raise RiskRejected('Invalid maintenance-margin bracket')
        def select_leverage(distance):
            # Bound estimated stop loss as a share of isolated initial margin.
            # ATR/last-bar shocks can lower leverage further without altering size.
            shock=max(distance/entry,3*signal['atr']/entry,signal['bar_move'])+allowance/entry
            risk_cap=math.floor(self.c.leverage_margin_risk_fraction/shock+1e-10)
            if risk_cap<1:raise RiskRejected('Stop/volatility stress exceeds adaptive leverage budget even at 1x')
            liquidation_cap=max(1,math.floor(1/(distance/entry+maintenance+self.c.liquidation_buffer_fraction+1e-12)))
            return min(preferred,risk_cap,liquidation_cap)
        leverage=preferred;distance=base_distance
        for _ in range(8):
            leverage=select_leverage(distance)
            raw_cap=min(equity*self.c.max_notional_fraction,available*.9*leverage,
                        float(rules['max_qty'])*entry,float(market.get('max_symbol_notional',float('inf'))))
            funded_cap=raw_cap/(1+self.c.slippage_bps/10000)
            if funded_cap<=0:raise RiskRejected('Insufficient allocated margin')
            funding_floor=max(0,budget/(funded_cap/entry)-allowance)
            if funding_floor>max(base_distance,entry*.02):raise RiskRejected('Position/margin cap cannot fund 1% risk with a reasonable stop')
            distance=max(base_distance,funding_floor)
            if select_leverage(distance)!=leverage:continue
            if distance/entry+maintenance+self.c.liquidation_buffer_fraction<1/leverage:break
        else:raise RiskRejected('Cannot place stop safely ahead of estimated liquidation')
        stop=grid(entry-distance if long else entry+distance,rules['tick'],up=not long)
        distance=abs(entry-stop)
        # Rounding the stop outwards can cross an integer leverage boundary.
        leverage=min(leverage,select_leverage(distance))
        if distance/entry+maintenance+self.c.liquidation_buffer_fraction>=1/leverage:
            raise RiskRejected('Rounded stop too near estimated liquidation')
        # Minimum reward/risk includes the configured estimated trading costs.
        minimum_profit_distance=self.c.reward_ratio*(distance+allowance)+allowance
        maximum_profit_distance=self.c.max_reward_ratio*(distance+allowance)+allowance
        target_levels=resistances if long else supports
        candidates=[]
        for level in target_levels:
            delta=(level-entry) if long else (entry-level)
            if minimum_profit_distance<=delta<=maximum_profit_distance:
                candidates.append((grid(level,rules['tick'],up=long),'chart_structure'))
        for ratio in sorted({self.c.reward_ratio,self.c.max_reward_ratio,(self.c.reward_ratio+self.c.max_reward_ratio)/2}):
            delta=ratio*(distance+allowance)+allowance
            level=grid(entry+delta if long else entry-delta,rules['tick'],up=long)
            if level>0:candidates.append((level,'cost_adjusted_projection'))
        candidates=list(dict.fromkeys(candidates))
        target_cap=self.c.max_target_atr*signal['atr'] if self.c.max_target_atr else None
        if target_cap is not None:candidates=[v for v in candidates if abs(v[0]-entry)<=target_cap]
        if not candidates:raise RiskRejected('Minimum 2:1 reward/risk needs a target beyond the volatility cap; skip trade')
        target,origin=min(candidates,key=lambda v:abs(v[0]-entry))
        if min(stop,target)<=0 or distance<=0:raise RiskRejected('Invalid stop or target')
        if not (stop<market['mark']<target if long else target<market['mark']<stop):
            raise RiskRejected('Mark price is outside planned protective triggers')
        qty=min(grid(budget/(distance+allowance),rules['step']),grid(funded_cap/entry,rules['step']))
        notional=qty*entry
        if qty<float(rules['min_qty']) or qty>float(rules['max_qty']) or notional<rules['min_notional']:
            raise RiskRejected('Exchange quantity/notional filter; skip rather than exceed risk')
        if notional>equity*self.c.max_notional_fraction+1e-8 or notional/leverage>available*.9+1e-8:
            raise RiskRejected('Position or available margin limit')
        loss=qty*(distance+allowance)
        if loss>budget+1e-8 or loss<budget*.8:raise RiskRejected('Quantity rounding cannot represent the 1% risk budget closely enough')
        risk_state=self.db.get('risk',{})
        day_start=risk_state.get('day_start',equity)
        daily_headroom=max(0,equity-day_start*(1-self.c.daily_loss_fraction)) if self.c.daily_loss_fraction else float('inf')
        existing=sum(t.get('planned_loss',t.get('budget',0)) for t in self.db.trades(active=True))
        # Include positive floating P&L that can be given back before old stops.
        existing=max(existing,self.db.get('portfolio',{}).get('open_stop_risk',0))
        if existing+loss>min(equity*self.c.max_portfolio_risk_fraction,daily_headroom)+1e-8:
            raise RiskRejected('Open-stop risk would exceed the remaining daily/portfolio loss budget')
        gross=abs(target-entry)/distance
        net=(abs(target-entry)-allowance)/(distance+allowance)
        if net+1e-8<self.c.reward_ratio:raise RiskRejected('Target fails minimum cost-adjusted reward/risk')
        return dict(side=signal['side'],entry=entry,stop=stop,target=target,quantity=qty,budget=budget,
                    planned_loss=loss,allowance=allowance,notional=notional,tick=rules['tick'],
                    max_notional=equity*self.c.max_notional_fraction,reward_ratio=net,gross_reward_ratio=gross,
                    min_reward_ratio=self.c.reward_ratio,rr_basis='net_estimated_costs',
                    target_origin=origin,leverage=leverage,maintenance_margin_rate=maintenance,
                    max_target_distance=target_cap,
                    leverage_policy='adaptive_stop_volatility',leverage_cap=preferred,
                    leverage_reason='Lower of configured/exchange cap, stop/volatility margin-risk cap and liquidation-clearance cap',
                    estimated_margin=notional/leverage,
                    estimated_stop_loss_fraction_of_margin=loss/(notional/leverage),
                    liquidation_buffer_fraction=self.c.liquidation_buffer_fraction)

    def fixed_plan(self,signal,market,rules,equity,available):
        entry=market['ask'] if signal['side']=='BUY' else market['bid']
        stop,target=fixed_levels(entry,signal['side'],rules['tick'],self.c.take_profit_fraction,self.c.stop_loss_fraction)
        distance=abs(entry-stop);costs=entry*(2*self.c.fee_rate+2*self.c.slippage_bps/10000)
        preferred=min(self.c.leverage,int(market.get('leverage',self.c.leverage)))
        maintenance=float(market.get('maintenance_margin_rate',.025))
        if not 0<=maintenance<.25:raise RiskRejected('Invalid maintenance-margin bracket')
        shock=max(distance/entry,3*signal['atr']/entry,signal['bar_move'])+costs/entry
        risk_cap=math.floor(self.c.leverage_margin_risk_fraction/shock+1e-10)
        if risk_cap<1:raise RiskRejected('Volatility exceeds adaptive leverage budget at 1x')
        leverage=min(preferred,risk_cap,max(1,math.floor(1/(distance/entry+maintenance+self.c.liquidation_buffer_fraction+1e-12))))
        if distance/entry+maintenance+self.c.liquidation_buffer_fraction>=1/leverage:raise RiskRejected('Fixed stop too near estimated liquidation')
        long=signal['side']=='BUY'
        if not (stop<market['mark']<target if long else target<market['mark']<stop):raise RiskRejected('Mark price outside fixed protection triggers')
        budget=self.c.risk_usdt if self.c.risk_usdt > 0 else equity*self.c.risk_fraction
        cap=min(equity*self.c.max_notional_fraction,available*.9*leverage,float(rules['max_qty'])*entry,float(market.get('max_symbol_notional',float('inf'))))
        funded=cap/(1+self.c.slippage_bps/10000)
        quantity=min(grid(budget/(distance+costs),rules['step']),grid(funded/entry,rules['step']))
        notional=quantity*entry;loss=quantity*(distance+costs)
        if quantity<float(rules['min_qty']) or quantity>float(rules['max_qty']) or notional<rules['min_notional']:raise RiskRejected('Fixed-exit size fails exchange minimum/quantity filters')
        if loss>budget+1e-8 or quantity<=0 or notional/leverage>available*.9+1e-8:raise RiskRejected('Fixed-exit risk or margin ceiling exceeded')
        state=self.db.get('risk',{});day_start=state.get('day_start',equity)
        headroom=max(0,equity-day_start*(1-self.c.daily_loss_fraction)) if self.c.daily_loss_fraction else float('inf')
        existing=max(sum(t.get('planned_loss',t.get('budget',0)) for t in self.db.trades(active=True)),self.db.get('portfolio',{}).get('open_stop_risk',0))
        if existing+loss>min(equity*self.c.max_portfolio_risk_fraction,headroom)+1e-8:raise RiskRejected('Open-stop risk exceeds portfolio/daily risk budget')
        return dict(side=signal['side'],entry=entry,stop=stop,target=target,quantity=quantity,budget=budget,
            planned_loss=loss,allowance=costs,notional=notional,tick=rules['tick'],max_notional=equity*self.c.max_notional_fraction,
            exit_policy='fixed_price',take_profit_fraction=self.c.take_profit_fraction,stop_loss_fraction=self.c.stop_loss_fraction,
            rr_basis='fixed_price_moves',reward_ratio=(abs(target-entry)-costs)/(distance+costs),gross_reward_ratio=abs(target-entry)/distance,
            leverage=leverage,leverage_cap=preferred,leverage_policy='adaptive_stop_volatility',
            leverage_reason='Configured/exchange, volatility/margin risk and liquidation-clearance caps',
            estimated_margin=notional/leverage,estimated_stop_loss_fraction_of_margin=loss/(notional/leverage),
            maintenance_margin_rate=maintenance,liquidation_buffer_fraction=self.c.liquidation_buffer_fraction)
