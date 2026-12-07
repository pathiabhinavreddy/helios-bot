import argparse
import fcntl
import json
import os
import signal
import sys
import time
from pathlib import Path
from .config import Config
from .engine import Engine
from .env import load_dotenv
from .storage import Store
from .server import serve
from .validation import fingerprint,validate,live_status


def dashboard_error(error, port):
    import errno
    if error.errno == errno.EADDRINUSE:
        print(f'Dashboard port {port} is already in use. Another Helios engine or dashboard may still be running, even if STOPPED. Check it before starting another engine. For a separate read-only dashboard use --port {port+1}.', file=sys.stderr)
    else:
        print(f'Dashboard could not bind to 127.0.0.1:{port} (OS error {error.errno}).', file=sys.stderr)
    return 2


def main():
    load_dotenv()
    p = argparse.ArgumentParser(description='Helios USD-M autonomous trading research system')
    p.add_argument('command',choices=['start','stop','run','dashboard','validate','status','check'])
    p.add_argument('--config')
    p.add_argument('--port',type=int,default=8765)
    p.add_argument('--steps',type=int,default=0,help='Finite steps for demo/testing; 0 means continuous')
    p.add_argument('--no-dashboard',action='store_true')
    args = p.parse_args()
    c = Config.load(args.config)
    if args.command=='validate':
        report = validate(c.validation_database,fingerprint(c))
        print(json.dumps(report,indent=2,allow_nan=False))
        return 0 if report['passed'] else 2
    if args.command=='dashboard':
        try:serve(c.database,args.port)
        except OSError as error:return dashboard_error(error,args.port)
        return 0
    if args.command=='check':
        if c.mode in ('demo', 'paper'):
            print(f"Mode '{c.mode}' runs with synthetic or public data and does not require API keys.")
            return 0
        prefix = 'BINANCE_LIVE' if c.mode == 'live' else 'BINANCE_TESTNET'
        key = os.environ.get(prefix + '_KEY')
        secret = os.environ.get(prefix + '_SECRET')
        if not key or not secret:
            print(f"Missing credentials: {prefix}_KEY and {prefix}_SECRET must be set in .env or environment.")
            return 1
        from .exchange import Binance, ExchangeError
        ex = Binance(c.mode)
        try:
            print(f"Connecting to {ex.base} to verify credentials...")
            ex.sync()
            acc = ex.account()
            usdt = next((a for a in acc.get('assets', []) if a.get('asset') == 'USDT'), None)
            balance = usdt.get('walletBalance', '0') if usdt else '0'
            print("✓ Successfully authenticated with Binance USD-M Futures!")
            print(f"  Mode: {c.mode.upper()}")
            print(f"  Can Trade: {acc.get('canTrade')}")
            print(f"  USDT Wallet Balance: {balance}")
            return 0
        except ExchangeError as e:
            print(f"✗ Connection failed: {e}")
            return 1
    if args.command in ('run','start') and c.mode=='live':
        readiness=live_status(c)
        if not readiness['eligible_for_preflight']:
            print('Live startup blocked before dashboard or exchange initialization:',file=sys.stderr)
            for reason in readiness['reasons']:print('  - '+reason,file=sys.stderr)
            print('Use config.testnet.json for demo-account trading. Do not run a second engine against the same account.',file=sys.stderr)
            return 2
    db = Store(c.database)
    if args.command=='status':
        print(json.dumps(db.snapshot()['status'],indent=2))
        return 0
    if args.command=='stop':
        db.queue_engine_control('stop')
        print('Stop requested: new entries paused. Existing positions retain SL/TP; keep the engine running to monitor or use Close at market.')
        return 0
    # OS releases flock after crashes; one writer process per database.
    lock = open(c.database+'.lock','a+')
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        if args.command=='start':
            db.queue_engine_control('start')
            print('Start requested from the running engine; account/risk reconciliation must pass before entries resume.')
            return 0
        p.error('An engine already owns this database')
    if args.command=='start':db.queue_engine_control('start')
    engine = Engine(c)
    server = None
    stopped = False
    def stop(signum,frame):
        nonlocal stopped
        stopped = True
    signal.signal(signal.SIGINT,stop)
    signal.signal(signal.SIGTERM,stop)
    exits=(f'fixed price TP +{c.take_profit_fraction*100:.3f}% / SL -{c.stop_loss_fraction*100:.3f}%' if c.exit_policy=='fixed_price' else f'minimum net reward/risk {c.reward_ratio}:1')
    if c.adaptive_calculator:exits='adaptive ATR/structure stop and cost-adjusted target'
    risk_label=f"fixed ${c.risk_usdt:.2f} risk" if c.risk_usdt>0 else 'risk ceiling 1%'
    print(f'HELIOS | {c.mode.upper()} | allocation ${c.starting_capital:.2f} | {risk_label} | adaptive leverage up to {c.leverage}x | {exits}',flush=True)
    try:
        if not args.no_dashboard:
            try:server = serve(c.database,args.port,background=True,controls=True)
            except OSError as error:return dashboard_error(error,args.port)
            print(f'Dashboard: http://127.0.0.1:{args.port}',flush=True)
        count = 0
        while not stopped:
            try:
                engine.step()
            except Exception as e:
                engine.fail(e)
                print('Engine stopped: '+str(e)+'; dashboard remains available for Start/Stop.',file=sys.stderr,flush=True)
            count += 1
            if args.steps and count>=args.steps:
                break
            end = time.monotonic()+c.poll_seconds
            while time.monotonic()<end and not stopped:
                time.sleep(.2)
        # Graceful stop always flattens; a bounded demo run remains viewable in SQLite.
        if stopped or engine.executor.real:
            engine.risk.halt('Process shutdown requested')
            if engine.executor.real and not engine.db.get('emergency_attempted'):
                engine.db.set('emergency_attempted',True)
                engine.executor.emergency()
            else:
                engine.executor.mark_simulated(engine.markets,force=True)
            engine.publish('STOPPED')
        return 0
    finally:
        if server:
            server.shutdown()
            server.server_close()
        lock.close()

if __name__=='__main__':
    sys.exit(main())
