# Verification — protection read recovery, November 3, 2026 IST

- **244 tests pass**. Added transient algo-ID/client-ID/open-snapshot recovery, fully bounded read outage without writes, recovered reads confirming genuinely missing orders, established-monitor pause/recovery without emergency closes, and rejection for unprotected intents, setup latches, LIVE and permanent missing orders. User Stop remains saved during an outage.
- Deployed after independently matching two open testnet positions and both NEW MARK_PRICE closePosition protections per position. Preserved 61 ledger trades, account baseline, peak/day risk anchors and all strategy/risk settings. No order mutation was sent solely for the handoff. The queued Start performs fresh validation in the worker. No real-money LIVE engine started. Browser visual QA remains incomplete.

## Earlier Start/Stop verification

- **235 tests pass**; Python compilation and dashboard JavaScript static parsing pass. New coverage verifies algo-ID/client-ID/open-snapshot recovery, bounded persistent -2013, foreign-ID rejection, permanent-error propagation, pause retaining positions, safe Start without loss-counter reset, drawdown/nonfinite/unknown-position rejection, superseded-command atomicity, Stop during entry setup, CLI existing/new worker paths, service survival after error, HTTP origin checks, stale-heartbeat Stop and unavailable unfilled sibling accounting after flat.
- Real APT incident independently reviewed: both saved algo IDs became queryable again as EXPIRED after emergency flat exit. Entry/known exit fills audited and balance reconciled; no current position/order/algo remained. The source cannot prove every -2013 is transient and does not silently accept missing protection while exposed.
- Central protection reads now use up to three rounds of algoId/clientAlgoId/open-order reconciliation with strict ownership matching and read-only backoffs. No POST/DELETE retry added. After verified flat state, missing unfilled siblings can be omitted only when full known exit fills/fees prove closure. Unknown/open/incomplete cases still stop entries with a reason.
- Added CLI start/stop and same-origin/token-protected dashboard controls. Stop flags entries off without flattening and leaves monitoring/SL/TP/manual closes active. Start rechecks permissions, modes, finite equity, peak/day limits and unresolved exposure; safety errors require reconciled flat account. A late Stop supersedes an earlier Start. No separate halt/reset command workflow; STOPPED is the user-facing state. The service stays alive after faults rather than exiting its dashboard. Legacy internal stop data is retained for compatibility.
- Controlled deployment preserved all 29 historical trades and risk/account anchors. Original failure was copied intact, then the queued Start command performed fresh validation and cleared it. No exchange order mutation was sent solely for deployment; no real-money LIVE engine started. Today profile expiry, fixed TP/SL and leverage settings unchanged.
- Actual CLI Stop -> STOPPED/DONE and CLI Start -> RUNNING/DONE were verified against the deployed testnet service. Existing-worker lock path queued Start rather than spawning another engine. Browser visual QA remains incomplete; HTTP/backend controls and JS syntax verified. External API errors cannot be guaranteed absent; unresolved protections remain a stopped condition.

Runtime observation (subsequent state can change):

```json
{
  "status": {
    "state": "RUNNING",
    "mode": "testnet",
    "updated": 1793708397.5058072,
    "halt_reason": null,
    "pairs": 30,
    "stop_reason": null,
    "pause_reason": null,
    "read_retry_count": 0,
    "entry_profile": "aggressive_today",
    "profile_expires_at": 1793730600.0,
    "build": "93ff8b7925d6",
    "simulation": false,
    "interval": "1m"
  },
  "portfolio": {
    "open_positions": 5,
    "reserved_margin": 33.14352389,
    "free_margin": 63.529277909999436,
    "equity": 96.67280179999943,
    "open_stop_risk": 2.5107083100000196
  },
  "risk": {
    "day": "2026-11-03",
    "day_start": 97.5002849700004,
    "peak": 100.02550376999989,
    "equity": 96.67280179999943,
    "daily_pnl": -0.8274831700009599,
    "daily_loss_limit": null,
    "risk_budget": 0.9667280179999943,
    "daily_loss_enabled": false
  }
}
```

## Earlier records (historical; manual halted/reset workflow superseded)

# Verification — protective fill during setup, November 3, 2026 IST

- **213 tests pass**; Python compilation passes. Seven new cases cover stop/target fills before verification, stop before sibling submission error, open-unprotected rejection, flat without attributable exit, incomplete fills and engine CLOSED_ON_PROTECTION/same-candle deduplication.
- Real THETA evidence: entry 326422709 BUY 647.5 at 0.1500; stop algo 1000000270864080 FINISHED with actual order 326422712 SELL 647.5 at 0.1496; TP 1000000270864094 EXPIRED after flat, actualOrderId empty. Stop identity, MARK_PRICE basis, side, closePosition and trigger independently matched. Net fill P&L -0.3365964 USDT retained. No emergency close order/client ID exists; old emergency routine merely confirmed flat.
- New helper requires flat state, matching protective identity, FINISHED known algo/actual order ID and balanced audited fills/fees before recording normal setup-time exit. Quick exits conservatively remain protected=false for live-validation counting. Missing/canceled/unattributed/incomplete protection while still exposed continues to halt. No entry/close is reposted. Empty actual order IDs are ignored. Engine records CLOSED_ON_PROTECTION instead of OPEN.
- Controlled handoff retained 24 historical trades, baseline and all risk anchors, cleared only the reviewed false-positive latch after private account/ledger/exit reconciliation, and made no order mutation solely for deployment. No real-money LIVE engine started; all user settings unchanged.
- Subsequent real LDO and IMX testnet entries independently showed both SL/TP NEW, MARK_PRICE and closePosition=true via signed queries. Later HTTP observed VET/SOL/LDO OPEN and protected. Positions can exit/change normally. A brief stale-quote WAITING_DATA during scanning automatically recovered to RUNNING without a latch, demonstrating the separate data-pause path. The setup-race fix uses real incident evidence plus controlled tests; no repeat was forced. Browser visual-QA limitations remain.

