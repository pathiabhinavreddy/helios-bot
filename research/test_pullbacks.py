"""Test a closed-candle Bollinger Band reclaim on Binance testnet history."""
import argparse
from dataclasses import replace
import json

from helios.config import Config
from research.compare_entries import utc
from research.learn_entries import read_history
from research.tune_exits import load_samples, score


def reclaim(bars, metrics, index):
    """Fade a band break only after a closed candle reenters the band."""
    previous = metrics[index - 1]
    close = bars[index]['close']
    if previous['price'] < previous['bb_lower'] < close < previous['bb_upper']:
        return (1,)
    if previous['price'] > previous['bb_upper'] > close > previous['bb_lower']:
        return (-1,)
    return ()


def run(config, train_db, test_db):
    if config.mode != 'testnet' or config.interval != '1m' or config.exit_policy != 'fixed_price':
        raise ValueError('Requires a fixed-price 1m testnet configuration')
    older, ticks = read_history(train_db)
    later, _ = read_history(test_db)
    train_end = max(rows[-1]['ts'] for rows in older.values())
    test_start = min(rows[0]['ts'] for rows in later.values())
    if test_start <= train_end:
        raise ValueError('Evaluation must start after training ends')

    training = load_samples(older, ticks, config, signals=reclaim)
    if not training:
        raise ValueError('No complete training samples')
    candidates = [config, replace(config, stop_loss_fraction=.0025, take_profit_fraction=.0045)]
    results = [(settings, score(training, settings)) for settings in candidates]
    selected, training_score = max(results, key=lambda result: result[1]['net_bps_per_signal'])

    pullbacks = load_samples(later, ticks, config, signals=reclaim)
    breakouts = load_samples(later, ticks, config)
    if not pullbacks or not breakouts:
        raise ValueError('Both strategies need complete evaluation samples')
    baseline = score(breakouts, config)
    alternative = score(pullbacks, selected)
    stress = score(pullbacks, replace(selected, slippage_bps=min(100, config.slippage_bps + 5)))
    return {
        'train_through_utc': utc(train_end),
        'evaluation_from_utc': utc(test_start),
        'evaluation_through_utc': utc(max(rows[-1]['ts'] for rows in later.values())),
        'selected_stop_fraction': selected.stop_loss_fraction,
        'selected_target_fraction': selected.take_profit_fraction,
        'training': [
            dict(stop=settings.stop_loss_fraction, target=settings.take_profit_fraction, **result)
            for settings, result in results
        ],
        'evaluation': {'core_breakout': baseline, 'bollinger_reclaim': alternative,
                       'reclaim_extra_5_bps_slippage_per_side': stress},
        'qualified': (
            training_score['trades'] >= 100 and training_score['net_bps_per_trade'] > 0
            and alternative['trades'] >= 100 and baseline['trades'] >= 100
            and alternative['win_rate'] > baseline['win_rate']
            and alternative['net_bps_per_trade'] > max(0, baseline['net_bps_per_trade'])
            and stress['net_bps_per_signal'] > 0
        ),
        'budget': {
            'allocation_usdt': config.starting_capital,
            'risk_ceiling_usdt_at_start': config.starting_capital * config.risk_fraction,
            'portfolio_risk_ceiling_usdt_at_start': (
                config.starting_capital * config.max_portfolio_risk_fraction
            ),
            'per_trade_notional_ceiling_usdt_at_start': (
                config.starting_capital * config.max_notional_fraction
            ),
        },
        'limitations': [
            'Independent signals before spread, cooldown, and portfolio checks.',
            'Mark candles determine triggers. Contract fills are estimated.',
            'Replay closes remaining trades after 60 minutes. Funding is omitted.',
            'The later window was used in previous experiments. Fresh forward data is needed.',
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
