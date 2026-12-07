"""Read-only entry-filter comparison and audited testnet fill review."""
import argparse
from collections import defaultdict
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sqlite3

from helios.config import Config
from helios.indicators import features
from helios.luxalgo import adaptive_series
from helios.risk import fixed_levels, RiskRejected
from helios.selectivity import entry_checks


MINUTE = 60_000
HORIZON = 60
FILTERS = ('trama_breakout', 'selective', 'macd_vwap', 'atr_below_stop')


def utc(milliseconds):
    return datetime.fromtimestamp(milliseconds / 1000, timezone.utc).isoformat()


def contiguous_runs(bars):
    run = []
    for bar in bars:
        if run and bar['ts'] != run[-1]['ts'] + MINUTE:
            yield run
            run = []
        run.append(bar)
    if run:
        yield run


def trade_outcome(bars, signal_index, side, config, tick=None):
    """Enter at next open. Use the stop first if both barriers touch."""
    future = bars[signal_index + 1:signal_index + 1 + HORIZON]
    direction = 1 if side == 'BUY' else -1
    slip = config.slippage_bps / 10_000
    entry = future[0]['open'] * (1 + direction * slip)
    if tick:
        try:
            stop, target = fixed_levels(entry, side, tick, config.take_profit_fraction,
                                        config.stop_loss_fraction)
        except RiskRejected:
            return None
    else:
        stop = entry * (1 - direction * config.stop_loss_fraction)
        target = entry * (1 + direction * config.take_profit_fraction)
    exit_price = future[-1]['close']
    outcome = 'time_exit'
    for bar in future:
        if direction * (bar['open'] - stop) <= 0:
            exit_price, outcome = bar['open'], 'stop'
            break
        if direction * (bar['open'] - target) >= 0:
            exit_price, outcome = target, 'target'
            break
        adverse = bar['low'] if direction == 1 else bar['high']
        favorable = bar['high'] if direction == 1 else bar['low']
        if direction * (adverse - stop) <= 0:
            exit_price, outcome = stop, 'stop'
            break
        if direction * (favorable - target) >= 0:
            exit_price, outcome = target, 'target'
            break
    exit_price *= 1 - direction * slip
    net_return = (direction * (exit_price - entry) -
                  config.fee_rate * (entry + exit_price)) / entry
    return net_return, outcome


def summarize(outcomes):
    n = len(outcomes)
    return {
        'opportunities': n,
        'target_hits': sum(reason == 'target' for _, reason in outcomes),
        'stop_hits': sum(reason == 'stop' for _, reason in outcomes),
        'time_exits': sum(reason == 'time_exit' for _, reason in outcomes),
        'net_winners': sum(result > 0 for result, _ in outcomes),
        'mean_net_bps': round(10_000 * math.fsum(r for r, _ in outcomes) / n, 3) if n else None,
    }


def review_fills(trades):
    audited = [t for t in trades if t.get('status') == 'CLOSED' and
               t.get('audit_verified') is True and t.get('fills')]
    gross = math.fsum(float(f['realizedPnl']) for t in audited for f in t['fills'])
    fees = math.fsum(float(f['commission']) for t in audited for f in t['fills'])
    by_exit_policy = defaultdict(list)
    for trade in audited:
        by_exit_policy[trade.get('exit_policy', 'legacy')].append(trade)
    return {
        'ledger_trades': len(trades),
        'audited_closed': len(audited),
        'excluded': len(trades) - len(audited),
        'net_winners': sum(t['pnl'] > 0 for t in audited),
        'gross_realized_usdt': round(gross, 6),
        'fees_usdt': round(fees, 6),
        'net_realized_usdt': round(gross - fees, 6),
        'net_excludes_funding': True,
        'by_exit_policy': {
            policy: {'trades': len(rows),
                     'net_realized_usdt': round(math.fsum(t['pnl'] for t in rows), 6)}
            for policy, rows in sorted(by_exit_policy.items())
        },
    }


