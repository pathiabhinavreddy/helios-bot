"""Public, read-only dashboard feeds, independent of the order/strategy adapters.
No API keys, signatures or order endpoints. Futures mainnet and demo never mix.
"""
from collections import OrderedDict
from copy import deepcopy
import json
import math
import re
import ssl
import threading
import time
from urllib.request import Request, urlopen
from .data import NAMES

DISPLAY_SYMBOLS={name+'USDT' for name in NAMES}

SOURCES = {
    'mainnet': ('https://fapi.binance.com', 'wss://fstream.binance.com', 'Binance USD-M Futures · MAINNET'),
    'testnet': ('https://demo-fapi.binance.com', 'wss://demo-fstream.binance.com', 'Binance USD-M Futures · TESTNET'),
}

def valid_symbol(symbol):
    return isinstance(symbol,str) and re.fullmatch(r'[A-Z0-9]{2,24}USDT',symbol) is not None


def positive(value):
    result=float(value)
    if not math.isfinite(result) or result<=0:raise ValueError('Invalid price')
    return result


class MarketFeed:
    def __init__(self, clock=time.time, indicator_settings=None):
        self.clock=clock
        settings=indicator_settings or {}
        self.interval=settings.get('interval','1m')
        if self.interval not in ('1m','5m'):raise ValueError('Invalid chart interval')
        self.history_bars=settings.get('history_bars',1500)
        self.indicator_parameters=dict(trama_length=settings.get('trama_length',99),
            trend_length=settings.get('trend_length',14),slope_mult=settings.get('trend_slope_mult',1.0),
            slope_method=settings.get('trend_slope_method','Atr'))
        self.lock=threading.RLock()
        self.stop=threading.Event()
        self.threads=[]
        self.connections={}
        self.sources={source:dict(quotes={},charts={},watched=OrderedDict([('BTCUSDT',clock())]),
                    chart_seeded={},connected=False,last_event=0,last_rest=0,error=None)
                    for source in SOURCES}

    def start(self):
        for source in SOURCES:
            for target in (self._stream,self._rest):
                thread=threading.Thread(target=target,args=(source,),daemon=True)
                thread.start();self.threads.append(thread)
        return self

    def close(self):
        self.stop.set()
        with self.lock:connections=list(self.connections.values())
        for conn in connections:
            try:conn.close()
            except Exception:pass
        for thread in self.threads:thread.join(timeout=.2)

    def _watch(self,source,symbol):
        if source not in SOURCES or not valid_symbol(symbol):raise ValueError('Invalid market selection')
        state=self.sources[source]
        state['watched'][symbol]=self.clock()
        state['watched'].move_to_end(symbol)
        while len(state['watched'])>4:state['watched'].popitem(last=False)

    def _quote(self,source,symbol,field,value,exchange_ms,transport):
        if not valid_symbol(symbol):return
        value=positive(value)
        state=self.sources[source]
        quote=state['quotes'].setdefault(symbol,{})
        stamp=int(exchange_ms)
        if stamp>self.clock()*1000+10000:raise ValueError('Future market timestamp')
        # A mini ticker is slower than the selected symbol's aggregate-trade stream.
        if field=='last' and transport=='websocket-ticker' and self.clock()-quote.get('trade_received',0)<3:return
        if stamp<quote.get(field+'_time',0):return
        quote.update({field:value,field+'_time':stamp,field+'_received':self.clock(),field+'_transport':transport})
        if transport=='websocket-trade':quote['trade_received']=self.clock()

    def ingest(self,source,payload):
        """Pure message handling; testable without network or credentials."""
        if source not in SOURCES:raise ValueError('Invalid source')
        data=payload.get('data',payload) if isinstance(payload,dict) else payload
        events=data if isinstance(data,list) else [data]
        with self.lock:
            for event in events:
                kind=event.get('e');symbol=event.get('s','')
                if not valid_symbol(symbol):continue
                if kind=='aggTrade':
                    self._quote(source,symbol,'last',event['p'],event.get('T',event['E']),'websocket-trade')
                elif kind in ('24hrMiniTicker','24hrTicker'):
                    self._quote(source,symbol,'last',event['c'],event['E'],'websocket-ticker')
                elif kind=='markPriceUpdate':
                    self._quote(source,symbol,'mark',event['p'],event['E'],'websocket-mark')
                elif kind=='kline':
                    k=event['k']
                    if k.get('i')!=self.interval:continue
                    bar=dict(ts=int(k['t']),close_ts=int(k['T']),open=positive(k['o']),
                             high=positive(k['h']),low=positive(k['l']),close=positive(k['c']),
                             volume=float(k['v']),closed=bool(k['x']),event_ms=int(event['E']))
                    self._bar(source,symbol,bar)
                else:continue
                self.sources[source]['last_event']=self.clock()

    def _bar(self,source,symbol,bar):
        if not all(math.isfinite(bar[k]) for k in ('open','high','low','close','volume')):
            raise ValueError('Invalid candle')
        if bar['low']>min(bar['open'],bar['close']) or bar['high']<max(bar['open'],bar['close']):
            raise ValueError('Invalid candle range')
        bars=self.sources[source]['charts'].setdefault(symbol,{})
        if bar['event_ms']<bars.get(bar['ts'],{}).get('event_ms',0):return
        bars[bar['ts']]=bar
        for stamp in sorted(bars)[:-self.history_bars]:del bars[stamp]

    def _get(self,source,path,params=''):
        # Hosts and paths are supplied by this module, never by browser input.
        url=SOURCES[source][0]+path+('?' + params if params else '')
        with urlopen(Request(url,headers={'User-Agent':'Helios-Public-Display/1.0'}),timeout=5) as response:
            return json.load(response)

    def _stream(self,source):
        try:from websockets.sync.client import connect
        except ImportError:
            with self.lock:self.sources[source]['error']='WebSocket dependency unavailable; REST fallback'
            return
        delay=1
        while not self.stop.is_set():
            try:
                url=SOURCES[source][1]+'/market/stream?streams=!miniTicker@arr/!markPrice@arr@1s'
                with connect(url,ssl=ssl.create_default_context(),open_timeout=7,
                             close_timeout=1,max_size=8*1024*1024) as conn:
                    with self.lock:
                        self.connections[source]=conn
                        self.sources[source].update(connected=True,error=None)
                    current=set();request_id=0;delay=1
                    while not self.stop.is_set():
                        with self.lock:desired=set(self.sources[source]['watched'])
                        for method,names in (('UNSUBSCRIBE',current-desired),('SUBSCRIBE',desired-current)):
                            if names:
                                request_id+=1
                                streams=[s.lower()+suffix for s in sorted(names) for suffix in ('@aggTrade','@kline_'+self.interval)]
                                conn.send(json.dumps(dict(method=method,params=streams,id=request_id)))
                        current=desired
                        try:raw=conn.recv(timeout=1)
                        except TimeoutError:continue
                        payload=json.loads(raw)
                        if isinstance(payload,dict) and 'code' in payload:
                            raise ValueError('Market stream subscription rejected')
                        self.ingest(source,payload)
            except Exception as error:
                with self.lock:
                    self.sources[source].update(connected=False,error='WebSocket disconnected: '+type(error).__name__)
            finally:
                with self.lock:
                    self.connections.pop(source,None)
                    self.sources[source]['connected']=False
            self.stop.wait(delay);delay=min(30,delay*2)

    def _rest(self,source):
        """Bootstrap charts and quotes; recover missing bars and provide labeled fallback."""
        last_quotes=0
        while not self.stop.is_set():
            try:
                with self.lock:
                    state=self.sources[source]
                    streaming=state['connected'] and self.clock()-state['last_event']<5
                    need_quotes=not state['quotes'] or (not streaming and self.clock()-last_quotes>=3)
                    watched=list(state['watched'])
                if need_quotes:
                    prices=self._get(source,'/fapi/v2/ticker/price')
                    marks=self._get(source,'/fapi/v1/premiumIndex')
                    with self.lock:
                        for quote in prices:
                            self._quote(source,quote['symbol'],'last',quote['price'],quote['time'],'rest')
                        for mark in marks:
                            self._quote(source,mark['symbol'],'mark',mark['markPrice'],mark['time'],'rest')
                        state['last_rest']=self.clock();last_quotes=self.clock()
                for symbol in watched:
                    with self.lock:
                        due=self.clock()-state['chart_seeded'].get(symbol,0)>30
                    if not due:continue
                    started=int(self.clock()*1000)
                    rows=self._get(source,'/fapi/v1/klines',f'symbol={symbol}&interval={self.interval}&limit={self.history_bars}')
                    with self.lock:
                        for r in rows:
                            self._bar(source,symbol,dict(ts=int(r[0]),close_ts=int(r[6]),
                                open=positive(r[1]),high=positive(r[2]),low=positive(r[3]),close=positive(r[4]),
                                volume=float(r[5]),closed=int(r[6])<started,event_ms=started))
                        state['chart_seeded'][symbol]=self.clock()
            except Exception as error:
                with self.lock:self.sources[source]['error']='Market REST unavailable: '+type(error).__name__
                self.stop.wait(30 if getattr(error,'code',None) in (418,429) else 5)
            self.stop.wait(1)

    def snapshot(self,source='mainnet',symbol='BTCUSDT'):
        now=self.clock()
        with self.lock:
            self._watch(source,symbol)
            state=self.sources[source]
            quotes=deepcopy({k:v for k,v in state['quotes'].items() if k in DISPLAY_SYMBOLS or k==symbol})
            for q in quotes.values():
                q['last_age_seconds']=max(0,now-q.get('last_time',0)/1000)
                q['mark_age_seconds']=max(0,now-q.get('mark_time',0)/1000)
                q['last_stale']=q['last_age_seconds']>10
                q['mark_stale']=q['mark_age_seconds']>10
            streaming=state['connected'] and now-state['last_event']<5
            result=dict(interval=self.interval,source=source,label=SOURCES[source][2],symbol=symbol,quotes=quotes,
                        candles=deepcopy([b for _,b in sorted(state['charts'].get(symbol,{}).items())]),
                        transport='websocket' if streaming else 'rest-fallback',
                        connected=streaming,last_event=state['last_event'],last_rest=state['last_rest'],
                        error=state['error'],server_time=now,
                        note='Display only. Execution and strategy use the configured bot market.')

        # Execution indicators use closed bars. Keep forming display candles out
        # of confirmations and signal markers; leave their overlays undefined.
        from .luxalgo import adaptive_series
        closed=[bar for bar in result['candles'] if bar.get('closed')]
        calculated=adaptive_series(closed,**self.indicator_parameters)
        overlays={v['ts']:v for v in calculated}
        keys=('trama','trend_upper','trend_lower','upper_break','lower_break','pivot_high','pivot_low')
        for bar in result['candles']:
            indicator=overlays.get(bar['ts'],{})
            for key in keys:bar[key]=indicator.get(key)
        result['candles']=result['candles'][-120:]
        return result
