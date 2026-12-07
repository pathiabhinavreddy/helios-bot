# LuxAlgo indicator adaptations

Original works **© LuxAlgo**:

- *Trend Regularity Adaptive Moving Average* (TRAMA [LuxAlgo]), Pine Script v4.
- *Trendlines with Breaks [LuxAlgo]*, Pine Script v5.

Source material: the two TradingView Pine snippets supplied by the user in this chat on November 2, 2026. Both snippets state that they are licensed under [Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International](https://creativecommons.org/licenses/by-nc-sa/4.0/).

The Python adaptations in `helios/luxalgo.py` and the combining entry logic in `helios/strategy.py` are provided under **CC BY-NC-SA 4.0**. Retain this attribution, license link, and modification notice with redistributed adaptations. The license's attribution, noncommercial and share-alike terms apply; this notice does not grant broader permission. LuxAlgo has not endorsed or reviewed this bot.

Changes: translation to Python; structured per-bar outputs; explicit initialization and warm-up; confirmed-pivot timing; no backpainted trading decisions; closed-candle entries; combination of TRAMA direction and first trendline-break events. Supported slope formulas are ATR, population standard deviation, and the supplied covariance/variance linear-regression formula. Plateau pivots use the rightmost equal extreme; parity of corner cases and finite-history seeding must still be checked against exported TradingView values on identical candles.

The dashboard can show adapted indicator overlays. Display-only mainnet candles are kept separate from testnet strategy/execution data. Forming candles do not produce executable strategy signals.