Runtime observation:

```json
{
  "status": {
    "state": "WAITING_DATA",
    "mode": "testnet",
    "updated": 1793706690.46092,
    "halt_reason": null,
    "pairs": 30,
    "pause_reason": "SOLUSDT: execution quote became stale during scan",
    "read_retry_count": 0,
    "entry_profile": "aggressive_today",
    "profile_expires_at": 1793730600.0,
    "build": "01d7bf3a74c2",
    "simulation": false,
    "interval": "1m"
  },
  "portfolio": {
    "open_positions": 3,
    "reserved_margin": 19.30356605,
    "free_margin": 77.1320928599998,
    "equity": 96.4356589099998,
    "open_stop_risk": 1.315870120000004
  },
  "risk": {
    "day": "2026-11-03",
    "day_start": 97.5002849700004,
    "peak": 100.02550376999989,
    "equity": 96.4356589099998,
    "daily_pnl": -1.0646260600005917,
    "daily_loss_limit": null,
    "risk_budget": 0.964356589099998,
    "daily_loss_enabled": false
  }
}
```

## Earlier records (historical; already-flat terminal setup protection no longer automatically fails)

# Verification — exhausted public-price read recovery, November 3, 2026 IST

- **206 tests pass**; Python compilation passes. Eight new tests cover typed transient public-read classification, permanent-error propagation, WAITING_DATA/backoff/automatic recovery with positions unchanged, private failure propagation, bootstrap monitoring, manual closes during backoff, unchanged LIVE behavior and invalid-price failure classification.
- Book/mark/depth/klines transient failures after the existing three GET attempts now raise a distinct public-data-unavailable type. TESTNET catches it to pause entries and retry after 15s, while account/protection monitoring and manual closes remain active during backoff. Successful recovery automatically resumes scanning. No persistent halt is cleared by the runtime retry path. Numeric invalid quotes, credential/TLS/rate-limit/permanent failures and private/write faults retain shutdown behavior. LIVE policy unchanged.
- Authenticated account checks confirmed zero positions, standard orders and algo orders before deployment. BTC public quote probe recovered with book age ~0.97s and mark age ~0.57s. The controlled handoff cleared only the old exact bookTicker-read latch after independent account health/equity/mode verification; all 23 historical trades, account baseline and risk anchors retained. No entry/close/protection write was sent for deployment. User entry/exit/leverage/profile expiry settings preserved.
- Active HTTP status independently confirms TESTNET RUNNING without a latch. No outage was intentionally induced on Binance; recovery and exposure-retention paths are verified using controlled tests. No real-money LIVE engine started. Existing browser visual-QA limitations remain.

Observed runtime (can subsequently change):

```json
{
  "status": {
    "state": "RUNNING",
    "mode": "testnet",
    "updated": 1793705000.944279,
    "halt_reason": null,
    "pairs": 30,
    "pause_reason": null,
    "read_retry_count": 0,
    "entry_profile": "aggressive_today",
    "profile_expires_at": 1793730600.0,
    "build": "ec944fbf11f2",
    "simulation": false,
    "interval": "1m"
  },
  "portfolio": {
    "open_positions": 0,
    "reserved_margin": 0.0,
    "free_margin": 97.22558285000014,
    "equity": 97.22558285000014,
    "open_stop_risk": 0
  },
  "risk": {
    "day": "2026-11-03",
    "day_start": 97.5002849700004,
    "peak": 100.02550376999989,
    "equity": 97.22558285000014,
    "daily_pnl": -0.2747021200002564,
    "daily_loss_limit": null,
    "risk_budget": 0.9722558285000014,
    "daily_loss_enabled": false
  }
}
```

## Earlier records (historical; public-price hard-latch policy superseded)

# Verification — added entry blocks disabled in today testnet profile, November 3, 2026 IST

- **198 tests pass**; Python compilation and dashboard JavaScript static parsing pass. New cases verify added signal filters can be bypassed by the profile while original TRAMA direction/break rules remain, recent-loss/entry cooldowns return no block, and nonfinite quotes still reject. Updated profile tests verify spread filter disabled only temporarily, expiry restores it, fixed-trigger checks remain enforced and live mode rejects a disabled spread filter.
- Active profile sets selective_entries=false, spread_filter_enabled=false and all entry/loss cooldowns zero. Added 5m/volume/RSI/body/extension checks do not gate entries in this profile. Original new-break/TRAMA rules and signal deduplication still apply. Fresh data, quantity/minimum/margin, 1%/portfolio/drawdown risk, fixed-trigger and protection checks remain.
- Existing 4 Nov 00:00 IST expiry is unchanged. Strict normal base settings return on expiry; existing positions retain stored exits/leverage. Dashboard explicitly labels added filters/cooldowns and spread filter off. Disabling spread selection can increase costs/losses and does not guarantee a valid order or fresh signal.
- Controlled handoff independently verified exchange/ledger reconciliation and all protection identities, with zero open positions at deployment. Twelve historical trades and original account/risk anchors retained. No entry/close/protection mutation was sent solely for deployment. Runtime HTTP confirms new settings and RUNNING. No real-money live engine started. Actual browser visual QA remains incomplete.

Runtime observation (can subsequently change):

