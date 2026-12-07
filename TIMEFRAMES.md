# Multi-timeframe analysis

Testnet entries use the existing 1m strategy and confirmations, plus completed 5m and 15m trends. Each higher frame computes EMA20, EMA50, RSI14, MACD histogram and ATR14 from aggregated execution-market 1m candles. LONG requires close > EMA20 > EMA50 with EMA50 rising versus three higher-frame candles ago; SHORT requires the reverse. Otherwise the frame is MIXED. RSI, MACD and ATR readings on these frames are diagnostic; the directional gate uses the EMA rules.

Both higher-frame trends must agree with the proposed trade. Existing quality, sizing, spread and exposure checks still apply. This can reduce entry frequency; it does not establish higher win rate. The chart remains 1m; scanner rows show the 5m/15m readings.

Only complete UTC-aligned buckets count. Gaps or malformed minute close times invalidate a bucket. Each frame needs at least 60 consecutive complete bars ending at the most recently completed boundary. An unfinished 5m or 15m candle cannot change the higher-frame analysis. Config requires 1m input and at least 915 history bars when multi_timeframe is enabled; the testnet config retains 1500.

All trade/account history and loss counters are retained during deployment. Existing testnet-only, adaptive calculator and risk settings remain unchanged.
