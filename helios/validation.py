import hashlib
import json
import time
from pathlib import Path
from .storage import Store

POLICY = dict(min_days=7, min_closed_trades=50,
              min_net_profit=0, max_heartbeat_gap_seconds=180)

def fingerprint(config):
    digest = hashlib.sha256()
    for p in sorted(Path(__file__).parent.glob('*.py')):
        digest.update(p.name.encode()+p.read_bytes())
    settings = config.public()
    for key in ('mode','database','live_enabled','validation_database'):
        settings.pop(key)
    digest.update(json.dumps(settings,sort_keys=True).encode())
    return digest.hexdigest()

def validate(path, expected_fingerprint):
    if not Path(path).is_file():
        return dict(passed=False, reasons=['No testnet database exists'], policy=POLICY)
    db = Store(path)
    trades = [t for t in db.trades() if t['mode']=='testnet' and t['status']=='CLOSED'
              and t.get('audit_verified') and t.get('protected') and t.get('fingerprint')==expected_fingerprint]
    opened = min((t['opened'] for t in trades), default=time.time())
    days = (time.time()-opened)/86400
    with db.connect() as conn:
        equities = [dict(r) for r in conn.execute('SELECT ts,value FROM equity WHERE ts>=? ORDER BY ts', (opened,))]
        failures = conn.execute("SELECT count(*) FROM events WHERE level='CRITICAL' AND ts>=?", (opened,)).fetchone()[0]
    gap = max([b['ts']-a['ts'] for a,b in zip(equities,equities[1:])]+[time.time()-equities[-1]['ts']] if equities else [float('inf')])
    net = sum(t.get('pnl',0) for t in trades)
    reasons = []
    if len(trades)<50: reasons.append('Need 50 exchange-audited closed testnet trades on this exact build/config')
    if days<7: reasons.append('Need at least 7 days of testnet operation')
    if gap>180: reasons.append('Testnet heartbeat continuity/freshness must be within 180 seconds')
    if failures: reasons.append('Critical failures occurred during the validation window')
    if db.get('halt') or db.trades(active=True): reasons.append('Testnet must be unhalted and flat at promotion')
    if net<=0: reasons.append('Net trade P&L after commissions must be positive')
    if not equities or equities[-1]['value']<=equities[0]['value']:
        reasons.append('Allocated equity including funding must increase')
    if db.get('config',{}).get('starting_capital')!=100:
        reasons.append('Validation must use a $100 allocation')
    return dict(passed=not reasons, reasons=reasons, policy=POLICY,
                trades=len(trades), days=round(days,3), net_fill_pnl=net,
                maximum_heartbeat_gap=gap if gap!=float('inf') else None,
                fingerprint=expected_fingerprint,
                warning='Operational gate, not proof of profitability or production safety')


def live_status(config):
    """Read-only configuration/validation status. Never authenticates or places orders."""
    import os
    report=validate(config.validation_database,fingerprint(config))
    credentials_present=all(bool(os.environ.get(k)) for k in ('BINANCE_LIVE_KEY','BINANCE_LIVE_SECRET'))
    reasons=list(report['reasons'])
    if not config.live_enabled:reasons.insert(0,'Live configuration is disabled')
    if not credentials_present:reasons.append('Live API credentials are not configured locally')
    return dict(enabled=config.live_enabled,validation_passed=report['passed'],
                credentials_present=credentials_present,eligible_for_preflight=not reasons,
                reasons=reasons,validation=report,
                note='Credential presence is not authentication; startup also verifies account state and allocation.')