```json
{
  "status": {
    "state": "RUNNING",
    "mode": "testnet",
    "updated": 1793695917.45563,
    "halt_reason": null,
    "pairs": 30,
    "pause_reason": null,
    "read_retry_count": 0,
    "entry_profile": "aggressive_today",
    "profile_expires_at": 1793730600.0,
    "build": "a7d1fc49293d",
    "simulation": false,
    "interval": "1m"
  },
  "portfolio": {
    "open_positions": 0,
    "reserved_margin": 0.0,
    "free_margin": 97.5002849700004,
    "equity": 97.5002849700004,
    "open_stop_risk": 0
  },
  "risk": {
    "day": "2026-11-03",
    "day_start": 97.5002849700004,
    "peak": 100.02550376999989,
    "equity": 97.5002849700004,
    "daily_pnl": 0.0,
    "daily_loss_limit": null,
    "risk_budget": 0.975002849700004,
    "daily_loss_enabled": false
  }
}
```

## Earlier verification (historical; added today entry gates superseded)

# Verification — relaxed entry thresholds, November 3, 2026 IST

- **195 tests pass**; Python compilation and updated dashboard JavaScript static parsing pass. Three new cases verify 20bps quotes can qualify, larger spreads still reject, fixed-trigger validation is not bypassed, moderately below-average volume can pass and zero volume still rejects (the latter share a test).
- Today's temporary profile now uses 20bps spread (0.20%), minimum volume 0.8x prior average, clearance 0.05 ATR, extension <=4 ATR, global spacing 60s and pair/post-loss 300s. Normal base settings and existing midnight IST expiry remain. Completed 5m trend, RSI/body confirmation, fresh data and all account/protection/risk checks remain. Fixed TP/SL 0.35%/0.125% and adaptive leverage unchanged.
- Before the change, a live scan showed 13/30 pairs blocked by spread. No promise is made that any particular pair will now qualify: threshold remains finite and other independent gates apply. Wider spreads can materially reduce the small target's net proceeds.
- Controlled handoff independently verified exchange/ledger flat and unhalted, retained twelve historical trades and all original account/risk anchors, and started TESTNET only. No order mutation sent for deployment. Runtime HTTP confirms new effective values, correct expiry and RUNNING state. No actual trade or performance improvement was forced/claimed. No real-money live engine started. Browser visual-QA limitations remain.

Runtime observation (can subsequently change):

```json
{
  "status": {
    "state": "RUNNING",
    "mode": "testnet",
    "updated": 1793690098.054873,
    "halt_reason": null,
    "pairs": 30,
    "pause_reason": null,
    "read_retry_count": 0,
    "entry_profile": "aggressive_today",
    "profile_expires_at": 1793730600.0,
    "build": "11222ee216ba",
    "simulation": false,
    "interval": "1m"
  },
  "portfolio": {
    "open_positions": 0,
    "reserved_margin": 0.0,
    "free_margin": 97.5002849700004,
    "equity": 97.5002849700004,
    "open_stop_risk": 0
  },
  "risk": {
    "day": "2026-11-03",
    "day_start": 97.5002849700004,
    "peak": 100.02550376999989,
    "equity": 97.5002849700004,
    "daily_pnl": 0.0,
    "daily_loss_limit": null,
    "risk_budget": 0.975002849700004,
    "daily_loss_enabled": false
  }
}
```

## Earlier records (historical; today profile thresholds superseded)

# Verification — fixed price exits and runtime predictor removal, November 3, 2026

- **192 tests pass**, including historical archived regressions; Python compilation and dashboard JavaScript static parsing pass. New tests verify exact long/short formulas, safe tick rounding, coarse-tick rejection, smaller-than-1% planned risk under unchanged notional cap without widening stops, minimum-notional rejection, unchanged adaptive-volatility leverage logic, actual-fill recalculation, absence of predictor components/preview, and immediate execution-fault classification for unrepresentable filled levels.
- Supplied configs use exit_policy=fixed_price, TP fraction 0.0035 and SL fraction 0.00125. Long levels entry*1.0035 and entry*0.99875; shorts entry*0.9965 and entry*1.00125. All are tick-rounded toward entry and confirmed against actual fill before protection submission. Prior net-2:1/ATR target and finance-stop widening gates do not apply. 1% remains a risk ceiling, not mandatory utilization.
- Active odds/classifier modules removed from helios; archived research copies retain historical regression evidence but are not imported or instantiated by runtime components. Engine no longer computes predictions, market endpoint has no odds_preview, scanner signals have no probability/odds, and UI shows fixed exit policy instead. Deprecated odds configuration keys are discarded on load. Legacy-chart regression support is isolated from the supplied active policy.
- Controlled handoffs independently verified account/ledger flat/unhalted. Twelve historical trades, account baseline/binding and risk anchors retained. No exchange entry/close/protection replacement was sent for deployment. Current aggressive-entry expiry is preserved at 4 Nov 00:00 IST; leverage/entry-quality/API/protection policies retained. No live-money engine started.
- Actual fixed-exit Binance lifecycle has not yet been observed on this build. Fake exchange tests verify fill-relative protection submission; no trade was forced for proof. Runtime HTTP verifies active fixed settings, no predictor output and RUNNING state. Actual realized P&L depends on fees/slippage/funding; 2.8 gross distance ratio is not 2.8 net return. Existing browser visual-QA limitations remain.

Runtime observation (can subsequently change):