def analyze(config):
    if config.interval != '1m' or config.exit_policy != 'fixed_price':
        raise ValueError('Research comparison requires 1m candles and fixed-price exits')
    uri = Path(config.database).resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute('BEGIN')
        bars = defaultdict(list)
        for symbol, raw in db.execute('SELECT symbol,data FROM candles ORDER BY symbol,ts'):
            bars[symbol].append(json.loads(raw))
        trades = [json.loads(raw) for (raw,) in db.execute(
            'SELECT data FROM trades WHERE mode=? ORDER BY opened', (config.mode,))]
        state = {key: json.loads(raw) for key, raw in db.execute(
            "SELECT key,value FROM state WHERE key IN ('status','risk','portfolio')")}
    timestamps = sorted({bar['ts'] for rows in bars.values() for bar in rows})
    if len(timestamps) < config.history_bars + 2 * HORIZON:
        raise ValueError('Insufficient stored candles for chronological comparison')
    split = timestamps[math.floor(len(timestamps) * .7)]
    # Use available tick metadata and disclose the symbols without a recorded tick.
    ticks = {t['symbol']: t['tick'] for t in trades if t.get('tick')}
    cost_cases = {'configured_slippage': config, 'zero_slippage': replace(config, slippage_bps=0)}
    results = {case: {name: {'earlier': [], 'later': []} for name in FILTERS}
               for case in cost_cases}
    for symbol, rows in sorted(bars.items()):
        for run in contiguous_runs(rows):
            if len(run) < config.history_bars + HORIZON:
                continue
            indicators = adaptive_series(run, config.trama_length, config.trend_length,
                                         config.trend_slope_mult, config.trend_slope_method)
            metrics = features(run)
            for i in range(config.history_bars - 1, len(run) - HORIZON):
                indicator, metric = indicators[i], metrics[i]
                up, down = indicator['upper_break'], indicator['lower_break']
                if up == down:
                    continue
                direction = 1 if up else -1
                price = metric['price']
                if direction * (price - indicator['trama']) <= 0:
                    continue
                if metric['atr'] / price > config.max_atr_fraction or metric['bar_move'] > config.max_bar_move:
                    continue
                # Purge trades whose possible outcome crosses the validation boundary.
                if run[i]['ts'] < split <= run[i + HORIZON]['ts']:
                    continue
                window = 'earlier' if run[i]['ts'] < split else 'later'
                side = 'BUY' if up else 'SELL'
                filters = ['trama_breakout']
                history = run[i + 1 - config.history_bars:i + 1]
                if entry_checks(history, side, metric, indicator, config)['passed']:
                    filters.append('selective')
                if direction * metric['macd_hist'] > 0 and direction * (price - metric['vwap']) > 0:
                    filters.append('macd_vwap')
                if metric['atr'] / price <= config.stop_loss_fraction:
                    filters.append('atr_below_stop')
                for case, assumptions in cost_cases.items():
                    outcome = trade_outcome(run, i, side, assumptions, ticks.get(symbol))
                    if outcome is not None:
                        for name in filters:
                            results[case][name][window].append(outcome)

    return {
        'mode': config.mode,
        'sample': {'symbols': len(bars), 'candles': sum(map(len, bars.values())),
                   'start_utc': utc(timestamps[0]), 'end_utc': utc(timestamps[-1]),
                   'later_window_start_utc': utc(split),
                   'symbols_without_recorded_tick': sorted(bars.keys() - ticks.keys())},
        'assumptions': {'fee_bps_per_side': config.fee_rate * 10_000,
                        'slippage_bps_per_side': config.slippage_bps,
                        'take_profit_pct': config.take_profit_fraction * 100,
                        'stop_loss_pct': config.stop_loss_fraction * 100,
                        'max_hold_minutes': HORIZON},
        'entry_filter_comparison': {
            case: {name: {window: summarize(rows) for window, rows in windows.items()}
                   for name, windows in filters.items()}
            for case, filters in results.items()
        },
        'audited_fills': review_fills(trades),
        'recorded_account': {k: state.get(k) for k in ('status', 'risk', 'portfolio')},
        'limitations': [
            'Independent opportunities may overlap. This is not a portfolio equity simulation.',
            'Uses recorded contract candles as a proxy for mark-price triggers and next-open fills.',
            'No historical order book, funding, exchange minimums, cooldowns or portfolio execution constraints.',
            'Indicator series starts at each contiguous run, so values may differ from rolling engine history.',
            'The 60-minute exit is a research convention. Untouched barriers are not counted as hits.',
            'The short, historically selected symbol universe cannot establish a deployable trading edge.',
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    args = parser.parse_args()
    try:
        report = analyze(Config.load(args.config))
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
