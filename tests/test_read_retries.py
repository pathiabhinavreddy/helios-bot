import io,json,ssl,unittest
from unittest.mock import patch
from urllib.error import URLError,HTTPError
from urllib.parse import parse_qs, urlsplit
from helios.exchange import Binance,ExchangeError


class Response(io.BytesIO):
    headers={}

class ReadRetryTests(unittest.TestCase):
    def test_timestamp_rejection_refreshes_clock_and_signature(self):
        ex = Binance('testnet')
        ex.key = ex.secret = 'test'
        ex.offset = 9000
        failure = HTTPError('redacted', 400, 'failure', {}, io.BytesIO(b'{"code":-1021}'))
        clock = Response(b'{"serverTime":1000200}')
        with patch('helios.exchange.time.sleep'), patch('helios.exchange.time.time', return_value=1000), patch(
            'helios.exchange.urlopen', side_effect=[failure, clock, Response(b'[]')]
        ) as request:
            self.assertEqual(ex.positions(), [])
        first, sync, retry = [call.args[0] for call in request.call_args_list]
        self.assertEqual(urlsplit(sync.full_url).path, '/fapi/v1/time')
        self.assertIsNone(sync.get_header('X-mbx-apikey'))
        a, b = [parse_qs(urlsplit(req.full_url).query) for req in (first, retry)]
        self.assertEqual(a['timestamp'], ['1009000'])
        self.assertEqual(b['timestamp'], ['1000200'])
        self.assertNotEqual(a['signature'], b['signature'])
        self.assertEqual(ex.read_retries, 1)

    def test_timestamp_retry_is_bounded_and_never_replays_writes(self):
        for method, expected in (('GET', 2), ('POST', 1), ('DELETE', 1)):
            with self.subTest(method=method):
                ex = Binance('testnet')
                rejection = ExchangeError('Timestamp rejected', ambiguous=False, code=-1021)
                with patch.object(ex, '_request_once', side_effect=rejection) as request, patch.object(ex, 'sync') as sync:
                    with self.assertRaises(ExchangeError):
                        ex.request(method, '/fapi/v1/order', signed=True)
                self.assertEqual(request.call_count, expected)
                self.assertEqual(sync.call_count, expected - 1)

    def test_slow_clock_sample_does_not_poison_offset(self):
        ex = Binance('testnet')
        with patch.object(ex, 'request', side_effect=[{'serverTime': 1002900}, {'serverTime': 1003125}]), patch(
            'helios.exchange.time.time', side_effect=[1000, 1003, 1003, 1003.25]
        ), patch('helios.exchange.time.monotonic', side_effect=[0, 3, 3, 3.25]):
            ex.sync()
        self.assertEqual(ex.offset, 0)

    def test_transient_account_read_recovers(self):
        ex=Binance('testnet');ex.key='test';ex.secret='test'
        with patch('helios.exchange.time.sleep'),patch('helios.exchange.urlopen',side_effect=[URLError('temporary'),Response(b'{"assets":[]}')]) as request:
            self.assertEqual(ex.request('GET','/fapi/v3/account',signed=True),{'assets':[]})
        self.assertEqual(request.call_count,2);self.assertEqual(ex.read_retries,1)
    def test_repeated_read_failure_stops_after_three_attempts(self):
        ex=Binance('testnet')
        with patch('helios.exchange.time.sleep'),patch('helios.exchange.urlopen',side_effect=URLError('temporary')) as request:
            with self.assertRaises(ExchangeError):ex.request('GET','/fapi/v1/time')
        self.assertEqual(request.call_count,3)
    def test_post_and_delete_never_retry(self):
        for method in ('POST','DELETE'):
            ex=Binance('testnet')
            with patch('helios.exchange.time.sleep'),patch('helios.exchange.urlopen',side_effect=URLError('unknown')) as request:
                with self.assertRaises(ExchangeError) as error:ex.request(method,'/fapi/v1/order')
            self.assertEqual(request.call_count,1);self.assertTrue(error.exception.ambiguous)
    def test_credentials_rate_limit_and_region_errors_are_not_retried(self):
        for status,code in ((401,-2015),(403,-2015),(429,-1003),(418,-1003),(503,-2015)):
            ex=Binance('testnet');failure=HTTPError('redacted',status,'failure',{},io.BytesIO(json.dumps({'code':code}).encode()))
            with patch('helios.exchange.time.sleep'),patch('helios.exchange.urlopen',side_effect=failure) as request:
                with self.assertRaises(ExchangeError):ex.request('GET','/fapi/v1/time')
            self.assertEqual(request.call_count,1)
    def test_server_error_and_invalid_json_can_recover(self):
        for failure in (HTTPError('redacted',503,'unavailable',{},io.BytesIO(b'{}')),None):
            ex=Binance('testnet');first=failure if failure else Response(b'not json')
            with patch('helios.exchange.time.sleep'),patch('helios.exchange.urlopen',side_effect=[first,Response(b'{"ok":true}')]):
                self.assertEqual(ex.request('GET','/fapi/v1/time'),{'ok':True})
    def test_tls_failure_not_retried(self):
        ex=Binance('testnet')
        with patch('helios.exchange.time.sleep'),patch('helios.exchange.urlopen',side_effect=URLError(ssl.SSLCertVerificationError('bad CA'))) as request:
            with self.assertRaises(ExchangeError):ex.request('GET','/fapi/v1/time')
        self.assertEqual(request.call_count,1)