```json
{
  "status": {
    "state": "RUNNING",
    "mode": "testnet",
    "updated": 1793688381.581836,
    "halt_reason": null,
    "pairs": 30,
    "pause_reason": null,
    "read_retry_count": 0,
    "entry_profile": "aggressive_today",
    "profile_expires_at": 1793730600.0,
    "build": "64f1e6e074e0",
    "simulation": false,
    "interval": "1m"
  },
  "portfolio": {
    "open_positions": 0,
    "reserved_margin": 0.0,
    "free_margin": 97.5002849700004,
    "equity": 97.5002849700004,
    "open_stop_risk": 0
  },
  "risk": {
    "day": "2026-11-03",
    "day_start": 97.5002849700004,
    "peak": 100.02550376999989,
    "equity": 97.5002849700004,
    "daily_pnl": 0.0,
    "daily_loss_limit": null,
    "risk_budget": 0.975002849700004,
    "daily_loss_enabled": false
  }
}
```

## Earlier records (historical; predictor/target/risk-utilization policy superseded)

# Verification — aggressive entry profile for today, November 3, 2026 IST

- **182 tests pass**; Python compilation and dashboard JavaScript static parsing pass. Six new tests verify increased entry frequency, exact expiry restoration, unchanged capital-risk/exit settings, live-mode rejection, no reactivation after an expired restart, and rebinding all engine components without modifying positions/risk state.
- Active TESTNET overrides: global entry spacing 120s; pair and loss cooldowns 600s; average-volume threshold 1.0x; breakout clearance 0.1 ATR; TRAMA extension 3 ATR; spread cap 12bps. Original completed-5m trend, RSI/body and TRAMA-break gates remain. No forced-entry path exists.
- Expiry verified as **2026-11-04 00:00 IST**, epoch 1793730600. Base selective settings remain in the config file; runtime overrides revert on the next heartbeat or expired restart, clear strategy caches and retain open positions' stored leverage/protections. Risk remains 1%, leverage ceiling 15x, portfolio ceiling/drawdown/targets and API policy unchanged. Live rejects the profile and was not started.
- Controlled handoff independently verified exchange/ledger flat and unhalted. Twelve historical trades, account baseline/binding and risk anchors retained. No exchange order mutation sent for deployment. Runtime HTTP independently confirms RUNNING, aggressive_today, correct expiry and active cooldowns. No actual trade or performance improvement is implied by enabling the profile.

Observed runtime (can subsequently change):

```json
{
  "status": {
    "state": "RUNNING",
    "mode": "testnet",
    "updated": 1793686823.832473,
    "halt_reason": null,
    "pairs": 30,
    "pause_reason": null,
    "read_retry_count": 0,
    "entry_profile": "aggressive_today",
    "profile_expires_at": 1793730600.0,
    "build": "86079ebfc1db",
    "simulation": false,
    "interval": "1m"
  },
  "portfolio": {
    "open_positions": 0,
    "reserved_margin": 0.0,
    "free_margin": 97.5002849700004,
    "equity": 97.5002849700004,
    "open_stop_risk": 0
  },
  "risk": {
    "day": "2026-11-03",
    "day_start": 97.5002849700004,
    "peak": 100.02550376999989,
    "equity": 97.5002849700004,
    "daily_pnl": 0.0,
    "daily_loss_limit": null,
    "risk_budget": 0.975002849700004,
    "daily_loss_enabled": false
  }
}
```

## Earlier verification (historical; entry profile temporarily overridden until expiry)

# Verification — temporary GET retries and testnet recovery, November 3, 2026

- **176 tests pass**; Python compilation passes. Six new tests cover successful transient account-read recovery, three-attempt exhaustion, one-attempt POST/DELETE, credential/permission/rate-limit/region rejection without retry, GET 503/malformed-JSON recovery and immediate TLS failure. Known permanent API codes are not retried even if returned with 5xx.
- GET-only bounded retry wraps the original adapter, rebuilding request/signature/timestamp and applying pacing each attempt. Backoffs 0.5s then 1s. POST and DELETE are never retried. Exhausted reads still fail through the existing halt path. Status records read_retry_count. No new order can be submitted while the single engine is awaiting required reads.
- Dashboard initially displayed saved failure for `/fapi/v3/account`, with only a read-only dashboard listener. Recovery independently verified exchange and ledger flat, fresh BTC/XRP execution quotes, account permission/margin modes and equity within existing drawdown limits. Only the exact reconciled account-read latch was cleared. Twelve historical trades, account binding/baseline and risk anchors retained; no exchange order mutation sent for deployment. All slower-entry/target/leverage/manual-close settings retained. No real-money live execution started.
- Runtime HTTP status verifies the replacement TESTNET engine RUNNING with no latch, manual controls enabled and new build. Initial observed read_retry_count=0; actual transient recovery was tested with controlled failures, not induced on Binance. Existing browser visual-QA limitations remain.

Runtime observation (subsequent state can change):

```json
{
  "status": {
    "state": "RUNNING",
    "mode": "testnet",
    "updated": 1793684637.026891,
    "halt_reason": null,
    "pairs": 30,
    "pause_reason": null,
    "read_retry_count": 0,
    "build": "15c0f46f78d9",
    "simulation": false,
    "interval": "1m"
  },
  "portfolio": {
    "open_positions": 0,
    "reserved_margin": 0.0,
    "free_margin": 97.5002849700004,
    "equity": 97.5002849700004,
    "open_stop_risk": 0
  },
  "risk": {
    "day": "2026-11-03",
    "day_start": 97.5002849700004,
    "peak": 100.02550376999989,
    "equity": 97.5002849700004,
    "daily_pnl": 0.0,
    "daily_loss_limit": null,
    "risk_budget": 0.975002849700004,
    "daily_loss_enabled": false
  }
}
```

## Earlier verification (historical; first-temporary-read immediate failure superseded)

