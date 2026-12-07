"""Minimal USD-M REST adapter. Never retries order mutations automatically."""
import hashlib
import hmac
import json
import os
import time
import threading
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError
from .env import load_dotenv

class ExchangeError(RuntimeError):
    def __init__(self,message,ambiguous=True,code=None,retryable=False):
        super().__init__(message)
        self.ambiguous=ambiguous
        self.code=code
        self.retryable=retryable

class MarketDataUnavailable(ExchangeError):
    """Exhausted transient public price read; no order outcome is ambiguous."""

class ProtectionReadUnavailable(ExchangeError):
    """Protection read outage, distinct from a confirmed missing/rejected order."""

ERROR_LABELS={-2015:'API key, IP, or permissions rejected',-2019:'Insufficient margin',
              -1111:'Quantity or price precision rejected',-4164:'Minimum notional rejected',
              -1021:'Timestamp rejected',-1022:'Signature rejected',-4061:'Position mode mismatch'}

class Binance:
    def __init__(self, mode):
        load_dotenv()
        self.base = 'https://demo-fapi.binance.com' if mode == 'testnet' else 'https://fapi.binance.com'
        prefix = 'BINANCE_LIVE' if mode == 'live' else 'BINANCE_TESTNET'
        self.key = os.environ.get(prefix+'_KEY', '')
        self.secret = os.environ.get(prefix+'_SECRET', '')
        self.offset = 0
        self.last_request = 0
        self.weight = 0
        self.mode = mode
        self.rate_lock = threading.Lock()
        self.bracket_cache={}
        self.read_retries=0

    def request(self, method, path, params=None, signed=False):
        transport_retries = 0
        clock_retried = False
        while True:
            try:
                return self._request_once(method, path, params, signed)
            except ExchangeError as error:
                if method != 'GET':
                    raise
                if signed and error.code == -1021 and not clock_retried:
                    self.sync()
                    clock_retried = True
                elif error.retryable and transport_retries < 2:
                    transport_retries += 1
                    time.sleep(.5 * transport_retries)
                else:
                    raise
                self.read_retries += 1

    def _request_once(self, method, path, params=None, signed=False):
        # Fixed pacing plus conservative exchange-reported weight guard.
        with self.rate_lock:
            delay = .12 - (time.monotonic()-self.last_request)
            if delay > 0:time.sleep(delay)
            self.last_request=time.monotonic()
        data = dict(params or {})
        headers = {'User-Agent': 'Helios/0.1', 'Content-Type': 'application/x-www-form-urlencoded'}
        if signed:
            if not self.key or not self.secret:
                raise ExchangeError('Missing API credentials in environment')
            data.update(timestamp=int(time.time()*1000)+self.offset, recvWindow=5000)
            headers['X-MBX-APIKEY'] = self.key
        query = urlencode(data)
        if signed:
            query += '&signature='+hmac.new(self.secret.encode(), query.encode(), hashlib.sha256).hexdigest()
        url = self.base+path
        body = None
        if method == 'GET' or method == 'DELETE':
            url += '?'+query if query else ''
        else:
            body = query.encode()
        try:
            with urlopen(Request(url, data=body, headers=headers, method=method), timeout=7) as response:
                self.weight = int(response.headers.get('X-MBX-USED-WEIGHT-1M', '0'))
                result = json.load(response)
                if self.weight >= 1800 and method == 'GET' and not signed:
                    raise ExchangeError('API request weight safety threshold reached')
                return result
        except HTTPError as e:
            # Only a numeric API code and canned label are exposed. Never include
            # signed URLs, headers, server-echoed parameters, or credentials.
            try:
                code=json.loads(e.read()).get('code')
                if not isinstance(code,int):code=None
            except (ValueError,AttributeError):code=None
            finally:e.close()
            ambiguous=method!='GET' and (e.code>=500 or e.code==408)
            label=ERROR_LABELS.get(code,'API request rejected')
            detail=f'Binance {method} {path}: HTTP {e.code}, API {code}: {label}'
            if ambiguous:detail+='; write outcome unknown, reconcile before retrying'
            raise ExchangeError(detail,ambiguous=ambiguous,code=code,
                retryable=method=='GET' and (e.code==408 or 500<=e.code<=599)
                and code not in (-2015,-2019,-1111,-4164,-1021,-1022,-4061,-1003)) from None
        except (URLError, TimeoutError, OSError, ValueError) as error:
            reason=getattr(error,'reason',error)
            if type(reason).__name__=='SSLCertVerificationError':detail='TLS certificate verification failed; check SSL_CERT_FILE'
            else:detail='transport/JSON failure'
            ambiguous=method!='GET'
            suffix='; write outcome unknown, reconcile before retrying' if ambiguous else '; read failed'
            raise ExchangeError(f'Binance {method} {path}: {detail}'+suffix,ambiguous=ambiguous,
                retryable=method=='GET' and type(reason).__name__!='SSLCertVerificationError') from None

    def sync(self):
        for _ in range(3):
            started = time.monotonic()
            before = time.time() * 1000
            response = self.request('GET', '/fapi/v1/time')
            after = time.time() * 1000
            elapsed = (time.monotonic() - started) * 1000
            # A delayed response or a retry can make the midpoint estimate unreliable.
            if elapsed > 1000 or abs(after - before - elapsed) > 100:
                continue
            server = response.get('serverTime') if isinstance(response, dict) else None
            if type(server) is not int or server <= 0:
                raise ExchangeError('Invalid Binance server time', ambiguous=False)
            offset = round(server - (before + after) / 2)
            if abs(offset) > 5000:
                raise ExchangeError('System clock differs from Binance by more than 5 seconds', ambiguous=False)
            self.offset = offset
            return
        raise ExchangeError('Binance clock sync samples were too slow or unstable', ambiguous=False)

    def info(self):
        return self.request('GET', '/fapi/v1/exchangeInfo')

    def tickers(self):
        return self.request('GET', '/fapi/v1/ticker/24hr')

    def candles(self, symbol, interval='1m', limit=700):
        rows = self.market_request('/fapi/v1/klines', dict(symbol=symbol, interval=interval, limit=limit))
        now = time.time()*1000+self.offset
        return [dict(ts=int(r[0]), open=float(r[1]), high=float(r[2]), low=float(r[3]),
                     close=float(r[4]), volume=float(r[5]), close_ts=int(r[6]))
                for r in rows if int(r[6]) < now]

    def market_request(self,path,params=None):
        try:return self.request('GET',path,params)
        except ExchangeError as error:
            if error.retryable:
                raise MarketDataUnavailable(f'Binance GET {path}: temporary public price data unavailable',ambiguous=False,retryable=True) from None
            raise

    def market(self, symbol):
        book = self.market_request('/fapi/v1/ticker/bookTicker', dict(symbol=symbol))
        mark = self.market_request('/fapi/v1/premiumIndex', dict(symbol=symbol))
        market=self._market_values(book,mark)
        if market['book_age_seconds']>15:
            depth=self.market_request('/fapi/v1/depth',dict(symbol=symbol,limit=5))
            if not depth.get('bids') or not depth.get('asks'):raise ExchangeError('Empty execution order book')
            book=dict(bidPrice=depth['bids'][0][0],askPrice=depth['asks'][0][0],time=depth['E'])
        if market['mark_age_seconds']>15:
            mark=self.market_request('/fapi/v1/premiumIndex',dict(symbol=symbol))
        market=self._market_values(book,mark)
        market['quote_source']='targeted_rest'
        return market

    def _market_values(self,book,mark):
        import math
        bid,ask=float(book['bidPrice']),float(book['askPrice'])
        price,funding=float(mark['markPrice']),float(mark['lastFundingRate'])
        now=time.time()*1000+self.offset
        book_time,mark_time=float(book['time']),float(mark['time'])
        if not all(math.isfinite(v) for v in (bid,ask,price,funding,book_time,mark_time)) or min(bid,ask,price,book_time,mark_time)<=0 or bid>ask:
            raise ExchangeError('Invalid order book or mark price')
        book_age=(now-book_time)/1000;mark_age=(now-mark_time)/1000
        return dict(bid=bid,ask=ask,mark=price,spread_bps=(ask-bid)/((ask+bid)/2)*10000,
                    funding=funding,book_time=book_time,mark_time=mark_time,
                    book_age_seconds=book_age,mark_age_seconds=mark_age,
                    stale=book_age>15 or mark_age>15 or min(book_age,mark_age)<-5)

    def markets(self,symbols):
        books={r['symbol']:r for r in self.market_request('/fapi/v1/ticker/bookTicker')}
        marks={r['symbol']:r for r in self.market_request('/fapi/v1/premiumIndex')}
        output={}
        for symbol in symbols:
            try:output[symbol]=self._market_values(books[symbol],marks[symbol])
            except (KeyError,ValueError,ExchangeError):continue
        return output

    def account(self):
        return self.request('GET', '/fapi/v3/account', signed=True)

    def positions(self):
        return [p for p in self.request('GET', '/fapi/v3/positionRisk', signed=True)
                if float(p['positionAmt']) != 0]

    def open_orders(self):
        return self.request('GET', '/fapi/v1/openOrders', signed=True)

    def algos(self):
        result = self.request('GET', '/fapi/v1/openAlgoOrders', signed=True)
        return result if isinstance(result, list) else result.get('orders', [])

    def symbol_limits(self,symbol,preferred,notional):
        if symbol not in self.bracket_cache:
            rows=self.request('GET','/fapi/v1/leverageBracket',dict(symbol=symbol),True)
            row=rows[0] if isinstance(rows,list) else rows
            self.bracket_cache[symbol]=row['brackets']
        bracket=next((b for b in self.bracket_cache[symbol] if float(b['notionalFloor'])<=notional<float(b['notionalCap'])),None)
        if not bracket:raise ExchangeError('No supported leverage bracket for planned notional',ambiguous=False)
        return dict(leverage=min(preferred,int(bracket['initialLeverage'])),
                    maintenance_margin_rate=float(bracket['maintMarginRatio']),
                    max_symbol_notional=float(bracket['notionalCap']))

    def setup(self, symbol, leverage):
        # Dedicated account, one-way and single-asset modes required; never silently alter these.
        mode = self.request('GET', '/fapi/v1/positionSide/dual', signed=True)
        multi = self.request('GET', '/fapi/v1/multiAssetsMargin', signed=True)
        if mode['dualSidePosition'] or multi['multiAssetsMargin']:
            raise ExchangeError('One-way position mode and single-asset margin required')
        # Check margin mode first to avoid ignoring arbitrary errors from marginType mutation.
        rows = self.request('GET', '/fapi/v1/symbolConfig', dict(symbol=symbol), signed=True)
        if len(rows) != 1:
            raise ExchangeError('Symbol configuration missing')
        if rows[0]['marginType'].upper() != 'ISOLATED':
            self.request('POST', '/fapi/v1/marginType', dict(symbol=symbol, marginType='ISOLATED'), True)
        result=self.request('POST', '/fapi/v1/leverage', dict(symbol=symbol, leverage=leverage), True)
        if int(result.get('leverage',0))!=leverage:raise ExchangeError('Requested leverage not confirmed',ambiguous=False)
        return leverage

    def order(self, symbol, side, quantity, client_id, reduce=False):
        params = dict(symbol=symbol, side=side, type='MARKET', quantity=quantity,
                      newClientOrderId=client_id, newOrderRespType='RESULT')
        if reduce:
            params['reduceOnly'] = 'true'
        return self.request('POST', '/fapi/v1/order', params, True)

    def query_order(self, symbol, client_id):
        return self.request('GET', '/fapi/v1/order', dict(symbol=symbol, origClientOrderId=client_id), True)

    def query_algo(self,algo_id,client_id=None,symbol=None):
        def matches(row):
            return (str(row.get('algoId'))==str(algo_id) and
                    (not symbol or row.get('symbol')==symbol) and
                    (not client_id or row.get('clientAlgoId')==client_id))
        for attempt in range(3):
            transient=None
            lookups=[dict(algoId=algo_id)]
            if client_id:lookups.append(dict(clientAlgoId=client_id))
            for params in lookups:
                try:
                    row=self.request('GET','/fapi/v1/algoOrder',params,True)
                    if matches(row):return row
                except ExchangeError as error:
                    if error.retryable:transient=error
                    elif error.code!=-2013:raise
            try:rows=self.algos()
            except ExchangeError as error:
                if not error.retryable:raise
                transient=error;rows=[]
            for row in rows:
                if matches(row):return row
            if attempt<2:time.sleep(.25*(attempt+1))
        if transient:
            raise ProtectionReadUnavailable('Conditional protection read temporarily unavailable after ID/client-ID/open-order reconciliation',ambiguous=False,retryable=True) from None
        raise ExchangeError('Conditional protection visibility unresolved after ID/client-ID/open-order reconciliation',ambiguous=False,code=-2013)

    def protect(self, symbol, side, price, kind, client_id):
        return self.request('POST', '/fapi/v1/algoOrder', dict(
            symbol=symbol, side=side, algoType='CONDITIONAL', type=kind,
            triggerPrice=price, closePosition='true', workingType='MARK_PRICE',
            priceProtect='false', clientAlgoId=client_id), True)

    def cancel_algo(self, algo_id):
        return self.request('DELETE', '/fapi/v1/algoOrder', dict(algoId=algo_id), True)

    def fills(self, symbol, start):
        rows = self.request('GET', '/fapi/v1/userTrades',
                            dict(symbol=symbol, startTime=int(start*1000), limit=1000), True)
        if len(rows) >= 1000:
            raise ExchangeError('Fill history pagination required; refusing incomplete accounting')
        return rows
