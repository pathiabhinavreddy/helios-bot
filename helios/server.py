"""Loopback monitoring with origin/token protected queued manual closes."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from pathlib import Path
import json
import threading
import time
import secrets
from .storage import Store

class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    market_feed = None

    def server_close(self):
        if self.market_feed:
            self.market_feed.close()
            self.market_feed=None
        super().server_close()

def serve(database, port=8765, background=False, controls=False):
    store = Store(database)
    static = Path(__file__).parent/'static'
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_POST(self):
            origin=self.headers.get('Origin','')
            allowed={f'http://127.0.0.1:{server.server_port}',f'http://localhost:{server.server_port}'}
            host=self.headers.get('Host','')
            if not controls or origin not in allowed or 'http://'+host not in allowed or not secrets.compare_digest(self.headers.get('X-Helios-Token',''),server.control_token):
                self.send_error(403);return
            if self.path not in ('/api/close','/api/engine'):self.send_error(404);return
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=1024 or self.headers.get('Content-Type','').split(';')[0]!='application/json':raise ValueError()
                payload=json.loads(self.rfile.read(length))
                if not isinstance(payload,dict):raise ValueError()
                status=store.get('status',{})
                if time.time()-status.get('updated',0)>30 and not (self.path=='/api/engine' and payload.get('action')=='stop'):
                    raise ValueError('Engine heartbeat is old; close through Binance or restore the engine')
                if self.path=='/api/engine':command=store.queue_engine_control(payload['action'])
                else:
                    trade_id=payload['trade_id']
                    if not isinstance(trade_id,str) or not 1<=len(trade_id)<=64:raise ValueError()
                    command=store.queue_close(trade_id)
            except (ValueError,KeyError,TypeError,json.JSONDecodeError):
                self.send_error(409,'Invalid request, trade not open, or engine unavailable');return
            data=json.dumps(command).encode()
            self.send_response(202);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
        def do_GET(self):
            host = self.headers.get('Host','').split(':')[0]
            if host not in ('127.0.0.1','localhost'):
                self.send_error(403)
                return
            path = urlparse(self.path)
            if path.path in ('/api/state','/api/market'):
                from .marketdata import valid_symbol
                query=parse_qs(path.query)
                symbol=query.get('symbol',['BTCUSDT'])[0]
                source=query.get('source',['mainnet'])[0]
                if source not in ('mainnet','testnet') or not valid_symbol(symbol):
                    self.send_error(400)
                    return
                market=server.market_feed.snapshot(source,symbol) if server.market_feed else None
                if path.path=='/api/market':
                    result=market or dict(source='synthetic',quotes={},candles=[],symbol=symbol)
                else:
                    result=store.snapshot(symbol)
                    result['controls']=dict(enabled=controls,token=server.control_token if controls else None,commands=store.close_requests(),engine_command=store.get('engine_command'))
                    result['market']=market
                    if time.monotonic()-getattr(server,'live_checked',0)>10:
                        from .config import Config
                        from .validation import live_status
                        live_path=Path('config.live.json')
                        if live_path.is_file():
                            try:server.live_readiness=live_status(Config.load(live_path))
                            except (ValueError,OSError):server.live_readiness=dict(enabled=False,reasons=['Live configuration is unavailable'])
                        else:server.live_readiness=dict(enabled=False,reasons=['No live configuration'])
                        server.live_checked=time.monotonic()
                    result['live_readiness']=getattr(server,'live_readiness',{})
                data=json.dumps(result,allow_nan=False).encode()
                kind='application/json'
            elif path.path in ('/','/app.js','/style.css'):
                name = 'index.html' if path.path=='/' else path.path[1:]
                data = (static/name).read_bytes()
                kind = {'index.html':'text/html','app.js':'text/javascript','style.css':'text/css'}[name]
            elif path.path=='/health':
                data = b'{"ok":true}'
                kind = 'application/json'
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type',kind+'; charset=utf-8')
            self.send_header('Content-Length',str(len(data)))
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(data)
    server = LocalServer(('127.0.0.1',port),Handler)
    server.control_token=secrets.token_urlsafe(32)
    if store.get('config',{}).get('mode') in ('testnet','live','paper'):
        from .marketdata import MarketFeed
        server.market_feed=MarketFeed(indicator_settings=store.get('config',{})).start()
    if background:
        threading.Thread(target=server.serve_forever,daemon=True).start()
    else:
        print(f'Dashboard: http://127.0.0.1:{port}',flush=True)
        try: server.serve_forever()
        finally: server.server_close()
    return server
