"""Confirmed support/resistance context for legacy records; no predictions."""
def chart_context(candles,indicator_series):
    if not candles or any('high' not in b or 'low' not in b for b in candles):
        return dict(supports=[],resistances=[])
    latest=indicator_series[-1]
    highs=[v['pivot_high'] for v in indicator_series if v.get('pivot_high') is not None]
    lows=[v['pivot_low'] for v in indicator_series if v.get('pivot_low') is not None]
    recent=candles[-20:]
    return dict(supports=[v for v in (lows[-1] if lows else None,min(b['low'] for b in recent),latest.get('trama'),latest.get('trend_lower')) if v is not None],
                resistances=[v for v in (highs[-1] if highs else None,max(b['high'] for b in recent),latest.get('trama'),latest.get('trend_upper')) if v is not None])