# Verification — slower/selective entries, November 3, 2026

- **170 tests pass**; Python compilation and dashboard JavaScript static parsing pass. Sixteen added tests cover complete/gapped/unfinished 5m buckets, causal aggregation, long/short trend confirmation, opposing trend, low volume, stretched RSI, marginal breakout, finite zero-ATR diagnostics, filtered raw candidates, global/pair/post-loss cooldowns, unfilled-order exclusion, cooldown expiry and engine-level suppression of a second pair while scanning continues.
- New entries require completed 5m EMA20/50 trend confirmation, 1.2x prior-volume average, 0.2 ATR breakout clearance, at most 2.5 ATR TRAMA extension, balanced RSI and directional candle body. Entry spread tightened to 8 bps. These are heuristic filters, not demonstrated profitability predictors. The exact-build live validation period starts again.
- Global spacing 20m, same-pair spacing 60m and post-loss pause 30m derive from the full persisted ledger, so restart does not reset eligibility. Monitoring/manual-close processing retains the 5s heartbeat. Scanner exposes FILTERED_SETUP and COOLDOWN with reasons/local eligibility times. The existing target/risk/leverage protections remain.
- During the initial deployment attempt the old build acquired an exact premiumIndex public-read failure latch; the handoff aborted and resumed it without mutation. Recovery deployment independently verified flat account/ledger, fresh BTC/XRP quotes, healthy private-account permissions/modes and equity above the peak threshold before clearing that exact reconciled read latch. Other/operator latches were not broadly bypassed. Full history of twelve trades, baseline and risk counters retained. No exchange order mutation sent for deployment.
- Active testnet configuration and HTTP status independently verified. No prospective win-rate or improvement in returns is established, and no entry was forced to validate the new policy. Actual browser visual QA remains incomplete. No real-money live engine was started.

Runtime observation (subsequent state can change):

```json
{
  "status": {
    "state": "RUNNING",
    "mode": "testnet",
    "updated": 1793654521.3865669,
    "halt_reason": null,
    "pairs": 30,
    "pause_reason": null,
    "build": "5cde082dd1e6",
    "simulation": false,
    "interval": "1m"
  },
  "portfolio": {
    "open_positions": 0,
    "reserved_margin": 0.0,
    "free_margin": 97.5002849700004,
    "equity": 97.5002849700004,
    "open_stop_risk": 0
  },
  "risk": {
    "day": "2026-11-02",
    "day_start": 100.0,
    "peak": 100.02550376999989,
    "equity": 97.5002849700004,
    "daily_pnl": -2.4997150299996065,
    "daily_loss_limit": null,
    "risk_budget": 0.975002849700004,
    "daily_loss_enabled": false
  }
}
```

## Earlier verification (historical; unfiltered entry cadence superseded)

# Verification — manual close and nearer targets, November 3, 2026

- **154 tests pass**; Python compilation and dashboard JavaScript static parsing pass. New cases cover queued/idempotent closes, cross-origin/missing-token rejection, stale-heartbeat/closed-trade rejection, read-only dashboard refusal, reduce-only symbol-specific closes, sibling cleanup only after flat, ambiguous-write original-ID queries, unconfirmed-close protection retention, restart deduplication, simulated market exit and volatility-constrained targets.
- Engine dashboard exposes a same-origin/token-protected queued close endpoint. Standalone dashboard remains read-only. Single engine executes reduce-only closes; no exchange writes happen in HTTP handler threads. Requests persist before execution. Unresolved submitted commands do not trigger blind retries. Close price/P&L are reconciled from exchange fills.
- Target selection forecasts the nearest qualifying candidate instead of letting model scores extend it. Supplied max reward/risk reduced from 5 to 2.5, min net 2 retained, target-distance cap set to 12 ATR. Plans beyond that cap are skipped; fill adjustments are checked too. Preview shares the distance cap.
- Authenticated account/ledger checks confirmed zero positions, standard orders, algo orders and unresolved trades. Signed historical algo query succeeded (FINISHED), but the newer operator stop was preserved. All eleven trades and original account/day/peak anchors were copied to the new audited database. User asked to apply nearer targets to open positions as well; none existed, so no target replacement was required.
- Actual local HTTP checks confirm controls enabled on the deployed engine dashboard, cross-origin POST rejected 403, same-origin nonexistent-trade POST rejected 409, and no command was enqueued. No trade was opened or closed for verification. Actual Binance manual-close lifecycle remains unobserved on this build because the account is flat; fakes verify it locally. No real-money live engine was started.
- Initial handoff detected a changed listener (standalone Helios dashboard) and aborted without mutation. After identifying the known dashboard, it was replaced with the updated testnet engine while retaining Operator stop requested. Browser visual QA remains unavailable; HTTP/backend and static JavaScript checks passed.

Observed runtime:

```json
{
  "status": {
    "state": "HALTED",
    "mode": "testnet",
    "updated": 1793652993.0414321,
    "halt_reason": "Operator stop requested",
    "pairs": 30,
    "pause_reason": null,
    "build": "fa0a3fd606f7",
    "simulation": false,
    "interval": "1m"
  },
  "portfolio": {
    "open_positions": 0,
    "reserved_margin": 0.0,
    "free_margin": 97.78832774999955,
    "equity": 97.78832774999955,
    "open_stop_risk": 0
  },
  "risk": {
    "day": "2026-11-02",
    "day_start": 100.0,
    "peak": 100.02550376999989,
    "equity": 97.78832774999955,
    "daily_pnl": -2.211672250000447,
    "daily_loss_limit": null,
    "risk_budget": 0.9778832774999956,
    "daily_loss_enabled": false
  }
}
```

