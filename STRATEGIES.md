# Technical futures strategies

Implemented from the user-supplied crypto strategy overview and [QuantInsti: Cryptocurrency Trading Strategy](https://blog.quantinsti.com/cryptocurrencies-data-strategy/). These are explicit engineering interpretations of prose descriptions, not a reproduction of unpublished source code or performance claims. News-event trading and spot DCA are excluded as requested.

| `strategy_mode` | Entry rule |
| --- | --- |
| `trama` | Existing TRAMA99 direction plus confirmed trendline breakout. Current active mode. |
| `volume_breakout` | Latest close-to-close return must exceed the population standard deviation of the preceding 30 returns in absolute value. Volume above the preceding 30-bar mean follows the move; volume below it fades the move. Equal volume, zero variance or zero average volume waits. |
| `ma_cross` | EMA20 crosses EMA50 upward for long, downward for short. |
| `price_cross` | Close crosses EMA20 upward for long, downward for short. |
| `rsi_reentry` | RSI14 crosses back above 30 for long, below 70 for short. Merely remaining oversold/overbought does not trigger entries. |
| `trend_scalp` | EMA9 crosses EMA21 upward with price above session VWAP for long; downward below VWAP for short. |

Signals use closed candles only. The new modes require at least 100 candles. Historical windows for the volume rule exclude the signal candle. EMA periods, RSI thresholds and scalping confirmation are chosen implementation settings where the supplied description does not prescribe them.

## Selection and existing filters

Choose one mode through `strategy_mode` in a configuration. Modes are alternatives, not a voting system. `selective_entries: true` additionally applies the existing TRAMA-oriented 5m trend, volume, momentum, trendline clearance and candle-body checks to every mode. These can reject reversal signals, especially RSI reentry and low-volume fades. Set `selective_entries: false` in an isolated paper/research configuration to evaluate each rule on its own. This does not disable exchange protection, exposure limits, spread checks, cooldowns or other execution/risk gates.

Do not run a second engine against the same account. Changing a deployed configuration requires stopping entries, reconciling account exposure and migrating its validation fingerprint/history using the existing deployment procedure; changing strategy fields and reusing an old database directly will trigger the configuration guard.

## Exits and validation

All modes use Helios's existing execution and exit policy. Current testnet settings retain a $500 allocation, a 0.35% favorable take-profit, a 0.25% adverse stop, adaptive leverage and a 1% planned account-risk ceiling. QuantInsti's hold-until-opposite-signal behavior is not reproduced: Helios retains fixed protective exits and prevents same-symbol stacking. Signals need not alternate after a trade closes.

252 automated tests pass, including mode routing, invalid-mode rejection, volume-window isolation, warmup/flat data and RSI crossing behavior. This verifies implementation behavior, not a profitable edge. The five new modes have not yet received comparative out-of-sample performance validation or been activated for testnet entries. The running strategy remains TRAMA.
