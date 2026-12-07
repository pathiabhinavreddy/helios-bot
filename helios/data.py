import math
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

NAMES = 'BTC ETH SOL BNB XRP DOGE ADA AVAX LINK DOT LTC BCH SUI NEAR APT OP ARB ATOM FIL ETC UNI AAVE TRX XLM HBAR INJ TIA SEI RUNE WIF PEPE TON ICP ALGO VET FET IMX GRT LDO CRV ENS SAND MANA MKR QNT EOS THETA IOTA ZEC DASH'.split()

class Collector:
    def __init__(self, exchange, config):
        self.exchange, self.c = exchange, config
        self.symbols = []
        self.rules = {}
        self.histories = {}
        self.random = random.Random(17)
        self.demo_tick = 0
        self.interval_ms=config.interval_ms

    def initialize(self):
        if self.c.mode == 'demo':
            self.symbols = [n+'USDT' for n in NAMES[:self.c.pair_count]]
            end = int(time.time()*1000//self.interval_ms)*self.interval_ms-self.interval_ms
            for j,s in enumerate(self.symbols):
                base = [68000, 2500, 160, 600, .6, .15][j%6]
                cs = []
                price = base
                for i in range(self.c.history_bars):
                    price, bar = self._bar(price, end-(self.c.history_bars-1-i)*self.interval_ms, i, j)
                    cs.append(bar)
                self.histories[s] = cs
                self.rules[s] = dict(step='0.000001', min_qty='0.000001', max_qty='100000000',
                                     tick=str(base*.000001), min_notional=5.0)
            return
        self.exchange.sync()
        info = self.exchange.info()
        eligible = {s['symbol']:s for s in info['symbols'] if s['status']=='TRADING'
                    and s['contractType']=='PERPETUAL' and s['quoteAsset']=='USDT'
                    and s['marginAsset']=='USDT' and s['baseAsset'] in NAMES}
        volumes = sorted(self.exchange.tickers(), key=lambda r:float(r['quoteVolume']), reverse=True)
        self.symbols = [r['symbol'] for r in volumes if r['symbol'] in eligible][:self.c.pair_count]
        if len(self.symbols) < 20:
            raise RuntimeError('Fewer than 20 eligible liquid crypto perpetuals')
        for s in self.symbols:
            fs = {f['filterType']:f for f in eligible[s]['filters']}
            lot = fs['MARKET_LOT_SIZE']
            # Both LOT_SIZE and MARKET_LOT_SIZE must pass; USD-M typically shares stepSize.
            from decimal import Decimal
            a,b = fs['LOT_SIZE'], lot
            steps = [Decimal(a['stepSize']),Decimal(b['stepSize'])]
            step = max(steps)
            if min(steps)>0 and step % min(steps):
                raise RuntimeError('Unsupported incompatible quantity grids')
            self.rules[s] = dict(step=str(step), min_qty=str(max(Decimal(a['minQty']),Decimal(b['minQty']))),
                                 max_qty=str(min(Decimal(a['maxQty']),Decimal(b['maxQty']))),
                                 tick=fs['PRICE_FILTER']['tickSize'],
                                 min_notional=float(fs.get('MIN_NOTIONAL', {}).get('notional', 0)))

        self.refresh(force=True)

    def refresh(self,force=False):
        if self.c.mode=='demo':return
        now=time.time()*1000+self.exchange.offset
        expected_end=int(now//self.interval_ms)*self.interval_ms-1
        due=[s for s in self.symbols if force or not self.histories.get(s) or self.histories[s][-1]['close_ts']<expected_end]
        if not due:return
        def fetch(symbol):
            cached=self.histories.get(symbol,[])
            missing=max(1,int((expected_end-cached[-1]['close_ts'])//self.interval_ms)) if cached else self.c.history_bars
            rows=self.exchange.candles(symbol,self.c.interval,min(self.c.history_bars,missing+2) if cached else self.c.history_bars)
            merged={bar['ts']:bar for bar in cached}
            merged.update({bar['ts']:bar for bar in rows})
            return symbol,[bar for _,bar in sorted(merged.items())][-self.c.history_bars:]
        pool=ThreadPoolExecutor(max_workers=4)
        futures=[pool.submit(fetch,s) for s in due]
        try:
            for future in as_completed(futures):
                symbol,bars=future.result()
                self.histories[symbol]=bars
        finally:pool.shutdown(wait=True,cancel_futures=True)

    def markets(self):
        return {s:self.market(s) for s in self.symbols} if self.c.mode=='demo' else self.exchange.markets(self.symbols)

    def _bar(self, price, ts, i, j):
        move = .0015*math.sin(i/12+j)+self.random.gauss(0,.0017)
        end = price*(1+move)
        wiggle = price*.0015
        return end, dict(ts=ts, open=price, high=max(price,end)+wiggle,
                         low=min(price,end)-wiggle, close=end, volume=self.random.uniform(100,5000),
                         close_ts=ts+self.interval_ms-1)

    def advance_demo(self):
        self.demo_tick += 1
        # Accelerated synthetic history; deliberately separate from wall-clock trading.
        for j,s in enumerate(self.symbols):
            cs = self.histories[s]
            _,bar = self._bar(cs[-1]['close'], cs[-1]['ts']+self.interval_ms, self.c.history_bars+self.demo_tick, j)
            self.histories[s] = (cs+[bar])[-self.c.history_bars:]

    def candles(self, symbol):
        return self.histories.get(symbol) or self.exchange.candles(symbol,self.c.interval)

    def market(self, symbol):
        if self.c.mode != 'demo':
            return self.exchange.market(symbol)
        p = self.histories[symbol][-1]['close']
        return dict(bid=p*.9999, ask=p*1.0001, mark=p, spread_bps=2, funding=0)
