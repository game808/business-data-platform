import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from types import SimpleNamespace

import app
from auth_helpers import authenticated

import configuration
import configuration_store
import dashboards
import storage
from owner_assignments import validate


class OwnerAssignmentsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        override = patch.object(storage, 'DB_PATH', Path(temp.name) / 'test.db')
        override.start()
        self.addCleanup(override.stop)
        storage.init_storage()
        request = configuration.view()
        request['settings']['ownerAssignments'] = {
            'micro_topup': {'渠道甲': '邱桂', '渠道乙': '曾园'},
            'manager_topup': {'西宁': '邱桂', '海东': '曾园'},
        }
        configuration.save({**request, 'note': '配置负责人'})

    def dashboard(self, kind, rows, owner=''):
        data = {'fileName': '测试.csv', 'schema': {'businessType': kind}, 'records': rows}
        with patch.object(dashboards, 'list_datasets', return_value=[{'datasetId': 'one', 'businessType': kind}]), \
             patch.object(dashboards, 'get_dataset', return_value=data):
            return dashboards._latest_dashboard(kind, 2026, None, owner)

    def test_micro_all_and_owner_totals_include_unassigned_channels(self):
        rows = [{'日期': '2026-08-01', '分销商': name, '销售价': amount,
                 '进货价': amount - 1, '充值金额': amount, '面值': amount,
                 '进货渠道': '全国移动小额', '订单号': str(index)}
                for index, (name, amount) in enumerate([('渠道甲', 10), ('渠道乙', 20), ('未分配渠道', 30)])]
        before = copy.deepcopy(rows)
        for owner, count, amount in [('', 3, 60), ('邱桂', 1, 10), ('曾园', 1, 20), ('unassigned', 1, 30)]:
            data = self.dashboard('micro_topup', rows, owner)
            self.assertEqual(data['monthly']['count'], count)
            self.assertEqual(data['monthly']['amount'], amount)
            self.assertEqual(data['currentMonthDailyRows'][0]['amount'], amount)
            split = data['purchaseChannelBreakdown']['monthly']
            self.assertEqual(sum(item['amount'] or 0 for item in split), amount)
            self.assertEqual(sum(item['count'] for item in split), count)
        self.assertIsNone(self.dashboard('micro_topup', rows, '陈哲'))
        self.assertEqual(rows, before)

    def test_manager_owner_uses_city_and_includes_previously_excluded_managers(self):
        rows = [{'日期': '2026-10-01', '地市': city, '客户经理': name,
                 '充值金额': amount, '订单号': str(index)}
                for index, (city, name, amount) in enumerate([
                    ('西宁', '刘述伟', 10), ('海东', '其他经理', 20), ('新地市', '未列名经理', 30)])]
        self.assertEqual(self.dashboard('manager_topup', rows)['monthly']['amount'], 60)
        self.assertIsNone(self.dashboard('manager_topup', rows, '邱桂'))
        self.assertEqual(self.dashboard('manager_topup', rows, '曾园')['monthly']['amount'], 20)
        self.assertEqual(self.dashboard('manager_topup', rows, 'unassigned')['monthly']['amount'], 40)

    def test_assignments_persist_and_reject_invalid_owners(self):
        self.assertEqual(configuration.view()['settings']['ownerAssignments']['micro_topup']['渠道甲'], '邱桂')
        with self.assertRaises(ValueError):
            validate({'manager_topup': {'西宁': '张旭东'}})
        with self.assertRaises(ValueError):
            validate({'micro_topup': {' 渠道甲': '邱桂'}})

    def test_assignment_change_refreshes_cached_dashboard(self):
        rows = [{'日期': '2026-08-01', '地市': '西宁', '客户经理': '甲', '充值金额': 10}]
        data = {'fileName': '测试.csv', 'schema': {'businessType': 'manager_topup'}, 'records': rows}
        with patch.object(dashboards, 'list_datasets', return_value=[{'datasetId': 'one', 'businessType': 'manager_topup'}]), \
             patch.object(dashboards, 'get_dataset', return_value=data):
            self.assertEqual(dashboards._cached_latest_dashboard('manager_topup', 2026, None, '邱桂')['monthly']['amount'], 10)
            request = configuration.view()
            request['settings']['ownerAssignments']['manager_topup']['西宁'] = '曾园'
            configuration.save({**request, 'note': '调整负责人'})
            self.assertIsNone(dashboards._cached_latest_dashboard('manager_topup', 2026, None, '邱桂'))
            self.assertEqual(dashboards._cached_latest_dashboard('manager_topup', 2026, None, '曾园')['monthly']['amount'], 10)


    def test_http_dashboard_and_export_forward_the_same_owner(self):
        handler = app.DashboardHandler.__new__(app.DashboardHandler)
        handler.headers = {'Host': '127.0.0.1:8766'}
        handler.server = SimpleNamespace(server_port=8766, server_address=('127.0.0.1', 8766))
        handler._json, handler._error, handler._send = Mock(), Mock(), Mock()
        for endpoint in ['/api/fixed-dashboards', '/api/export-summary']:
            handler.path = endpoint + '?businessType=micro_topup&year=2026&owner=邱桂'
            with authenticated(), patch.object(app, '_cached_latest_dashboard', return_value={'displayYear': '2026'}) as compute, \
                 patch.object(app, 'build_micro_topup_monthly_xlsx', return_value=b'workbook'):
                handler.do_GET()
                compute.assert_called_once_with('micro_topup', 2026, None, '邱桂')
                handler._error.assert_not_called()

    def test_purchase_channels_group_actual_names_and_keep_month_scope(self):
        from datetime import date
        from decimal import Decimal
        points = [
            {'date': date(2026, 11, 1), 'channel': '全国移动小额', 'amount': Decimal('0.10'), 'profit': Decimal('0.01'), 'count': 2},
            {'date': date(2026, 11, 2), 'channel': '全国话费(快快收)', 'amount': Decimal('0.20'), 'profit': Decimal('0.02'), 'count': 3},
            {'date': date(2026, 11, 3), 'channel': '润谱(54)', 'amount': Decimal('0.30'), 'profit': None, 'count': 4},
            {'date': date(2026, 10, 1), 'channel': '润普', 'amount': Decimal('0.40'), 'profit': Decimal('0.04'), 'count': 1},
            {'date': date(2026, 11, 4), 'channel': '其他供应商', 'amount': Decimal('0.50'), 'profit': Decimal('0.05'), 'count': 1},
        ]
        points.append({'date': date(2026, 11, 5), 'channel': '青海移动(文航)',
                       'amount': Decimal('10'), 'profit': Decimal('1'), 'count': 2})
        result = {row['name']: row for row in dashboards._micro_purchase_breakdown(points, '2026-11')}
        self.assertEqual(result['青海移动（文航）']['amount'], 10)
        self.assertEqual(result['工号']['count'], 2)
        self.assertEqual(result['快快']['amount'], .2)
        self.assertEqual(result['美成']['amount'], .3)
        self.assertIsNone(result['美成']['profit'])
        self.assertEqual(result['其他']['amount'], .5)
        yearly = {row['name']: row for row in dashboards._micro_purchase_breakdown(points, '2026')}
        self.assertEqual(yearly['美成']['amount'], .7)

    def test_owner_roster_has_one_backend_source(self):
        from owner_assignments import OWNERS, options
        payload = configuration.view()
        self.assertEqual(payload['ownerOptions'], {kind: list(owners) for kind, owners in OWNERS.items()})
        self.assertEqual(options(), payload['ownerOptions'])
