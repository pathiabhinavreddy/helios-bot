# Helios — Binance USD-M testnet trading bot

Helios is looking for developers to help improve its Python engine, browser dashboard, and strategy research. New contributors can work with simulated trades and synthetic data without Binance credentials.

Start with the [contributor guide and starter tasks](CONTRIBUTING.md). To claim a task or suggest one, [open a GitHub issue](https://github.com/pathiabhinavreddy/helios-bot/issues).

## Contributors

- [Abhinav Reddy (@pathiabhinavreddy)](https://github.com/pathiabhinavreddy) — project owner and maintainer.
- [OpenAI Codex](https://openai.com/codex/) — AI development contributor. Helped implement the bot, its tests, and documentation.

**17 November update:** Current testnet uses the experimental [adaptive trade calculator](CALCULATOR.md), up to 30x leverage and 2x-equity notional cap. Per-trade ATR/structure stops and cost-adjusted targets supersede the fixed-exit settings described below. 257 automated tests pass. No win-rate improvement has been established.

The engine autonomously scans 30 crypto perpetual pairs using closed 1m TRAMA/trendline-break signals with selective 5m trend, volume and momentum confirmation. It has a local dashboard, SQLite history, adaptive isolated leverage and exchange-held protective orders. Python 3.11+ on macOS/Linux; stdlib core plus websockets for public display feeds.

**Current exit policy:** fixed underlying-price movements from the actual filled entry. There is no active odds predictor or forecast-based target selection. **252 local tests pass.** Actual new-policy testnet order lifecycle still needs observation; tests do not prove profitability. No real-money live engine has been started.

## Added technical strategy modes

Five selectable strategies are now available alongside TRAMA. See [STRATEGIES.md](STRATEGIES.md) for exact rules, source attribution, selection and filter behavior. The running testnet configuration still selects `trama`; the new modes have not been validated for profitability.

## Fixed TP and SL

| Side | Take profit | Stop loss |
| --- | --- | --- |
| Long | Entry × 1.0035 | Entry × 0.9975 |
| Short | Entry × 0.9965 | Entry × 1.0025 |

TP is **0.35% favorable** and SL **0.25% adverse in the current testnet configuration** movement of the contract price, not account P&L or leveraged ROI. Levels are recalculated after Binance confirms the actual fill. Exchange tick rounding moves both levels toward entry; it never widens the requested stop or stretches the target. Pairs whose tick cannot represent valid levels are skipped. Existing MARK_PRICE trigger basis and closePosition stop-market/take-profit-market protections are retained. Actual exit fills can differ from trigger prices because of liquidity, gaps or outages.

The old minimum 2:1 estimated-net reward gate, ATR/chart target cap and financing-driven stop widening no longer apply to fixed exits. Gross price-distance reward/risk is approximately **1.4:1 before costs**, subject to tick rounding. Fees, slippage and funding change realized results. Under the current assumed 0.05% fee per side and 10bps slippage per side, estimated round-trip costs are 0.30% of notional; a 0.35% target therefore leaves only about 0.05% estimated net price gain. These are configuration assumptions, not a guarantee of actual costs or profit.

## Sizing and leverage

- Planned account risk remains **at most 1%** of current allocated equity, including estimated costs. The current testnet allocation starts at $500 and compounds with account equity changes.
- Each trade remains capped at 100% of allocated equity in notional. Fixed exits are never widened to spend the entire risk budget. This cap can mean substantially less than 1% planned risk is used (about 0.55% with the default cost assumptions and maximum notional).
- Isolated leverage is selected per trade, **1–15x**, using stop/volatility margin risk, exchange maintenance brackets and liquidation clearance. Leverage does not increase the 1% account-risk ceiling. ATR still informs leverage and dangerous-volatility filters, not exit distances.
- No fixed position-count cap across different symbols. Same-symbol stacking remains blocked because closePosition protections cover the merged one-way position.
- Allocated margin and 3% aggregate open-stop-risk reservations limit concurrent exposure. Positive floating P&L giveback is reserved. Surplus demo wallet funds are not extra allocation.
- Daily loss cutoff is disabled in supplied configs. Daily P&L remains recorded. The 10% peak-drawdown breaker, API/protection and dangerous-market safeguards remain active. Larger realized losses are possible despite planned stops.

## Entry policy and temporary profile

TRAMA99 direction plus a first confirmed trendline break (swing14, ATR slope1, no backpainting) is necessary. Complete 5m EMA20/50 trend and slope must agree, volume must confirm, RSI must be balanced, breakout clearance/candle body must be adequate and price must not be overextended. Incomplete or gapped 5m buckets are excluded. These heuristic filters have not established a profitable edge.

Normal settings use 20m portfolio entry spacing, 60m per pair and 30m after a losing exit, 1.2x prior-volume average and 8bps entry spread. Eligibility derives from persisted fill history; rejected/unfilled entries do not start cooldowns. Blocked setups are not queued for stale later entry. All pairs continue scanning and protection checks run about every 5 seconds plus network/processing time.

The previously requested aggressive TESTNET profile expires **4 November 2026 at 00:00 IST**. Until then it allows 1m global spacing and 5m pair/post-loss cooldowns, 0.8x prior-volume confirmation, 0.05 ATR clearance, 4 ATR extension and 20bps spread. At expiry or an expired restart, normal entry settings return automatically. Fixed exits, sizing, leverage and existing protections stay unchanged. The profile is forbidden in live mode.

## Start and credentials

```sh
python3 -m pip install -r requirements.txt
python3 -m helios start --config config.testnet.json
```

Open [the local dashboard](http://127.0.0.1:8765). Use exactly one engine per dedicated account. Keep the engine process running while trading is desired; a standalone dashboard is read-only. Ctrl-C/SIGTERM requests shutdown and attempts to flatten. `helios stop` pauses new entries while retaining protection and monitoring. Stopping and reopening a dashboard does not resume the engine.

Use a dedicated Binance USD-M demo account with one-way positions, isolated/single-asset margin, no unrelated trades, transfers or orders. The current testnet tracked allocation is $500 even if the demo wallet is larger. Account baseline, fill fees, funding and unrealized changes affect allocated equity; external transfers/trades invalidate that accounting. Set **BINANCE_TESTNET_KEY** and **BINANCE_TESTNET_SECRET** in a local ignored `.env` or process environment, never in chat/source. `.env.example` contains variable names only. Verify with:

```sh
python3 -m helios check --config config.testnet.json
```

Testnet REST is fixed to https://demo-fapi.binance.com. Public display sources remain separate MAINNET/TESTNET USD-M Futures, not spot. Compare matching symbol, contract, source and last/mark price type. Mainnet display data cannot trigger testnet orders. Testnet prices/liquidity may differ from real markets.

`config.demo.json` uses synthetic accelerated data and simulated orders; `config.paper.json` uses public mainnet prices and simulated execution. Neither validates real-money performance. TLS verification remains enabled; use the official platform certificate installer or trusted `SSL_CERT_FILE` where required. This machine's private `.env`, database and certificate bundle are excluded from the source archive.

## Manual close and dashboard

Each OPEN trade has a **Close at market** button on an engine-enabled dashboard. It confirms the symbol/mode then queues an idempotent command. The single engine validates the owned position and sends a reduce-only close. It confirms flat state before canceling only that trade's sibling protections and reconciles P&L from fills. Manual exits can realize losses and incur fees/slippage. Other symbols retain their protection.

The endpoint requires same-origin Origin/Host, a random per-process token, small JSON body, OPEN trade and recent engine heartbeat. The HTTP thread queues commands and never sends exchange orders. Duplicate clicks do not create duplicate close commands. Submitted/uncertain outcomes are not blindly reposted after restart; scanning pauses for reconciliation. API failures can still invoke the existing emergency policy.

The server binds to 127.0.0.1, rejects unexpected hosts and loads no external scripts/CDNs. This is not remote-user authentication: never expose it publicly or to untrusted local users. A standalone `python3 -m helios dashboard --config config.testnet.json --port 8766` remains read-only. Port conflicts return a clear error before any trading loop starts. Changing ports is not permission to run another engine for the same account.

## Data and failure recovery

A stale quote gets a bounded targeted REST/depth refresh. Still-stale but valid public data pauses entries while account/protection reconciliation continues and existing SL/TP remain; fresh data resumes automatically. Wide spreads only block entries and do not force closes. Invalid data, dangerous volatility/funding/dislocation, missing protection, liquidation-clearance and peak-loss violations retain shutdown behavior.

Temporary GET transport/JSON/HTTP408/5xx failures receive at most three total attempts with short backoff and fresh signatures. POST/DELETE are never automatically retried. Credential/signature/TLS/rate-limit/region failures remain immediate. Exhausted reads stop entries; the TESTNET public-price and established-protection read recovery paths below can resume automatically after fresh successful checks. Unknown writes query their original client IDs rather than resubmit. Exchange entry/SL/TP are separate non-atomic submissions; an unprotected interval exists, and failure handling cannot guarantee flat state during an API outage. Confirmed exchange stops stay until flat is verified.

Use Start/Stop instead of the old halt/reset workflow. Start reconciles the account and risk limits before resuming; it cannot bypass an ongoing equity violation or unresolved exposure. Source/config changes require an audited database handoff, not deleting history. Exactly one engine should own an account even across different database paths.

## Live mode

The live config flag remains enabled from the earlier request, but live startup requires separate live keys and the exact-build testnet operational gate: 7 days, 50 audited protected closed trades, positive net fills/equity, fresh continuous heartbeats, no critical failures and flat/unhalted promotion state. First real launch requires dedicated USDT equity $100–$110. A temporary aggressive experiment has a distinct fingerprint and does not validate the normal live profile. This gate is not proof of safety/profitability. No real-money engine has been started.

## Modules and verification

Runtime modules separate collection (`data.py`, `marketdata.py`), indicators (`indicators.py`, `luxalgo.py`), selective strategy (`strategy.py`, `selectivity.py`), risk/fixed levels (`risk.py`), exchange/execution (`exchange.py`, `execution.py`), engine/profile lifecycle (`engine.py`, `profiles.py`), persistence (`storage.py`), dashboard (`server.py`, `static/`) and promotion (`validation.py`). Old predictors are archived under **research/** solely for historical regression tests; no runtime component imports or instantiates them. `legacy_chart` exit support exists for old regression records/config compatibility, not the supplied active policy. Deprecated odds JSON settings are ignored on load.

```sh
python3 -m unittest discover -s tests -q
python3 -m compileall -q helios
```

Tests use fakes for authenticated writes. Actual fixed-exit fills/protection/exit lifecycle still needs observation; no trade is forced to demonstrate it. Browser visual QA remains incomplete following the earlier denied local-origin browser request; HTTP/backend and static JS parsing are verified. See VERIFICATION.md for timestamped evidence and prior policy history.

Original TRAMA/Trendlines indicator calculations are © LuxAlgo and adapted under CC BY-NC-SA 4.0; see THIRD_PARTY_NOTICES.md. No endorsement or TradingView parity claim is implied. Current exchange references: [Binance USD-M market data](https://developers.binance.info/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data), [trade API](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/trade), [account API](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/account). Exchange behavior can change and needs renewed integration validation.


### Relaxed checks within today's profile

The latest request further relaxes the temporary TESTNET profile: entry spread ceiling **20bps (0.20%)**, minimum volume **0.8x** preceding 20-bar average, minimum trendline clearance **0.05 ATR** and maximum extension **4 ATR**. Global entry spacing is **1 minute**, pair and post-loss cooldowns **5 minutes**. Zero-volume conditions still fail volume confirmation. Completed 5m trend, RSI/directional body, current data and exchange/risk checks remain.

The existing **4 Nov 00:00 IST expiry is unchanged**. Normal stricter base settings return then. Fixed TP/SL are unchanged at 0.35%/0.125% from actual fill and leverage remains adaptive up to 15x. Wider spreads consume more of the small target and can cause quicker stops; permitting more setups is not proof of improved net performance. Marks outside the fixed trigger range and spreads above 20bps remain blocked; no trades are forced.


### Current today override: original entry strategy, added blocks disabled

Following the user's explicit request to unblock entries, today's TESTNET override sets **selective_entries=false** and **spread_filter_enabled=false**. The added 5m/volume/RSI/body/extension confirmations and all entry/loss cooldowns are bypassed. The **original TRAMA direction plus a fresh confirmed trendline break** remains necessary: waiting for a breakout is absence of a signal, not a blocked order. Existing one-position-per-symbol protection semantics and signal deduplication remain.

No fresh order can bypass finite/current quote checks, exchange filters/minimums, fixed-trigger validity, available margin, 1% risk ceiling, portfolio risk, peak drawdown or protection/API checks. Extremely wide spreads may still make the requested 0.125% stop invalid relative to mark; those plans are rejected instead of submitting an immediately triggering protection. Removing the entry spread filter can increase costs and losses, especially with a 0.35% price target; it does not guarantee immediate fills or profitability.

This override still expires **4 Nov 00:00 IST**, restoring the strict normal base policy and spread filter. Live mode refuses a disabled spread filter. The dashboard explicitly reports added confirmations/cooldowns off and spread filter off during the override. Existing TP/SL, leverage and open positions are not retargeted by this entry-only change.


### Exhausted public price reads: automatic TESTNET recovery

After the three bounded GET attempts, transient transport/JSON/408/5xx failures on bookTicker, premiumIndex, depth and klines are classified as public-price unavailability. On TESTNET they now publish **WAITING_DATA**, stop new entry processing, retain existing exchange-held SL/TP, and retry public entry data after **15 seconds**. Private account/position/protection monitoring continues on normal heartbeats during backoff; manual close commands remain processable. Successful fresh quote/candle recovery resumes entry scanning automatically, without clearing a persistent safety latch.

Private account errors, credential/TLS/rate-limit/permanent rejections, valid-JSON invalid prices and ambiguous writes retain their original failure/shutdown behavior. Established protection lookup outages have the narrower TESTNET recovery path below. LIVE mode retains its prior persistent-read-failure policy. Public bootstrap failure still runs private monitoring before the retry pause. An operator stop or equity halt is never auto-cleared by data recovery.

### Temporary protection lookup outages

Algo-ID lookup transport failures now also try the saved client ID and a fresh open-algo snapshot, with exact ID/client/symbol matching. All paths are bounded reads; POST/DELETE are never replayed. A successful lookup still goes through the executor's protection checks. A confirmed missing order, denied access or invalid protection still stops trading.

If all protection lookup paths remain temporarily unreadable during established TESTNET monitoring, entries pause with WAITING_DATA while Binance-held SL/TP remain in place. Monitoring retries on subsequent heartbeats and fresh successful reconciliation is required before scanning resumes. Previously known OPEN/protected ledger positions and initialized testnet service are required; entry/setup failures, unresolved intents, an existing safety latch and LIVE mode do not qualify. This does not guarantee upstream API availability or that a previously observed stop remains active while the exchange cannot be read.

The deployment independently verified the account/ledger flat and healthy, then cleared only the old bookTicker public-read latch. This change does not reconstruct or reopen previously closed trades and does not guarantee upstream API availability. No stale cached price is authorized for a new order.


### Protection can trigger during setup verification

A very tight stop/target can execute after Binance accepts the protective orders but before independent verification returns. A terminal stop and expired sibling are not proof of an unprotected open position. The executor now checks flat state, matches the protective order's symbol/type/side/trigger/working basis, requires a FINISHED protective algo with a real exchange order ID, and reconciles balanced entry/exit fills and commissions before treating this as a normal early exit. It also handles a stop that closes the position before sibling submission returns an error. No entry or close is blindly reposted.

The scanner records `CLOSED_ON_PROTECTION`, not OPEN, and the signal candle stays deduplicated. These quick exits are conservatively excluded from the live gate's protected-trade count because both NEW states were not independently observed. Open positions lacking protection, canceled/unattributed algos or incomplete fill accounting still fail closed. Reconciliation failure never auto-clears the safety latch.

The reviewed THETA incident had stop algo FINISHED, take-profit EXPIRED after flat, and known entry/stop exit fills. No emergency market close had been submitted; the old routine merely confirmed flat. The actual -0.3365964 testnet USDT loss remains in history. Fixed price triggers do not guarantee actual exit prices: exchange ticks, gaps, fees and liquidity can produce different realized movement.


## Start and Stop — current control workflow

From the bot directory:

```sh
python3 -m helios start --config config.testnet.json
python3 -m helios stop --config config.testnet.json
```

Start launches the worker if its database lock is free, or queues a Start on the existing worker rather than spawning a duplicate. Stop immediately flags new entries off and queues acknowledgement; it **does not close existing trades**. Exchange SL/TP and monitoring continue. A request already in flight may finish, but another order is prevented before submission where possible. Close individual trades with Close at market. Keep the engine terminal/process alive; Ctrl-C/SIGTERM is a separate process shutdown that still attempts to flatten.

The engine dashboard provides authenticated same-origin **Start** and **Stop entries** buttons. Standalone dashboards remain read-only. Stop is accepted even if the worker heartbeat is old; Start requires a fresh engine and account/risk verification. Only the newest command can be applied/acknowledged, so a slow Start cannot overwrite a later Stop.

The old manual halt/reset UI and CLI commands are replaced with **STOPPED plus a reason**. The service/dashboard stay alive after a recoverable error so Start can be used without restarting or clearing the database. For an error-stopped engine, Start requires fully reconciled flat account/ledger and no unknown orders. Operator-only entry pauses can resume protected owned positions. Permissions, one-way/single-asset modes, finite equity and daily/peak limits must pass. Loss counters are never reset. Unsafe/unresolved states still stop new entries; removing every safety interlock would not make a valid protected order possible. The legacy `halt` database key remains an internal compatibility field for existing risk/history/validation, not a manual reset workflow.

A standalone dashboard may occupy port 8765 while no worker exists; close that dashboard or select a free port before starting the worker. Do not start a second account engine on another database to bypass a stop. `run` remains a legacy worker command that respects saved stop state; `start` is the recommended launch/resume command.

## Conditional-order visibility reconciliation

On API -2013, protection lookups now make bounded checks by **algoId**, **clientAlgoId**, and the current open-algo snapshot, with short read-only backoffs. Every returned record must match the owned ID/client ID/symbol. No protective order is blindly resubmitted. Binance documents both lookup identifiers in its [USD-M Query Algo Order API](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/trade).

After independently confirmed flat state, an unavailable unfilled sibling is not required to account for an exit when known entry/exit order IDs and fully balanced fills/fees prove closure. A known protective fill may similarly reconcile a setup-time exit despite an unavailable sibling. Unknown/open exposure or unbalanced/unattributed fills still produces a stopped error. Binance can still return errors; no guarantee that -2013 will never occur is possible. The fix reconciles visibility delays safely rather than hiding missing protection.
## Compare entry filters against saved testnet data

From this directory, run:

```bash
python3 -m research.compare_entries --config config.testnet.json
```

The command opens SQLite read-only and prints a JSON report. It compares the
core TRAMA breakout, the existing selective confirmation rules, MACD and VWAP
confirmation, and an ATR filter tied to the configured stop distance. Results
are split chronologically and reported with both configured and zero
slippage. Audited exchange fills show gross realized P&L and commissions
separately. The account section shows the last recorded risk state.

The replay compares individual opportunities with the existing fixed exits.
It estimates fills from contract candles, which can differ from the mark
prices that trigger Binance protections. It omits portfolio concurrency,
cooldowns, order book spreads and funding. Use it to screen hypotheses.
The command requires no API credentials and leaves account state untouched.

## Learn a take-or-skip policy offline

Run from the bot directory:

```bash
python3 -m research.learn_entries --config config.testnet.json \
  --train-db state/testnet-trama-1m-protection-read.sqlite3 \
  --test-db state/testnet-500.sqlite3
```

The experiment estimates the after-cost reward for taking a TRAMA breakout
in each combination of ATR, MACD, and VWAP conditions. Skipping earns zero.
It takes a signal only when that condition has at least 20 training examples
and its estimated reward is positive. The learned policy stays fixed during
evaluation on a strictly later database. The report compares it with the
core breakout, selective entry filters, and skipping every signal.

Both databases are opened read-only. This experiment runs outside the trading
engine. Candle replay approximates execution and does not model portfolio
constraints, funding, or the historical order book.

## Compare fixed exits with testnet mark prices

```bash
python3 -m research.tune_exits --config config.testnet.json \
  --train-db state/testnet-trama-1m-protection-read.sqlite3 \
  --test-db state/testnet-500.sqlite3
```

This uses public Binance testnet mark candles for stop and target triggers.
Contract candles approximate fills. It selects one exit pair on older data,
then compares it with the current settings on a separate later window.
The report requires a higher win rate and positive returns after costs,
including a higher-slippage scenario, before qualifying a testnet trial.
The command prints results and does not edit the trading configuration.

