import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
import business_rules as rules
import dashboards
from dashboard_cache import DashboardCache


class BusinessRulesTests(unittest.TestCase):
    def test_purchase_keywords_drive_filter_and_profit_together(self):
        from analytics import infer_business_mapping, business_report
        value = rules.load_rules()
        value['purchaseChannelKeywords']['qinghai_topup'] = ['新省', '新公司']
        rows = [{'日期':'2026-09-01', '分销商':'河北美成', '充值金额':100,
                 '面值':100, '销售价':100, '进货价':80, '订单号':'one', '进货渠道':'新省移动（ 新公司 ）'},
                {'日期':'2026-09-01', '分销商':'河北美成', '充值金额':100,
                 '面值':100, '销售价':100, '进货价':80, '订单号':'two', '进货渠道':'青海移动文航'}]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'rules.json'
            path.write_text(json.dumps(value))
            with patch.object(rules, 'RULES_PATH', path):
                dataset = {'fileName':'总表.csv', 'schema':{'businessType':'topup_total'}, 'records':rows}
                kept, scope = dashboards._statistics_records(dataset, 'qinghai_topup')
                self.assertEqual([r['订单号'] for r in kept], ['one'])
                self.assertIn('新公司', scope['purchaseChannelScope'])
                mapping = infer_business_mapping(rows, 'qinghai_topup')
                report = business_report(rows, business_type='qinghai_topup', date_column=mapping['dateColumn'], fields=mapping['fields'], grain='month')
                self.assertAlmostEqual(report['summary']['profit'], 34)
                value['purchaseChannelKeywords']['qinghai_topup'] = []
                path.write_text(json.dumps(value))
                with self.assertRaises(ValueError):
                    rules.load_rules()

    def test_manager_effective_date(self):
        self.assertFalse(rules.manager_excluded('刘述伟', date(2026, 9, 30)))
        self.assertTrue(rules.manager_excluded('刘述伟', date(2026, 10, 1)))
        self.assertTrue(rules.manager_excluded('刘述伟', None))
        self.assertFalse(rules.manager_excluded('其他经理', None))

    def test_caller_cannot_mutate_rules(self):
        value = rules.load_rules()
        value['managerExclusions'].clear()
        self.assertTrue(rules.load_rules()['managerExclusions'])

    def test_changes_invalidate_both_caches_and_invalid_rules_fail(self):
        value = rules.load_rules()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'rules.json'
            path.write_text(json.dumps(value))
            with patch.object(rules, 'RULES_PATH', path), patch.object(dashboards, 'get_dataset_revision', return_value=1), \
                 patch.object(dashboards, '_latest_dashboard', return_value={}) as board, \
                 patch.object(dashboards, '_build_monthly_dataset_groups', return_value=[]) as history, \
                 patch.object(dashboards, 'DASHBOARD_CACHE', DashboardCache()), \
                 patch.object(dashboards, 'MONTHLY_GROUP_CACHE', DashboardCache()):
                dashboards._cached_latest_dashboard('rights_product')
                dashboards._monthly_dataset_groups()
                value['upstreamPrices']['山西'] = '21.00'
                path.write_text(json.dumps(value))
                dashboards._cached_latest_dashboard('rights_product')
                dashboards._monthly_dataset_groups()
                self.assertEqual(board.call_count, 2)
                self.assertEqual(history.call_count, 2)
                value['upstreamPrices']['山西'] = '-1'
                path.write_text(json.dumps(value))
                with self.assertRaises(ValueError):
                    dashboards._cached_latest_dashboard('rights_product')