## Earlier records (historical; distant model-ranked targets and read-only engine dashboard superseded)

# Verification — execution-data recovery, November 3, 2026

- **141 tests pass**; Python compilation and dashboard JavaScript static parsing pass. Eight new regression tests cover depth fallback, stale mark rejection, owned/benchmark stale-data pauses without emergency closes, automatic recovery, bulk-to-targeted recovery, API failure propagation, quote expiration during a scan and delayed candle pauses.
- Kept the 15-second execution-quote age limit. Added timestamp/age diagnostics, targeted REST refresh for stale critical bulk quotes, and depth fallback for an old book ticker. Successful reads that still return old data pause entries with exchange protections retained. Fresh critical quotes/candles resume scanning automatically. Account/protection reconciliation continues each heartbeat. API/JSON/protection/liquidation/peak-loss failures still halt.
- Actual authenticated pre-deployment account reads confirmed no positions or pending standard/algo orders. XRP targeted REST smoke check returned fresh quote ages approximately 2.25s book and 1.25s mark. Historical individual quote ages were not logged by the previous build, so the original upstream delay cannot be reconstructed.
- A newer operator stop appeared during work. The first deployment attempt detected that mismatch and resumed the old process without clearing it. After the user explicitly requested Resume testnet trading, the successful controlled migration retained all nine trades, account binding/baseline, daily P&L and peak anchors, then cleared the reconciled stop. No entry/close/protection cancellation was sent for deployment; only TESTNET was started.
- Recovery behavior with protected positions is verified using controlled tests; a real stale episode with a new open position has not yet been observed on this build. No real-money live execution was started. Browser visual QA remains unavailable; backend HTTP and JS syntax were checked.

Runtime observation (can subsequently change):

```json
{
  "status": {
    "state": "RUNNING",
    "mode": "testnet",
    "updated": 1793649524.178844,
    "halt_reason": null,
    "pairs": 30,
    "pause_reason": null,
    "build": "e0523179f5be",
    "simulation": false,
    "interval": "1m"
  },
  "portfolio": {
    "open_positions": 0,
    "reserved_margin": 0.0,
    "free_margin": 98.5365087299997,
    "equity": 98.5365087299997,
    "open_stop_risk": 0
  },
  "risk": {
    "day": "2026-11-02",
    "day_start": 100.0,
    "peak": 100.02550376999989,
    "equity": 98.5365087299997,
    "daily_pnl": -1.4634912700003042,
    "daily_loss_limit": null,
    "risk_budget": 0.985365087299997,
    "daily_loss_enabled": false
  }
}
```

## Prior verification (historical; stale-data forced-close policy superseded)

# Verification — adaptive leverage, November 3, 2026

- **133 tests pass**; Python compilation and dashboard JavaScript static parsing pass. Tests verify wider structural stops and higher ATR reduce leverage, selected leverage reaches the executor, account planned risk remains <=1%, and estimated stop loss remains within the modeled margin-risk limit for those cases. Existing exchange cap, liquidation clearance and portfolio checks pass.
- Leverage is selected per trade from stop/volatility risk, configured/exchange cap and liquidation clearance. Fifteen is the ceiling. Funding-stop and tick-rounding adjustments recheck the selected value. Experimental probabilities do not determine leverage.
- Independent controlled $100 plans after tick rounding selected 9× (stop 9.929, planned loss 0.9999) and 3× (stop 9.697, planned loss 0.999999). These are sizing tests, not orders or profit evidence.
- Controlled deployment independently verified Binance and ledger flat/unhalted, retained all seven historical trades and original account/equity anchors, and restarted TESTNET. No entry, close, leverage mutation or protection cancellation was sent for deployment. Actual adaptive-leverage entries have not yet been observed on this build. Live trading remains inactive. Daily cutoff remains disabled and spread-only position retention remains enabled.

Observed runtime (subsequent state can change):

```json
{
  "status": {
    "state": "RUNNING",
    "mode": "testnet",
    "updated": 1793648811.0057468,
    "halt_reason": null,
    "pairs": 30,
    "build": "2994b23a758f",
    "simulation": false,
    "interval": "1m"
  },
  "portfolio": {
    "open_positions": 0,
    "reserved_margin": 0.0,
    "free_margin": 98.69523001000016,
    "equity": 98.69523001000016,
    "open_stop_risk": 0
  },
  "risk": {
    "day": "2026-11-02",
    "day_start": 100.0,
    "peak": 100.02550376999989,
    "equity": 98.69523001000016,
    "daily_pnl": -1.3047699899998406,
    "daily_loss_limit": null,
    "risk_budget": 0.9869523001000016,
    "daily_loss_enabled": false
  }
}
```

## Prior records (historical; fixed preferred leverage superseded)

# Verification — daily cutoff removal, November 3, 2026

- **131 tests pass**; Python compilation and dashboard JavaScript static parsing pass. New risk tests confirm a loss beyond $3 does not latch shutdown when daily_loss_fraction is zero, daily P&L remains recorded, the 10% peak breaker still latches, and position sizing no longer uses disabled daily headroom while portfolio exposure remains enforced.
- Supplied configs explicitly set daily_loss_fraction=0. Dashboard renders Disabled, hides daily allowance usage and retains daily P&L. Existing latches are not silently cleared by this setting.
- Controlled deployment independently verified account/ledger flat and unhalted, retained all seven trades and original account/equity anchors, and started only TESTNET. No order mutation was sent for deployment. Runtime state exposes daily_loss_limit=null and daily_loss_enabled=false. No real-money live engine was started.

Observed runtime (state can subsequently change):

