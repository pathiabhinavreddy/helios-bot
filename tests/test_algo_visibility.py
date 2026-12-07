from unittest import TestCase
from unittest.mock import patch
from helios.exchange import Binance,ExchangeError,ProtectionReadUnavailable


class AlgoVisibilityTests(TestCase):
    def row(self):return dict(algoId=1,clientAlgoId='owned-s',symbol='AAAUSDT',algoStatus='NEW')
    def missing(self):return ExchangeError('Order not visible',ambiguous=False,code=-2013)
    def test_client_id_resolves_id_lookup_not_found(self):
        ex=Binance('testnet')
        with patch.object(ex,'request',side_effect=[self.missing(),self.row()]) as request:
            self.assertEqual(ex.query_algo(1,'owned-s','AAAUSDT')['algoStatus'],'NEW')
        self.assertEqual(request.call_args.args[2],dict(clientAlgoId='owned-s'))
    def test_open_order_snapshot_resolves_visibility(self):
        ex=Binance('testnet')
        with patch.object(ex,'request',side_effect=self.missing()),patch.object(ex,'algos',return_value=[self.row()]):
            self.assertEqual(ex.query_algo(1,'owned-s','AAAUSDT')['algoId'],1)
    def test_later_read_can_resolve_without_order_repost(self):
        ex=Binance('testnet')
        with patch.object(ex,'request',side_effect=[self.missing(),self.missing(),self.row()]) as request,patch.object(ex,'algos',return_value=[]),patch('helios.exchange.time.sleep'):
            ex.query_algo(1,'owned-s','AAAUSDT')
        self.assertEqual(request.call_count,3)
        self.assertTrue(all(call.args[0]=='GET' for call in request.call_args_list))
    def test_permanent_missing_is_bounded_and_reported(self):
        ex=Binance('testnet')
        with patch.object(ex,'request',side_effect=self.missing()) as request,patch.object(ex,'algos',return_value=[]),patch('helios.exchange.time.sleep'):
            with self.assertRaises(ExchangeError) as error:ex.query_algo(1,'owned-s','AAAUSDT')
        self.assertEqual(error.exception.code,-2013);self.assertEqual(request.call_count,6)
    def test_wrong_symbol_or_client_is_not_accepted(self):
        ex=Binance('testnet');wrong=dict(self.row(),symbol='OTHERUSDT')
        with patch.object(ex,'request',return_value=wrong),patch.object(ex,'algos',return_value=[wrong]),patch('helios.exchange.time.sleep'):
            with self.assertRaises(ExchangeError):ex.query_algo(1,'owned-s','AAAUSDT')
    def test_credential_failure_not_treated_as_visibility_delay(self):
        ex=Binance('testnet')
        with patch.object(ex,'request',side_effect=ExchangeError('Denied',code=-2015)) as request:
            with self.assertRaises(ExchangeError) as error:ex.query_algo(1,'owned-s','AAAUSDT')
        self.assertEqual(error.exception.code,-2015);self.assertEqual(request.call_count,1)
    def test_transport_failure_uses_independent_client_lookup(self):
        ex=Binance('testnet')
        with patch.object(ex,'request',side_effect=[ExchangeError('read failed',ambiguous=False,retryable=True),self.row()]) as request:
            self.assertEqual(ex.query_algo(1,'owned-s','AAAUSDT')['algoStatus'],'NEW')
        self.assertEqual(request.call_args.args[2],dict(clientAlgoId='owned-s'))
    def test_transport_failure_can_use_fresh_open_order_snapshot(self):
        ex=Binance('testnet')
        with patch.object(ex,'request',side_effect=ExchangeError('read failed',ambiguous=False,retryable=True)),patch.object(ex,'algos',return_value=[self.row()]):
            self.assertEqual(ex.query_algo(1,'owned-s','AAAUSDT')['algoStatus'],'NEW')
    def test_complete_read_outage_bounded_without_writes(self):
        ex=Binance('testnet')
        with patch.object(ex,'request',side_effect=ExchangeError('read failed',ambiguous=False,retryable=True)) as request,patch('helios.exchange.time.sleep'):
            with self.assertRaises(ProtectionReadUnavailable):ex.query_algo(1,'owned-s','AAAUSDT')
        self.assertEqual(request.call_count,9)
        self.assertTrue(all(c.args[0]=='GET' for c in request.call_args_list))
    def test_recovered_reads_confirm_missing_instead_of_temporary_outage(self):
        ex=Binance('testnet');n=0
        def read(*args):
            nonlocal n
            n+=1
            if n==1:raise ExchangeError('read failed',ambiguous=False,retryable=True)
            raise self.missing()
        with patch.object(ex,'request',side_effect=read),patch.object(ex,'algos',return_value=[]),patch('helios.exchange.time.sleep'):
            with self.assertRaises(ExchangeError) as error:ex.query_algo(1,'owned-s','AAAUSDT')
        self.assertEqual(error.exception.code,-2013)
