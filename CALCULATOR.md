# Experimental testnet trade calculator

Enabled for new trades on 17 November 2026. Existing audit history, equity baseline, drawdown peak and loss counters are preserved. Starting allocation remains $500; actual equity determines sizing.

- Stop distance: maximum of 2 ATR, 0.25% of entry and the nearest available support/resistance distance plus 0.25 ATR. Skip when this exceeds 1% of price.
- Target distance: greater of 1.5 times the stop or the distance needed for 1:1 estimated net reward/risk, plus a tick allowance. Fees and slippage use configured assumptions. Skip targets beyond 2% or 12 ATR. Both trigger prices are recalculated from the confirmed fill, using the saved trade-specific fractions; reject fills violating the net reward or volatility constraint.
- Quantity: floor to exchange size step, limited by 1% of allocated equity divided by stop distance plus estimated round-trip costs, 2x-equity notional ceiling, available margin and exchange limits. A wider stop reduces size; it is never widened to spend a risk budget.
- Leverage: up to 30x, reduced by exchange brackets, stop/volatility stress and estimated liquidation clearance. The stress-loss ceiling is 20% of isolated initial margin. Actual leverage may be below 20x. Initial margin equals notional divided by chosen leverage.
- Portfolio safeguards: 3% aggregate planned stop risk, 10% peak drawdown, existing protection checks, spread checks and same-symbol stacking guard remain. Planned loss is not a guarantee of maximum realized loss.
- Entries: existing selective TRAMA rules plus directional session VWAP and MACD histogram confirmation. Portfolio entry spacing is 30 minutes, symbol spacing 60 minutes. No claim that these heuristic filters improve returns.

The expanded calculator profile is blocked in live mode. Records include calculator version, stop basis, ATR, leverage, estimated margin, planned loss, quantity and target/stop prices. Dashboard shows per-trade stops/targets and leverage.

## Validation

257 automated tests pass, including both trade directions, risk sizing, volatility response, exchange leverage caps, available margin, unaffordable targets and live-profile rejection. Dashboard JavaScript syntax checked.

The recent stored-candle diagnostic found four baseline trades (25% winners) and one candidate trade (a loss). This tiny, overlapping, 60-minute-horizon replay is not an independent holdout or a full portfolio simulation. It excludes funding, actual mark-price triggers and order execution. See `../../outputs/helios-calculator-replay.json` and `research/check_calculator.py`. The candidate has no demonstrated win-rate improvement; deployment is a forward test using demo funds only.

## Research sources

[Fidelity ATR guide](https://www.fidelity.com/learning-center/trading-investing/technical-analysis/technical-indicator-guide/atr) explains volatility-adjusted stops. [Binance USD-M leverage and margin](https://www.binance.com/es/support/faq/detail/360033162192) describes notional tiers and maintenance margin. These explain mechanisms, not validated Helios parameter choices or expected performance. The numeric settings above are engineering hypotheses for testnet evaluation.
