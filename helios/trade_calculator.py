"""Deterministic per-trade volatility sizing; no claimed win probability."""
from dataclasses import replace
import math
from .risk import Risk, RiskRejected


def calculate(risk, signal, market, rules, equity, available):
    c = risk.c
    long = signal['side'] == 'BUY'
    entry = market['ask'] if long else market['bid']
    atr = signal['atr']
    if not math.isfinite(atr) or atr <= 0:
        raise RiskRejected('Calculator requires positive ATR')
    # Place the stop beyond nearby structure, never stretch it to spend a budget.
    distance = max(2 * atr, entry * .0025)
    levels = signal.get('chart_context', {}).get('supports' if long else 'resistances', [])
    levels = [v for v in levels if math.isfinite(v) and (0 < v < entry if long else v > entry)]
    if levels:
        nearest = max(levels) if long else min(levels)
        distance = max(distance, abs(entry - nearest) + .25 * atr)
    stop_fraction = distance / entry
    if stop_fraction > .01:
        raise RiskRejected('Calculator stop exceeds 1% price distance; skip setup')
    costs = 2 * c.fee_rate + 2 * c.slippage_bps / 10000
    # At least 1:1 net of configured costs, with one tick of rounding allowance.
    target_fraction = max(1.5 * stop_fraction, stop_fraction + 2 * costs) + float(rules['tick']) / entry
    if target_fraction > .02 or target_fraction * entry > 12 * atr:
        raise RiskRejected('Cost-adjusted target exceeds 2% or 12 ATR; skip setup')
    settings = replace(c, exit_policy='fixed_price',
                       stop_loss_fraction=stop_fraction, take_profit_fraction=target_fraction)
    plan = Risk(settings, risk.db).fixed_plan(signal, market, rules, equity, available)
    if plan['reward_ratio'] < 1 - 1e-8:
        raise RiskRejected('Rounded calculator target fails 1:1 estimated net reward/risk')
    plan.update(calculator='atr_structure_v1', calculator_atr=atr,
                calculator_stop_basis='max(2 ATR, 0.25%, nearest structure + 0.25 ATR)',
                calculator_min_net_rr=1.0, calculator_max_target_fraction=.02,
                calculator_max_target_atr=12,
                calculator_note='Heuristic risk sizing, not a win-probability forecast')
    return plan
