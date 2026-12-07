import json
import unittest
from unittest.mock import patch
from urllib.request import urlopen
from urllib.error import HTTPError
from test_system import Fixture
from helios.marketdata import MarketFeed,valid_symbol
from helios.server import serve

class FeedTests(unittest.TestCase):
    def setUp(self):self.now=1000;self.feed=MarketFeed(clock=lambda:self.now)
    def trade(self,source='mainnet',price='100',stamp=1000000):
        self.feed.ingest(source,dict(e='aggTrade',s='BTCUSDT',E=stamp,T=stamp,p=price))
    def kline(self,start=900000,stamp=1000000,closed=False,close='101'):
        return dict(e='kline',s='BTCUSDT',E=stamp,k=dict(i='1m',t=start,T=start+299999,o='100',h='105',l='99',c=close,v='5',x=closed))
    def test_sources_never_mix(self):
        self.trade(price='100');self.trade('testnet','110')
        self.assertEqual(self.feed.snapshot()['quotes']['BTCUSDT']['last'],100)
        self.assertEqual(self.feed.snapshot('testnet')['quotes']['BTCUSDT']['last'],110)
    def test_last_and_mark_are_distinct(self):
        self.trade();self.feed.ingest('mainnet',dict(e='markPriceUpdate',s='BTCUSDT',E=1000000,p='99.8'))
        q=self.feed.snapshot()['quotes']['BTCUSDT'];self.assertEqual(q['last'],100);self.assertEqual(q['mark'],99.8)
    def test_out_of_order_last_not_applied(self):
        self.trade(price='102');self.trade(price='98',stamp=999000)
        self.assertEqual(self.feed.snapshot()['quotes']['BTCUSDT']['last'],102)
    def test_stale_trade_explicit(self):
        self.trade();self.now=1011
        self.assertTrue(self.feed.snapshot()['quotes']['BTCUSDT']['last_stale'])
        self.assertEqual(self.feed.snapshot()['quotes']['BTCUSDT']['last_age_seconds'],11)
    def test_no_invented_quote_before_first_event(self):self.assertEqual(self.feed.snapshot()['quotes'],{})
    def test_forming_kline_updates_in_place(self):
        self.feed.ingest('mainnet',self.kline())
        self.feed.ingest('mainnet',self.kline(stamp=1000001,close='103'))
        bars=self.feed.snapshot()['candles'];self.assertEqual(len(bars),1);self.assertFalse(bars[0]['closed']);self.assertEqual(bars[0]['close'],103)
    def test_new_candle_appends_and_previous_closes(self):
        self.feed.ingest('mainnet',self.kline(closed=True))
        self.feed.ingest('mainnet',self.kline(start=1200000,stamp=1200000))
        bars=self.feed.snapshot()['candles'];self.assertEqual(len(bars),2);self.assertTrue(bars[0]['closed'])
    def test_rest_seed_cannot_overwrite_newer_stream_bar(self):
        self.feed.ingest('mainnet',self.kline(stamp=1000000,close='103'))
        old=dict(self.feed.snapshot()['candles'][0],event_ms=999999,close=100)
        self.feed._bar('mainnet','BTCUSDT',old)
        self.assertEqual(self.feed.snapshot()['candles'][0]['close'],103)
    def test_invalid_and_future_quotes_rejected(self):
        for price in ('NaN','0','-1'):
            with self.assertRaises(ValueError):self.trade(price=price)
        with self.assertRaises(ValueError):self.trade(stamp=1020000)
    def test_array_and_combined_envelopes(self):
        self.feed.ingest('mainnet',dict(stream='!miniTicker@arr',data=[dict(e='24hrMiniTicker',s='ETHUSDT',E=1000000,c='200')]))
        self.assertEqual(self.feed.snapshot()['quotes']['ETHUSDT']['last'],200)
    def test_ticker_does_not_replace_fresher_aggregate_trade(self):
        self.trade(price='105')
        self.feed.ingest('mainnet',dict(e='24hrMiniTicker',s='BTCUSDT',E=1000001,c='104'))
        self.assertEqual(self.feed.snapshot()['quotes']['BTCUSDT']['last'],105)
    def test_watchlist_bounded(self):
        for s in ('ETHUSDT','SOLUSDT','BNBUSDT','XRPUSDT','ADAUSDT'):self.feed.snapshot(symbol=s)
        self.assertEqual(len(self.feed.sources['mainnet']['watched']),4)
    def test_transport_is_not_live_for_stale_connection(self):
        self.feed.sources['mainnet'].update(connected=True,last_event=990)
        self.assertEqual(self.feed.snapshot()['transport'],'rest-fallback')
    def test_symbol_validation(self):
        self.assertTrue(valid_symbol('1000PEPEUSDT'))
        for s in ('../secret','BTCUSDT&x=y','https://evil.test','btcusdt'):
            self.assertFalse(valid_symbol(s))
    def test_public_requests_have_no_auth_headers(self):
        with patch('helios.marketdata.urlopen') as request:
            request.return_value.__enter__.return_value.read.return_value=b'{}'
            self.feed._get('mainnet','/fapi/v2/ticker/price','symbol=BTCUSDT')
            req=request.call_args.args[0]
            self.assertEqual(req.full_url,'https://fapi.binance.com/fapi/v2/ticker/price?symbol=BTCUSDT')
            self.assertNotIn('X-mbx-apikey',req.headers);self.assertNotIn('signature',req.full_url)

class MarketServerTests(Fixture):
    def test_routes_keep_source_explicit_and_validate_input(self):
        self.db.set('config',dict(mode='testnet'))
        with patch.object(MarketFeed,'start',lambda self:self):s=serve(self.c.database,0,True)
        try:
            base=f'http://127.0.0.1:{s.server_port}'
            with urlopen(base+'/api/market?source=testnet&symbol=BTCUSDT') as r:
                payload=json.load(r);self.assertEqual(payload['source'],'testnet');self.assertEqual(payload['quotes'],{})
            with urlopen(base+'/api/state?source=mainnet&symbol=BTCUSDT') as r:
                self.assertEqual(json.load(r)['market']['source'],'mainnet')
            for query in ('source=evil&symbol=BTCUSDT','source=mainnet&symbol=BTCUSDT%26key=secret'):
                with self.assertRaises(HTTPError) as result:urlopen(base+'/api/market?'+query)
                self.assertEqual(result.exception.code,400);result.exception.close()
        finally:s.shutdown();s.server_close()

if __name__=='__main__':unittest.main()