```json
{
  "status": {
    "state": "READY",
    "mode": "testnet",
    "updated": 1793648642.314734,
    "halt_reason": null,
    "pairs": 30,
    "build": "b4fedf038e01",
    "simulation": false,
    "interval": "1m"
  },
  "risk": {
    "day": "2026-11-02",
    "day_start": 100.0,
    "peak": 100.02550376999989,
    "equity": 98.69523001000016,
    "daily_pnl": -1.3047699899998406,
    "daily_loss_limit": null,
    "risk_budget": 0.9869523001000016,
    "daily_loss_enabled": false
  },
  "portfolio": {
    "open_positions": 0,
    "reserved_margin": 0.0,
    "free_margin": 98.69523001000016,
    "equity": 98.69523001000016,
    "open_stop_risk": 0
  }
}
```

## Previous records (historical; daily cutoff policy superseded)

# Verification — spread-only hold fix, November 3, 2026

- **129 tests pass**; Python compilation passes. Regression tests verify repeated spread-only events on an owned symbol retain the exact ledger position, never call emergency or entry, do not latch shutdown, keep the engine RUNNING, and log one warning per episode. Existing spread entry rejection remains covered. Wide spread combined with dangerous funding/dislocation still triggers shutdown.
- Scanner now latches owned-market rejections only when classified dangerous. Funding/dislocation checks run before the spread filter so wide spreads cannot mask other hazards. Existing Binance SL/TP monitoring and loss/API/protection shutdowns remain active.
- Independent authenticated account checks confirmed no positions, standard/algo orders or unresolved ledger trades before deployment. All seven historical trades, account baseline, daily-loss/peak anchors and audit history were retained. Only the reconciled spread latch was cleared. No entry, close or protection cancellation was sent for deployment.
- New spread behavior is verified with controlled tests; a real spread episode on an open position has not yet been observed on this build. Prior losses remain preserved. Real-money live trading remains inactive.

Observed runtime (subsequent state can change):

```json
{
  "status": {
    "state": "RUNNING",
    "mode": "testnet",
    "updated": 1793648537.672439,
    "halt_reason": null,
    "pairs": 30,
    "build": "62286ef4fca8",
    "simulation": false,
    "interval": "1m"
  },
  "portfolio": {
    "open_positions": 0,
    "reserved_margin": 0.0,
    "free_margin": 98.69523001000016,
    "equity": 98.69523001000016,
    "open_stop_risk": 0
  },
  "risk": {
    "day": "2026-11-02",
    "day_start": 100.0,
    "peak": 100.02550376999989,
    "equity": 98.69523001000016,
    "daily_pnl": -1.3047699899998406,
    "daily_loss_limit": 3.0,
    "risk_budget": 0.9869523001000016
  }
}
```

## Previous records (historical; prior spread policy superseded)

# Verification — startup/port fix, November 3, 2026

- **128 tests pass**; Python compilation passes. Three added startup tests confirm live eligibility is checked before engine construction or dashboard binding, a run-mode port collision never enters the trading loop, and a read-only dashboard collision gives a clear message.
- Reproduced the reported live invocation safely: it now exits 2 with unmet validation/credential reasons before dashboard or exchange initialization. No real-money engine was started.
- Confirmed the old halt was `FETUSDT: Spread too wide`. Actual protected ATOM and FET trades used 15× leverage and estimated net reward/risk approximately 2.021 and 2.005 respectively. Both were emergency-closed by the existing spread policy. Actual account checks returned zero positions, standard orders, algo orders and unresolved ledger trades.
- Controlled restart retained all five historical ledger trades and original account/risk anchors in `state/testnet-trama-1m-startup.sqlite3`; only the reconciled market-event latch was cleared with an audit record. Risk thresholds remain unchanged. A future breach can halt again.
- Runtime observation:

```json
{
  "status": {
    "state": "RUNNING",
    "mode": "testnet",
    "updated": 1793647777.746363,
    "halt_reason": null,
    "pairs": 30,
    "build": "39e36f682489",
    "simulation": false,
    "interval": "1m"
  },
  "portfolio": {
    "open_positions": 0,
    "reserved_margin": 0.0,
    "free_margin": 99.09133913000005,
    "equity": 99.09133913000005,
    "open_stop_risk": 0
  },
  "risk": {
    "day": "2026-11-02",
    "day_start": 100.0,
    "peak": 100.02550376999989,
    "equity": 99.09133913000005,
    "daily_pnl": -0.9086608699999488,
    "daily_loss_limit": 3.0,
    "risk_budget": 0.9909133913000006
  }
}
```

## Earlier observations (historical)

# Verification — November 3, 2026: preferred 15× and chart odds

