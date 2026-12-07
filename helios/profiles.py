"""Time-limited entry-frequency overrides; capital-risk settings are untouched."""
import time
from dataclasses import replace


def entry_config(base,now=None):
    now=time.time() if now is None else now
    if base.mode=='testnet' and base.aggressive_until>now:
        return replace(base,selective_entries=False,spread_filter_enabled=False,entry_cooldown_seconds=0,
            symbol_cooldown_seconds=0,loss_cooldown_seconds=0,
            min_volume_ratio=.8,min_breakout_atr=.05,max_trama_extension_atr=4.0,max_spread_bps=20.0)
    return base
