import copy
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import configuration
import configuration_store
import storage
import settlement
from business_rules import load_rules, manager_excluded, rules_revision
from channel_filter import filter_channels, whitelist_revision
from analytics import infer_business_mapping, business_report


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = patch.object(storage, 'DB_PATH', Path(self.temp.name) / 'test.db')
        self.path.start()
        storage.init_storage()
        settlement.init_settlement()

    def tearDown(self):
        self.path.stop()
        self.temp.cleanup()

    def request(self):
        data = configuration.view()
        return {'version': data['version'], 'settings': data['settings'], 'note': '测试配置变更'}

    def report(self, rows, kind='micro_topup'):
        mapping = infer_business_mapping(rows, kind)
        return business_report(rows, business_type=kind, date_column=mapping['dateColumn'], fields=mapping['fields'], grain='month')

    def test_versioned_save_invalidates_cache_and_preserves_ledgers_and_data(self):
        before_rules, before_whitelist = rules_revision(), whitelist_revision()
        ledger = {'month': '2026-09', 'version': 0, 'data': {'products': [
            {'product': '山西会员', 'unitPrice': '20.25', 'actualIncome': None, 'refundDeduction': '0', 'costsConfirmed': False}], 'costs': [], 'events': []}}
        saved = settlement.save_ledger(ledger)
        request = self.request()
        request['settings']['rules']['upstreamPrices']['山西'] = '21.00'
        request['settings']['whitelist']['micro_topup'].append('新渠道')
        result = configuration.save(request)
        self.assertEqual(result['version'], 1)
        self.assertEqual(load_rules()['upstreamPrices']['山西'], '21.00')
        self.assertNotEqual(before_rules, rules_revision())
        self.assertNotEqual(before_whitelist, whitelist_revision())
        rows = [{'分销商': '新渠道'}]
        self.assertEqual(filter_channels(rows, {'businessType': 'micro_topup', 'fields': {'distributor': '分销商'}})[0], rows)
        self.assertEqual(settlement.load_ledger('2026-09')['data'], saved['data'])
        with self.assertRaisesRegex(ValueError, '其他窗口'):
            configuration.save(request)
        self.assertEqual(len(configuration_store.history()), 1)

    def test_invalid_settings_cannot_partially_commit(self):
        for mutate in (
            lambda s: s['rules']['profitRules'].update(deductionRate='NaN'),
            lambda s: s['rules']['upstreamPrices'].update(山西='-1'),
            lambda s: s['whitelist'].update(micro_topup=[]),
            lambda s: s['whitelist']['aliases']['micro_topup'].update(未知='不在名单'),
            lambda s: s['rules']['qinghaiAmounts'].update(distributors=[{'distributor': '甲', 'source': 'script', 'multiplier': '1'}]),
        ):
            request = self.request()
            mutate(request['settings'])
            with self.assertRaises(ValueError):
                configuration.save(request)
            self.assertEqual(configuration_store.current()['version'], 0)

    def test_profit_configuration_changes_actual_calculation(self):
        rows = [{'日期': '2026-09-01', '分销商': '江苏中核', '面值': 100,
                 '销售价': 90, '进货价': 70, '进货渠道': '普通渠道'}]
        self.assertAlmostEqual(self.report(rows)['summary']['profit'], 14.6)
        request = self.request()
        request['settings']['rules']['profitRules']['deductionRate'] = '0.1'
        configuration.save(request)
        self.assertAlmostEqual(self.report(rows)['summary']['profit'], 11)
        request = self.request()
        request['settings']['rules']['profitRules']['directDistributors'].append('江苏中核')
        configuration.save(request)
        self.assertAlmostEqual(self.report(rows)['summary']['profit'], 20)

    def test_qinghai_amount_overrides_use_configured_columns_and_missing_is_not_zero(self):
        rows = [{'日期': '2026-09-01', '分销商': '甲', '面值': 100, '充值金额': 80,
                 '销售价': 90, '进货价': 70, '进货渠道': '青海文航'},
                {'日期': '2026-09-01', '分销商': '乙', '面值': 200, '充值金额': 160,
                 '销售价': 180, '进货价': 140, '进货渠道': '青海文航'}]
        self.assertEqual(self.report(rows, 'qinghai_topup')['summary']['amount'], 300)
        request = self.request()
        request['settings']['rules']['qinghaiAmounts']['distributors'] = [
            {'distributor': '甲', 'source': 'sales_price', 'multiplier': '0.5'},
            {'distributor': '乙', 'source': 'raw_amount', 'multiplier': '1'}]
        configuration.save(request)
        self.assertEqual(self.report(rows, 'qinghai_topup')['summary']['amount'], 205)
        for r in rows:
            del r['充值金额']
        report = self.report(rows, 'qinghai_topup')
        self.assertEqual(report['summary']['amount'], 45)
        self.assertEqual(report['quality']['invalidAmountRows'], 1)

    def test_manager_allowlist_and_exclusions_keep_september(self):
        self.assertFalse(manager_excluded('刘述伟', date(2026, 9, 30)))
        request = self.request()
        request['settings']['rules']['managerWhitelist'] = ['刘述伟', '王经理']
        configuration.save(request)
        self.assertFalse(manager_excluded('刘述伟', date(2026, 9, 30)))
        self.assertTrue(manager_excluded('刘述伟', date(2026, 10, 1)))
        self.assertTrue(manager_excluded('不在名单', date(2026, 9, 30)))
