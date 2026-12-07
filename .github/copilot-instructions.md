# Helios Copilot instructions

Helios is a modular Python Binance USD-M futures research bot. Its active configuration is **testnet only**. Treat any trading or risk-management change as high impact.

## Safety rules

- Do not add API keys, secrets, database files, logs, certificate files, or `state/` content to Git.
- Do not enable `live_enabled` or weaken the live validation gate. Live mode is intentionally disabled in the committed configuration.
- Preserve exchange-held stop-loss and take-profit protection, account reconciliation, position limits, and error-stop behavior. Do not remove guards merely to increase trade frequency.
- Do not make duplicate engine processes for the same account. `helios start` queues a start command when an engine already owns the database.
- New strategy or configuration fields affect the build fingerprint. Use a fresh database after reconciling a real/testnet account; never delete a database to bypass a stop or reset loss counters.

## Current runtime design

- `helios/data.py` and `marketdata.py`: Binance candle/quote collection.
- `strategy.py`, `selectivity.py`, `timeframes.py`, `article_strategies.py`: closed-candle strategy signals and filters.
- `trade_calculator.py` and `risk.py`: ATR/structure sizing, stop/target planning, leverage and portfolio-risk limits.
- `exchange.py` and `execution.py`: Binance transport, entry, exchange protection, reconciliation and manual close.
- `engine.py`, `storage.py`, `server.py`, `static/`: worker lifecycle, SQLite data and the loopback dashboard.

The current testnet profile uses a $500 allocation, 1-minute entry timing, 5-minute and 15-minute confirmation, selective entries, adaptive calculator sizing, and up to 30x leverage subject to Binance brackets and risk checks. These are experimental research settings, not a proven profitable strategy.

## Working conventions

- Work from closed candles only. Never allow incomplete higher-timeframe candles to influence an entry.
- Maintain or add focused unit tests under `tests/` for behavior changes.
- Run `python3 -m unittest discover -s tests -q` and `python3 -m compileall -q helios` before proposing a change.
- Keep the dashboard local to `127.0.0.1`; do not expose it remotely or add external scripts.
- Research tools in `research/` are read-only diagnostics. Label backtests clearly and avoid claims of profitability without enough forward testnet data.
