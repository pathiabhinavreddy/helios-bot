# Contributing to Helios

Helios welcomes help with Python, JavaScript, testing, and trading-system research. You can develop locally with synthetic market data and simulated orders.

## Pick a starter task

| Area | Task | What a finished contribution looks like |
| --- | --- | --- |
| Dashboard | Make reasons for skipped entries easier to scan | Show at a glance whether a pair is waiting for a signal, failed a 5m or 15m trend check, or was blocked by market conditions. Use sample data to show each case. |
| Testing | Automate a dashboard refresh regression check | Feed the dashboard a sample engine response, a failed request, and a successful retry. Check that it reports the interruption and returns to connected without restarting. |
| Research | Report how often each entry filter rejects historical setups | Replay saved candles read-only and report the number of setups at each stage. Keep signal rejection counts separate from simulated trade outcomes. |

Check the [issues list](https://github.com/pathiabhinavreddy/helios-bot/issues) before opening an issue. If a task interests you, share what you want to tackle and how you plan to verify it. Small, focused pull requests are welcome.

## Run the project locally

Use Python 3.11 or later on macOS or Linux. Fork or clone the repo, then run these commands from its root:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -q
python -m helios start --config config.demo.json --port 8766
```

Open the [local demo dashboard](http://127.0.0.1:8766). Use Ctrl+C to exit the demo. The demo keeps its own local database. Start in demo mode for development and keep any exchange integration testing on a dedicated Binance testnet account.

## Submit a pull request

1. Create a branch for one change. For changes to order execution, risk limits, or strategy behavior, describe the proposed behavior in an issue first.
2. Run the tests and report what you verified. For dashboard changes, include a screenshot from the synthetic demo. For strategy research, document the data period, costs, and limits of the evaluation.
3. Keep credentials, account identifiers, and trading databases local. Use fake data in issues, pull requests, and screenshots. Report suspected vulnerabilities privately to the maintainer.

Preserve third-party attribution and check the terms for the adapted LuxAlgo indicators before redistributing changes. See [third-party notices](THIRD_PARTY_NOTICES.md).
