"""Learn a take-or-skip policy from historical Helios signals, without exchange access."""

import argparse
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3
from statistics import mean

from helios.config import Config
from helios.indicators import features
from helios.luxalgo import adaptive_series
from helios.selectivity import entry_checks
from research.compare_entries import HORIZON, contiguous_runs, summarize, trade_outcome, utc


WARMUP = 500
MIN_SUPPORT = 20
PRIOR_COUNT = 10


@dataclass(frozen=True)
class Opportunity:
    state: tuple[bool, bool, bool]
    selective: bool
    outcome: tuple[float, str]


def read_history(database):
    bars = defaultdict(list)
    ticks = {}
    uri = Path(database).resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute('BEGIN')
        for symbol, raw in db.execute('SELECT symbol,data FROM candles ORDER BY symbol,ts'):
            bars[symbol].append(json.loads(raw))
        for symbol, raw in db.execute("SELECT symbol,data FROM trades WHERE mode='testnet' ORDER BY opened"):
            tick = json.loads(raw).get('tick')
            if tick:
                ticks[symbol] = tick
    if not bars:
        raise ValueError(f'No recorded candles in {database}')
    return bars, ticks


def opportunities(bars, ticks, config):
    for symbol, rows in sorted(bars.items()):
        for run in contiguous_runs(rows):
            if len(run) < WARMUP + HORIZON:
                continue
            indicators = adaptive_series(run, config.trama_length, config.trend_length,
                                         config.trend_slope_mult, config.trend_slope_method)
            metrics = features(run)
            for i in range(WARMUP - 1, len(run) - HORIZON):
                indicator, metric = indicators[i], metrics[i]
                up, down = indicator['upper_break'], indicator['lower_break']
                if up == down or not indicator['trama_ready']:
                    continue
                side, direction = ('BUY', 1) if up else ('SELL', -1)
                price = metric['price']
                if direction * (price - indicator['trama']) <= 0:
                    continue
                atr_ratio = metric['atr'] / price
                if atr_ratio > config.max_atr_fraction or metric['bar_move'] > config.max_bar_move:
                    continue
                outcome = trade_outcome(run, i, side, config, ticks.get(symbol))
                if outcome is None:
                    continue
                window = run[max(0, i + 1 - config.history_bars):i + 1]
                selective = entry_checks(window, side, metric, indicator, config)['passed']
                state = (atr_ratio <= config.stop_loss_fraction,
                         direction * metric['macd_hist'] > 0,
                         direction * (price - metric['vwap']) > 0)
                yield Opportunity(state, selective, outcome)


def train(samples):
    """Estimate take-action value by state. The skip-action reward is zero."""
    if not samples:
        raise ValueError('No complete training opportunities')
    prior = mean(sample.outcome[0] for sample in samples)
    grouped = defaultdict(list)
    for sample in samples:
        grouped[sample.state].append(sample.outcome[0])
    return {
        state: (len(rewards), (sum(rewards) + PRIOR_COUNT * prior) /
                (len(rewards) + PRIOR_COUNT))
        for state, rewards in grouped.items()
    }


def should_take(policy, state):
    count, value = policy.get(state, (0, 0.0))
    return count >= MIN_SUPPORT and value > 0


def evaluate(samples, take):
    outcomes = [sample.outcome for sample in samples if take(sample)]
    report = summarize(outcomes)
    report['signals_skipped'] = len(samples) - len(outcomes)
    report['mean_net_bps_per_signal'] = 10_000 * sum(value for value, _ in outcomes) / len(samples)
    report['win_rate_pct'] = 100 * report['net_winners'] / len(outcomes) if outcomes else None
    return report


def run(config, train_db, test_db):
    if config.mode != 'testnet' or config.interval != '1m' or config.exit_policy != 'fixed_price':
        raise ValueError('Requires a 1m testnet config with fixed-price exits')
    older, ticks = read_history(train_db)
    later, _ = read_history(test_db)
    train_end = max(rows[-1]['ts'] for rows in older.values())
    test_start = min(rows[0]['ts'] for rows in later.values())
    if test_start <= train_end:
        raise ValueError('Evaluation candles must all be later than training candles')
    training = list(opportunities(older, ticks, config))
    policy = train(training)
    evaluation = list(opportunities(later, ticks, config))
    if not evaluation:
        raise ValueError('No complete evaluation opportunities')
    return {
        'method': 'Offline contextual bandit with simulated take rewards and zero skip reward',
        'training_candles_through_utc': utc(train_end),
        'evaluation_candles_from_utc': utc(test_start),
        'evaluation_candles_through_utc': utc(max(rows[-1]['ts'] for rows in later.values())),
        'training_signals': len(training),
        'evaluation_signals': len(evaluation),
        'assumptions': {
            'fee_bps_per_side': config.fee_rate * 10_000,
            'slippage_bps_per_side': config.slippage_bps,
            'take_profit_fraction': config.take_profit_fraction,
            'stop_loss_fraction': config.stop_loss_fraction,
            'warmup_candles': WARMUP,
            'max_hold_minutes': HORIZON,
            'minimum_training_signals_per_state': MIN_SUPPORT,
            'symbols_without_training_tick': sorted((older.keys() | later.keys()) - ticks.keys()),
        },
        'learned_states': [
            {'atr_at_or_below_stop': state[0], 'macd_confirms': state[1],
             'vwap_confirms': state[2], 'training_signals': count,
             'estimated_take_bps': round(value * 10_000, 3), 'take': should_take(policy, state)}
            for state, (count, value) in sorted(policy.items())
        ],
        'evaluation': {
            'learned': evaluate(evaluation, lambda sample: should_take(policy, sample.state)),
            'core_breakout': evaluate(evaluation, lambda sample: True),
            'selective_filter': evaluate(evaluation, lambda sample: sample.selective),
            'skip_all': evaluate(evaluation, lambda sample: False),
        },
        'limitations': [
            'Each signal is evaluated independently. This is not portfolio P&L.',
            'Contract candles approximate mark-price exits and fills. Order book spread and funding are absent.',
            'The 60-minute research exit and indicator warmup differ from engine execution.',
            'The selective baseline applies signal filters only, without execution checks or cooldowns.',
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('--train-db', required=True)
    parser.add_argument('--test-db', required=True)
    args = parser.parse_args()
    try:
        report = run(Config.load(args.config), args.train_db, args.test_db)
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
