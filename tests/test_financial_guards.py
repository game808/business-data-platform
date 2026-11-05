import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import configuration
import configuration_store
import rights_penalties
import settlement
import storage


class FinancialGuards(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = patch.object(storage, 'DB_PATH', Path(self.temp.name) / 'test.db')
        self.db.start()
        storage.init_storage()
        settlement.init_settlement()

    def tearDown(self):
        self.db.stop()
        self.temp.cleanup()

    def future_prices(self):
        settings = configuration.view()['settings']
        settings['rules']['upstreamPrices']['产品A'] = '10.00'
        configuration_store.save(settings, 0, 'baseline')
        future = copy.deepcopy(settings)
        future['rules']['upstreamPrices']['产品A'] = '20.00'
        configuration_store.save(future, 1, 'future', '2027-01-01')

    def test_missing_quantity_is_pending_but_explicit_zero_is_known(self):
        data = {'products': [{'product': '产品A', 'unitPrice': '10', 'bookingCount': 100,
                'actualIncome': '1000', 'refundDeduction': '0', 'costsConfirmed': True}],
                'costs': [{'id': 'c1', 'product': '产品A', 'channel': '渠道甲',
                'label': '推广费', 'mode': 'unit', 'amount': '5', 'quantity': None,
                'sourceQuantity': None}], 'events': []}
        settlement.save_ledger({'month': '2026-08', 'version': 0, 'data': data})
        saved = settlement.load_ledger('2026-08')['data']
        self.assertEqual(saved['calculationAudit']['status'], 'provisional')
        self.assertIsNone(saved['calculationAudit']['profit'])
        self.assertFalse(saved['products'][0]['costsConfirmed'])
        self.assertEqual(settlement.statement_list()['rows'][0]['pending'], 1)
        self.assertTrue(settlement.cost_is_complete(dict(data['costs'][0], quantity=0)))
        self.assertTrue(settlement.cost_is_complete(dict(data['costs'][0], mode='fixed')))

    def test_penalty_product_uses_business_month_price(self):
        self.future_prices()
        data = {'products': [], 'costs': [], 'events': [], 'penalties': [{
            'id': 'p1', 'version': 0, 'month': '2026-08', 'date': '2026-08-30',
            'product': '产品A', 'channel': '', 'kind': 'upstream', 'amount': '5', 'reason': 'test'}]}
        rights_penalties.apply_snapshot(data, '2026-08')
        self.assertEqual(data['products'][0]['unitPrice'], '10.00')
        data['products'][0]['unitPrice'] = '9.00'
        rights_penalties.apply_snapshot(data, '2026-08')
        self.assertEqual(data['products'][0]['unitPrice'], '9.00')

    def test_earlier_whitelist_edit_does_not_carry_future_price(self):
        self.future_prices()
        current = configuration.view()
        current['settings']['whitelist']['micro_topup'].append('测试渠道')
        configuration.save(dict(version=2, settings=current['settings'], note='名单', effectiveFrom='2026-11'))
        self.assertEqual(configuration.view('2026-11')['settings']['rules']['upstreamPrices']['产品A'], '10.00')
        self.assertEqual(configuration.view('2027-01')['settings']['rules']['upstreamPrices']['产品A'], '20.00')
        target = configuration.view('2026-11')
        target['settings']['rules']['upstreamPrices']['产品A'] = '20.00'
        configuration.save(dict(version=target['version'], baseVersion=target['baseVersion'],
            editingMonth='2026-11', settings=target['settings'], note='主动调价', effectiveFrom='2026-11'))
        self.assertEqual(configuration.view('2026-11')['settings']['rules']['upstreamPrices']['产品A'], '20.00')
