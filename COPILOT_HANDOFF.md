# Continuing Helios with GitHub Copilot

## What is ready

This folder is prepared as a source repository. Git ignores credentials, SQLite state, logs and local Python environments. The committed live configuration has `live_enabled: false`; the current work should remain on Binance USD-M testnet.

## Open it in VS Code

1. Open this `helios-bot` folder in VS Code.
2. Install the official **GitHub Copilot** and **GitHub Copilot Chat** extensions, then sign in to GitHub in VS Code.
3. In the Source Control panel, use **Publish to GitHub** and select a **private repository**. Do not add `.env` or `state/` if VS Code shows them.
4. Open Copilot Chat and begin with the starter prompt below.

## Start locally

Create `.env` from `.env.example` and enter only Binance **testnet** credentials locally. Then run:

```sh
python3 -m pip install -r requirements.txt
python3 -m unittest discover -s tests -q
python3 -m helios start --config config.testnet.json
```

Open `http://127.0.0.1:8765` for the local dashboard. Use `python3 -m helios stop --config config.testnet.json` to stop new entries while leaving exchange protection in place.

## Current project state

- Runtime: testnet-only configuration with a $500 allocated balance.
- Entries: 1-minute closed-candle TRAMA/trendline signals with 5-minute and 15-minute closed-candle confirmation, selective entry filters, VWAP/MACD quality confirmation, cooldowns and spread/funding checks.
- Risk: 1% planned risk ceiling, adaptive ATR/structure stops and cost-adjusted targets, max 2x allocated-equity notional, adaptive leverage up to 30x when exchange/risk constraints permit, 3% aggregate stop-risk ceiling and 10% peak drawdown breaker.
- The current strategy has not established a positive edge. Recent testnet history is insufficient to claim a win rate. Treat strategy modifications as testnet experiments with documented validation.

See `CALCULATOR.md`, `TIMEFRAMES.md`, `STRATEGIES.md`, and `VERIFICATION.md` for details.

## Copilot starter prompt

```text
Read .github/copilot-instructions.md and COPILOT_HANDOFF.md first. This is Helios, a Binance USD-M futures research bot. Keep all work testnet-only. Do not enable live mode, do not modify or delete state files, and do not weaken protective orders, risk limits, or reconciliation to increase trade frequency. Before changing any strategy, inspect current tests and add focused tests. Run the full unittest suite and compileall after edits. First task: review the current entry-rejection telemetry and propose a read-only, out-of-sample evaluation plan before changing runtime parameters.
```
