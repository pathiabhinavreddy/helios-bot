"""Audit price-increment distortion against recorded fixed-exit fills."""
import argparse
import json
from pathlib import Path
import sqlite3


def audit(database):
    with sqlite3.connect(Path(database).resolve().as_uri() + '?mode=ro', uri=True) as db:
        trades = [json.loads(row[0]) for row in db.execute('SELECT data FROM trades')]
    trades = [trade for trade in trades if trade.get('audit_verified') and
              trade.get('status') == 'CLOSED' and trade.get('exit_policy') == 'fixed_price']
    results = []
    for threshold in (1, .5, .25, .1):
        kept = [trade for trade in trades if float(trade['tick']) /
                (trade['entry'] * trade['stop_loss_fraction']) <= threshold]
        results.append({
            'max_tick_as_fraction_of_intended_stop': threshold,
            'closed_trades': len(kept),
            'wins_after_fees': sum(trade['pnl'] > 0 for trade in kept),
            'win_rate_pct': 100 * sum(trade['pnl'] > 0 for trade in kept) / len(kept) if kept else None,
            'net_usdt_excluding_funding': sum(trade['pnl'] for trade in kept),
        })
    return {
        'database': database,
        'threshold_comparison': results,
        'stop_distortion': [
            {'symbol': trade['symbol'], 'intended_stop_pct': trade['stop_loss_fraction'] * 100,
             'actual_stop_pct': abs(trade['entry'] - trade['stop']) / trade['entry'] * 100,
             'pnl_usdt': trade['pnl']}
            for trade in trades
            if abs(trade['entry'] - trade['stop']) <
               .75 * trade['entry'] * trade['stop_loss_fraction']
        ],
        'limitations': [
            'Retrospective subset of executed trades using actual fill prices.',
            'Excluding trades would change subsequent portfolio capacity and opportunities.',
            'Thresholds are exploratory. Results do not establish a future win rate.',
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('databases', nargs='+')
    args = parser.parse_args()
    print(json.dumps([audit(database) for database in args.databases], indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