- **125 tests pass** with `python3 -m unittest discover -s tests -q`; Python compilation and dashboard JavaScript static parsing pass. Tests include cost-adjusted minimum 2:1 targets, structural stops, exchange leverage caps, leverage reduction for wide stops, 15× execution setup, actual liquidation/stop clearance, portfolio risk reservation, barrier ambiguity, causal horizon labels, purged holdout ordering and honest insufficient-data forecasts.
- The controlled restart independently verified no Binance positions, standard orders, algo orders or unresolved ledger trades. The old build had emergency-closed XRP and VET after a VET spread breach. The new database retains all three historical trades, account binding/baseline, original UTC day-start and peak equity. Only that market-event shutdown latch was cleared, with an audit event; no daily-loss/drawdown thresholds were changed.
- Queried the authenticated BTC leverage bracket: preferred 15× accepted under a 50,000 USDT bracket with 0.004 maintenance rate. Independently confirmed BTC isolated margin and 15× symbol configuration while flat. This was a configuration check, **not a trade**.
- Active source build is `294204e1d8ac`; testnet is RUNNING, scanning 30 pairs on 1m with preferred leverage 15, minimum estimated net reward/risk 2 and maximum 5. Equity at verification was 99.58606138 USDT, with no open positions. New entries remain conditional; no trade was forced.
- HTTP market JSON on actual Binance testnet bars returned an experimental 60-bar forecast, 268 matured historical origins, 180 neighbors and approximately 14 effective samples. Its probabilities, uncertainty, raw target frequency, prior and separate timeout outcome are exposed. This is a backend integration check, not evidence of predictive profitability. Dashboard previews do not trigger orders.
- Actual 15× strategy entry/SL/TP/exit behavior has not yet been observed on this build. Previous protected testnet entries and emergency exits remain historical evidence, excluded from the new build's live-promotion count. No real-money live trading has started; live credentials are absent and validation fails as expected.
- Browser visual QA remains incomplete following the earlier denied local-origin browser request. HTTP/static parsing and backend stream checks pass. Source archive excludes all runtime state, credentials, certificates, logs and environments.

Controlled migration evidence:

```json
{
  "flat_verified": true,
  "prior_halt": "VETUSDT: Spread too wide",
  "risk_anchors_retained": true,
  "ledger_trades": 3,
  "new_build": "294204e1d8ac1d4837fbfb847db4d1d46c5a6d9f6c3e85fcad48d6fb2eb6d2b2",
  "empty_btc_isolated_leverage": 15,
  "new_database": "state/testnet-trama-1m-odds15.sqlite3"
}
```

Runtime observation (timestamped; positions/state may subsequently change):

```json
{
  "status": {
    "state": "RUNNING",
    "mode": "testnet",
    "updated": 1793647045.7922869,
    "halt_reason": null,
    "pairs": 30,
    "build": "294204e1d8ac",
    "simulation": false,
    "interval": "1m"
  },
  "portfolio": {
    "open_positions": 0,
    "reserved_margin": 0.0,
    "free_margin": 99.58606137999959,
    "equity": 99.58606137999959,
    "open_stop_risk": 0
  },
  "risk": {
    "day": "2026-11-02",
    "day_start": 100.0,
    "peak": 100.02550376999989,
    "equity": 99.58606137999959,
    "daily_pnl": -0.41393862000040826,
    "daily_loss_limit": 3.0,
    "risk_budget": 0.9958606137999959
  },
  "config": {
    "leverage": 15,
    "reward_ratio": 2.0,
    "max_reward_ratio": 5.0,
    "history_bars": 1500,
    "odds_horizon_bars": 60
  }
}
```

## Previous verification record (historical)

# Verification — November 3, 2026: concurrent positions

- **107 tests pass**, including multiple different-symbol entries in a single engine scan, multiple-position reconciliation, closing one symbol without canceling another symbol's protective orders, emergency closing of every owned symbol, allocated-margin reservations, and isolated simulated exits. Python compilation and dashboard static JavaScript parsing pass.
- Removed the one-open-position count guard from the engine and executor and the corresponding rejection from reconciliation. Distinct pairs can trade concurrently. Same-pair stacking remains blocked because closePosition protections cover a symbol's entire one-way position.
- Each new trade retains the existing 1% planned-risk ceiling, 1:5 gross target, per-trade notional limit, exchange filters, and daily/peak loss guards. Available margin within the bot allocation still determines whether another trade fits. There is no fixed number-of-open-positions cap.
- Added collateral reservation using the greater of actual USDT position margin and ledger-estimated position collateral, plus pending order margin. Surplus virtual testnet wallet funds are not treated as extra bot capital.
- Per-symbol exit cleanup and emergency handling are tested independently. Simulation candles/marks are applied only to the intended symbol.
- Performed a controlled process handoff: froze the known old engine, independently confirmed owned positions/quantities and active exchange-held protections, made a consistent SQLite backup, retained the full ledger and risk/account anchors, then replaced the process without invoking its flatten-on-shutdown path. No trade entry, close, or algo cancellation was sent solely for this change.
- XRPUSDT remained OPEN with entry order 3535220349 and the original stop/target algo IDs 1000000269951427 and 1000000269951439. The new TESTNET engine independently reconciled it and returned to RUNNING on 1m.
- Concurrent entry behavior was verified with exchange fakes. The preservation/handoff was checked against the actual protected XRP testnet position. A second real concurrent entry will require another qualifying signal and sufficient allocated margin; none was forced for this verification.
- Dashboard no longer displays a /1 or MAX 1 count cap and includes free allocated margin. Source archive excludes runtime databases, credentials, certificates and logs. Browser visual QA remains incomplete after the earlier denied local-origin browser request.
- Local testnet service remains running. Live activation remains subject to separate credentials and the existing validation gate; no real-money live trade was started.

Latest observed runtime:

```json
{
  "status": {
    "state": "RUNNING",
    "mode": "testnet",
    "updated": 1793645081.673326,
    "halt_reason": null,
    "pairs": 30,
    "build": "511872515fe4",
    "simulation": false,
    "interval": "1m"
  },
  "portfolio": {
    "open_positions": 1,
    "reserved_margin": 49.811820000000004,
    "free_margin": 50.19077458999971,
    "equity": 100.00259458999972
  },
  "active": [
    {
      "symbol": "XRPUSDT",
      "side": "SELL",
      "status": "OPEN",
      "entry_order_id": "3535220349",
      "stop_algo": "1000000269951427",
      "target_algo": "1000000269951439",
      "protected": true
    }
  ]
}
```
