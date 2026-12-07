import sqlite3
import json
import time
import uuid
from pathlib import Path
from contextlib import contextmanager

class Store:
    def __init__(self, path):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, ts REAL, level TEXT, message TEXT);
            CREATE TABLE IF NOT EXISTS candles(symbol TEXT, ts INTEGER, data TEXT,
                PRIMARY KEY(symbol,ts));
            CREATE TABLE IF NOT EXISTS signals(symbol TEXT PRIMARY KEY, ts REAL, data TEXT);
            CREATE TABLE IF NOT EXISTS trades(id TEXT PRIMARY KEY, mode TEXT, symbol TEXT,
                status TEXT, opened REAL, closed REAL, data TEXT);
            CREATE TABLE IF NOT EXISTS equity(id INTEGER PRIMARY KEY, ts REAL, value REAL);
            ''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, key, default=None):
        with self.connect() as db:
            row = db.execute('SELECT value FROM state WHERE key=?', (key,)).fetchone()
            return json.loads(row[0]) if row else default

    def set(self, key, value):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO state VALUES (?,?)', (key, json.dumps(value, allow_nan=False)))

    def event(self, level, message):
        with self.connect() as db:
            db.execute('INSERT INTO events(ts,level,message) VALUES (?,?,?)', (time.time(), level, message))

    def candle(self, symbol, candles):
        with self.connect() as db:
            db.executemany('INSERT OR IGNORE INTO candles VALUES (?,?,?)',
                           [(symbol, c['ts'], json.dumps(c)) for c in candles])

    def signal(self, symbol, signal):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO signals VALUES (?,?,?)',
                       (symbol, time.time(), json.dumps(signal, allow_nan=False)))

    def trade(self, trade):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO trades VALUES (?,?,?,?,?,?,?)',
                       (trade['id'], trade['mode'], trade['symbol'], trade['status'],
                        trade['opened'], trade.get('closed'), json.dumps(trade, allow_nan=False)))

    def trades(self, active=False):
        with self.connect() as db:
            rows = db.execute('SELECT data FROM trades ' +
                              ("WHERE status != 'CLOSED' " if active else '') + 'ORDER BY opened DESC').fetchall()
            return [json.loads(r[0]) for r in rows]

    def equity(self, value):
        with self.connect() as db:
            db.execute('INSERT INTO equity(ts,value) VALUES (?,?)', (time.time(), value))

    def queue_close(self,trade_id):
        key='manual_close:'+trade_id
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            existing=db.execute('SELECT value FROM state WHERE key=?',(key,)).fetchone()
            if existing:return json.loads(existing[0])
            row=db.execute('SELECT data FROM trades WHERE id=?',(trade_id,)).fetchone()
            if not row or json.loads(row[0])['status']!='OPEN':raise ValueError('Trade is not open')
            value=dict(trade_id=trade_id,status='PENDING',requested=time.time())
            db.execute('INSERT INTO state VALUES (?,?)',(key,json.dumps(value)))
        self.event('WARNING',trade_id+': manual close requested from local dashboard')
        return value

    def close_requests(self):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT value FROM state WHERE key LIKE 'manual_close:%'")]

    def queue_engine_control(self,action):
        if action not in ('start','stop'):raise ValueError('Unknown engine action')
        command=dict(id=uuid.uuid4().hex,action=action,status='PENDING',requested=time.time())
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('engine_command',json.dumps(command)))
            if action=='stop':db.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('entry_stopped','true'))
        self.event('WARNING','Engine '+action+' requested')
        return command

    def finish_engine_control(self,command):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute("SELECT value FROM state WHERE key='engine_command'").fetchone()
            if row and json.loads(row[0])['id']==command['id']:
                db.execute("UPDATE state SET value=? WHERE key='engine_command'",(json.dumps(command),))

    def snapshot(self, symbol=None):
        with self.connect() as db:
            events = [dict(r) for r in db.execute('SELECT * FROM events ORDER BY id DESC LIMIT 60')]
            signals = [dict(json.loads(r['data']), symbol=r['symbol']) for r in
                       db.execute('SELECT * FROM signals ORDER BY symbol')]
            eq = [dict(r) for r in db.execute('SELECT ts,value FROM equity ORDER BY id DESC LIMIT 1000')][::-1]
            symbol = symbol or (signals[0]['symbol'] if signals else 'BTCUSDT')
            cs = [json.loads(r[0]) for r in db.execute(
                'SELECT data FROM candles WHERE symbol=? ORDER BY ts DESC LIMIT 120', (symbol,))][::-1]
        return dict(status=self.get('status', {}), config=self.get('config', {}),
                    risk=self.get('risk', {}), portfolio=self.get('portfolio', {}), events=events, signals=signals,
                    trades=self.trades()[:100], equity=eq, candles=cs, symbol=symbol)
