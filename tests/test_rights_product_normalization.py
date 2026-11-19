import copy
import unittest
from unittest.mock import patch

import dashboards
from analytics import (business_report, excluded_rights_product,
                       normalize_rights_product, prepare_business_measures,
                       rights_statistics_records)
from business_inputs import MAPPING_VERSION

LONG = '山西移动-龙腾出行机场随心行联合会员'
JINJIANG = '山西移动-锦江荟金卡会员联合会员'
FIELDS = {'product': '产品名称'}


def row(day, product):
    return {'办理时间': f'2026-11-{day:02d}', '产品名称': product}


class RightsProductNormalizationTests(unittest.TestCase):
    def test_suffix_variants_map_to_canonical_products(self):
        self.assertEqual(normalize_rights_product(LONG + '(202611)'), LONG)
        self.assertEqual(normalize_rights_product(JINJIANG + '(202611)'), JINJIANG)
        self.assertEqual(normalize_rights_product(LONG + '（202611）'), LONG)
        self.assertEqual(normalize_rights_product('  ' + LONG + '(202611)  '), LONG)

    def test_other_products_keep_their_names(self):
        self.assertEqual(normalize_rights_product('广西电信-龙腾出行机场随心行联合会员'),
                         '广西电信-龙腾出行机场随心行联合会员')
        self.assertEqual(normalize_rights_product('其他产品(202611)'), '其他产品(202611)')

    def test_real_test_product_name_is_excluded(self):
        for value in ('山西移动-测试(202611)', '山西移动-测试（202611）',
                      '山西移动-测试', '山西移动测试', ' 山西移动-测试(202611) '):
            with self.subTest(value=value):
                self.assertTrue(excluded_rights_product(value))
        self.assertFalse(excluded_rights_product(LONG))
        self.assertFalse(excluded_rights_product('山西移动-龙腾出行机场随心行联合会员(202611)'))

    def test_prepare_merges_suffixes_and_skips_test_product(self):
        rows = [row(1, LONG), row(2, LONG + '(202611)'), row(3, JINJIANG),
                row(4, JINJIANG + '（202611）'), row(5, '山西移动测试'),
                row(6, '山西移动-测试(202611)')]
        original = copy.deepcopy(rows)
        points = prepare_business_measures(rows, 'rights_product', '办理时间', FIELDS)
        self.assertEqual(len(points), 4)
        self.assertEqual([point['dimensions'][0] for point in points],
                         [LONG, LONG, JINJIANG, JINJIANG])
        self.assertEqual(rows, original, '统计归一化不得改写原始记录')
        self.assertEqual([point['sourceIndex'] for point in points], [0, 1, 2, 3])

    def test_report_counts_merged_product_and_omits_test_product(self):
        rows = [row(1, LONG), row(2, LONG + '(202611)'), row(3, JINJIANG),
                row(4, JINJIANG + '(202611)'), row(5, '山西移动测试'),
                row(6, '山西移动-测试(202611)')]
        report = business_report(rows, business_type='rights_product', date_column='办理时间',
                                 fields=FIELDS, grain='month')
        counts = {item['product']: item['count'] for item in report['detail']}
        self.assertEqual(counts, {LONG: 2, JINJIANG: 2})
        self.assertEqual(report['summary']['count'], 4)

    def test_statistics_records_copy_keeps_source_untouched(self):
        rows = [row(1, LONG + '(202611)'), row(2, '山西移动-测试(202611)')]
        original = copy.deepcopy(rows)
        result = rights_statistics_records(rows, '产品名称')
        self.assertEqual(result, [{**rows[0], '产品名称': LONG}])
        self.assertEqual(rows, original)
        self.assertIsNot(result[0], rows[0])

    def test_dashboard_product_tables_use_same_statistics_rule(self):
        def record(day, product, phone):
            return {'办理时间': f'2026-11-{day:02d}', '产品名称': product,
                    '分销商': '测试渠道', '手机号': str(phone)}

        rows = [record(1, LONG, 13800000001), record(2, LONG + '(202611)', 13800000002),
                record(3, JINJIANG, 13800000003), record(4, JINJIANG + '（202611）', 13800000004),
                record(5, '山西移动-测试(202611)', 13800000005)]
        dataset = {
            'id': 'rights-normalization-test', 'fileName': '权益.csv', 'records': rows,
            'schema': {
                'businessType': 'rights_product', 'mappingVersion': MAPPING_VERSION,
                'mapping': {'businessType': 'rights_product', 'dateColumn': '办理时间',
                            'fields': {'product': '产品名称', 'distributor': '分销商',
                                       'phone': '手机号', 'status': None}},
            },
        }
        source_ref = {'datasetId': dataset['id'], 'businessType': 'rights_product'}
        with patch.object(dashboards, 'list_datasets', return_value=[source_ref]), \
             patch.object(dashboards, 'get_dataset', return_value=dataset), \
             patch.object(dashboards, 'DASHBOARD_CACHE', __import__('dashboard_cache').DashboardCache()):
            dashboard = dashboards._latest_dashboard('rights_product', 2026)

        self.assertEqual(dashboard['monthly']['count'], 4)
        monthly = {}
        for item in dashboard['entityMonthlyRows']:
            if item['period'] == '2026-11':
                monthly[item['entity']] = monthly.get(item['entity'], 0) + item['count']
        self.assertEqual(monthly, {LONG: 2, JINJIANG: 2})
        daily = {(item['period'], item['product']): item['count']
                 for item in dashboard['rightsDailyFilterRows']}
        self.assertEqual(daily, {('2026-11-01', LONG): 1, ('2026-11-02', LONG): 1,
                                 ('2026-11-03', JINJIANG): 1, ('2026-11-04', JINJIANG): 1})
        self.assertEqual(set(dashboard['rightsDailyProducts']), {LONG, JINJIANG})
        self.assertEqual({item['product'] for item in dashboard['rightsSettlementRows']},
                         {LONG, JINJIANG})
