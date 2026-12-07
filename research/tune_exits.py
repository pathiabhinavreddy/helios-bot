"""Compare fixed exits using Binance testnet mark candles and contract candles."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from statistics import mean
from urllib.parse import urlencode
from urllib.request import urlopen

from helios.config import Config
from helios.indicators import features
from helios.luxalgo import adaptive_series
from helios.risk import RiskRejected, fixed_levels
from research.compare_entries import HORIZON, MINUTE, contiguous_runs, utc
from research.learn_entries import WARMUP, read_history


def mark_candles(symbol, rows):
    marks = {}
    end = rows[-1]['ts']
    start = rows[0]['ts']
    while start <= end:
        query = urlencode(dict(symbol=symbol, interval='1m', startTime=start,
                               endTime=end, limit=1500))
        with urlopen('https://demo-fapi.binance.com/fapi/v1/markPriceKlines?' + query,
                     timeout=15) as response:
            page = json.load(response)
        if not page:
            break
        for ts, op, hi, lo, cl, *_ in page:
            marks[ts] = tuple(map(float, (op, hi, lo, cl)))
        start = page[-1][0] + MINUTE
    return marks


def load_samples(bars, ticks, config, signals=None):
    samples = []
    # Use only instruments with tick metadata from the training ledger.
    symbols = sorted(bars.keys() & ticks.keys())
    with ThreadPoolExecutor(max_workers=6) as pool:
        pending = {symbol: pool.submit(mark_candles, symbol, bars[symbol])
                   for symbol in symbols}
        for symbol in symbols:
            marks = pending[symbol].result()
            for run in contiguous_runs(bars[symbol]):
                if len(run) < WARMUP + HORIZON:
                    continue
                series = adaptive_series(run, config.trama_length, config.trend_length,
                                         config.trend_slope_mult, config.trend_slope_method)
                metrics = features(run)
                for i in range(WARMUP - 1, len(run) - HORIZON):
                    indicator, metric = series[i], metrics[i]
                    up, down = indicator['upper_break'], indicator['lower_break']
                    price = metric['price']
                    if (metric['atr'] / price > config.max_atr_fraction or
                            metric['bar_move'] > config.max_bar_move):
                        continue
                    if signals is None:
                        if up == down or not indicator['trama_ready']:
                            continue
                        direction = 1 if up else -1
                        if direction * (price - indicator['trama']) <= 0:
                            continue
                        entries = (direction,)
                    else:
                        entries = signals(run, metrics, i)
                    if not entries:
                        continue
                    future = run[i+1:i+1+HORIZON]
                    if all(bar['ts'] in marks for bar in future):
                        samples.append((entries[0], ticks[symbol],
                                        [(bar, marks[bar['ts']]) for bar in future]))
    return samples


def replay(sample, config):
    direction, tick, future = sample
    slip = config.slippage_bps / 10_000
    entry = future[0][0]['open'] * (1 + direction * slip)
    try:
        stop, target = fixed_levels(entry, 'BUY' if direction == 1 else 'SELL',
                                    tick, config.take_profit_fraction, config.stop_loss_fraction)
    except RiskRejected:
        return None
    initial_mark = future[0][1][0]
    if not min(stop, target) < initial_mark < max(stop, target):
        return None
    exit_price = future[-1][0]['close']
    for bar, (mark_open, mark_high, mark_low, _) in future:
        if direction * (mark_open - stop) <= 0 or direction * (mark_open - target) >= 0:
            exit_price = bar['open']
            break
        adverse, favorable = (mark_low, mark_high) if direction == 1 else (mark_high, mark_low)
        if direction * (adverse - stop) <= 0:
            level = stop
        elif direction * (favorable - target) >= 0:
            level = target
        else:
            continue
        # Estimate intrabar contract fill using the opening contract/mark basis.
        exit_price = level * bar['open'] / mark_open
        break
    exit_price *= 1 - direction * slip
    return 10_000 * (direction * (exit_price - entry) -
                     config.fee_rate * (entry + exit_price)) / entry


def score(samples, config):
    returns = [result for sample in samples if (result := replay(sample, config)) is not None]
    return dict(trades=len(returns), skipped=len(samples)-len(returns),
                win_rate=sum(r > 0 for r in returns) / len(returns) if returns else None,
                net_bps_per_trade=mean(returns) if returns else None,
                net_bps_per_signal=sum(returns) / len(samples))


def run(config, train_db, test_db):
    if config.mode != 'testnet' or config.interval != '1m' or config.exit_policy != 'fixed_price':
        raise ValueError('Requires a fixed-price 1m testnet configuration')
    training, ticks = read_history(train_db)
    evaluation, _ = read_history(test_db)
    train_end = max(rows[-1]['ts'] for rows in training.values())
    test_start = min(rows[0]['ts'] for rows in evaluation.values())
    if train_end >= test_start:
        raise ValueError('Training and evaluation candles must be disjoint and chronological')
    train = load_samples(training, ticks, config)
    test = load_samples(evaluation, ticks, config)
    if not train or not test:
        raise ValueError('Both windows require complete contract and mark candles')
    candidates = [(config.stop_loss_fraction, config.take_profit_fraction)]
    candidates += [(stop, target) for stop in (.00175, .002, .0025)
                   for target in (.0035, .0045, .0055)]
    trials = []
    for stop, target in candidates:
        settings = replace(config, stop_loss_fraction=stop, take_profit_fraction=target)
        trials.append((settings, score(train, settings)))
    # Select before looking at evaluation returns. Require a material sample.
    eligible = [trial for trial in trials[1:] if trial[1]['trades'] >= 100]
    if not eligible:
        raise ValueError('Fewer than 100 executable training samples per alternative')
    candidate, training_score = max(eligible, key=lambda trial: trial[1]['net_bps_per_signal'])
    baseline = score(test, config)
    selected = score(test, candidate)
    stress = score(test, replace(candidate, slippage_bps=min(100, config.slippage_bps + 5)))
    qualifies = (training_score['net_bps_per_signal'] > 0 and
                 selected['trades'] >= 100 and baseline['trades'] >= 100 and
                 selected['win_rate'] >= baseline['win_rate'] + .03 and
                 selected['net_bps_per_signal'] > max(0, baseline['net_bps_per_signal']) and
                 stress['net_bps_per_signal'] > 0)
    return {
        'train_through_utc': utc(train_end), 'evaluation_from_utc': utc(test_start),
        'evaluation_through_utc': utc(max(rows[-1]['ts'] for rows in evaluation.values())),
        'training_signals': len(train), 'evaluation_signals': len(test),
        'training_grid': [dict(stop=settings.stop_loss_fraction, target=settings.take_profit_fraction,
                               **result) for settings, result in trials],
        'selected_exits': dict(stop=candidate.stop_loss_fraction, target=candidate.take_profit_fraction),
        'evaluation_baseline': baseline, 'evaluation_selected': selected,
        'evaluation_selected_with_extra_5_bps_slippage_per_side': stress,
        'qualifies_for_testnet_trial': qualifies,
        'fee_bps_per_side': config.fee_rate * 10_000,
        'slippage_bps_per_side': config.slippage_bps,
        'limitations': [
            'Replays TRAMA breakouts before selective filters, cooldowns and portfolio constraints.',
            'Uses one-minute mark prices to trigger exits and estimated contract fills.',
            'Same-minute ambiguity is resolved stop first. Funding and historical spread are unavailable.',
            'After 60 minutes the replay closes the position. The engine has no equivalent time exit.',
            'Signals may overlap. Return per signal is a comparison metric, not account P&L.',
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('--train-db', required=True)
    parser.add_argument('--test-db', required=True)
    args = parser.parse_args()
    print(json.dumps(run(Config.load(args.config), args.train_db, args.test_db),
                     indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
