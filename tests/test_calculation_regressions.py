import copy
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import app
import settlement
import storage
from statement_export import build_statement_xlsx


class CalculationRegressions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = patch.object(storage, 'DB_PATH', Path(self.tmp.name) / 'test.db')
        self.db.start()
        storage.init_storage()
        settlement.init_settlement()

    def tearDown(self):
        self.db.stop()
        self.tmp.cleanup()
        storage._get_dataset_cached.cache_clear()

    def price(self, effective, amount):
        settlement.save_price({'channel': '甲', 'product': '产品A', 'effective': effective, 'amount': amount})

    def bookings(self, rows):
        return {'id': 'test', 'fileName': '办理.csv', 'schema': {'businessType': 'rights_product'},
                'records': rows}

    def row(self, date, phone='13800000001', product='产品A'):
        return {'接单时间': date, '手机号': phone, '产品名称': product, '分销商': '甲'}

    def request(self, events=None, month='2026-09'):
        return {'month': month, 'version': 0, 'data': {'products': [
            {'product': p, 'unitPrice': '20', 'bookingCount': 100} for p in ['产品A', '产品B']],
            'costs': [], 'events': events or []}}

    def event(self, **kw):
        return {'kind': 'payment', 'product': '产品A', 'date': '2026-09-15', 'amount': '60',
                'confirmed': True, 'number': 'bank-1', 'vouchers': [], **kw}

    def test_import_merge_price_save_and_export(self):
        self.price('2026-09-01', '18')
        self.price('2026-09-14T14:30', '20')
        dataset, mapping = app._combine_business_datasets([self.bookings([
            self.row('2026-09-14 14:29:59.123'),
            self.row('2026-09-14 14:30:00', '13800000002'),
        ])], 'rights_product', 2026)
        dashboard = app._fixed_dashboard(dataset, mapping)
        base = dashboard['rightsSettlementRows']
        self.assertEqual({r['timestamp'] for r in base}, {'2026-09-14 14:29:59', '2026-09-14 14:30:00'})
        request = self.request()
        settlement.generate_costs('2026-09', request['data'], base)
        self.assertEqual(request['data']['costs'][0]['amount'], '38.00')
        saved = settlement.save_ledger(request)
        settlement.save_channel_company({'channel': '甲', 'company': '测试公司'})
        statement = settlement.statement_data('2026-09', '甲')
        self.assertEqual(statement['total'], '38.00')
        self.assertEqual(len(statement['details']), 2)
        self.assertEqual(statement['details'][0]['end'], '2026-09-14 14:29:59')
        self.assertEqual(statement['details'][1]['start'], '2026-09-14 14:30:00')
        with zipfile.ZipFile(io.BytesIO(build_statement_xlsx(statement))) as z:
            self.assertIn(b'38.00', z.read('xl/worksheets/sheet1.xml'))
        # Supplemental orders change only an explicit recalculation, not saved snapshots.
        new_base = base + [{'period': '2026-09-15', 'timestamp': '2026-09-15 12:00:00',
                           'product': '产品A', 'distributor': '甲', 'count': 1}]
        settlement.generate_costs('2026-09', saved['data'], new_base)
        self.assertEqual(saved['data']['costs'][0]['amount'], '38.00')
        settlement.generate_costs('2026-09', saved['data'], new_base, reprice=True)
        self.assertEqual(saved['data']['costs'][0]['amount'], '58.00')
        self.assertEqual(saved['data']['costs'][0]['sourceQuantity'], 3)

    def test_structured_segments_survive_long_note(self):
        base = []
        for minute in range(40):
            effective = f'2026-09-01 10:{minute:02d}:00'
            self.price(effective, str(10 + minute))
            base.append({'period': '2026-09-01', 'timestamp': effective, 'product': '产品A', 'distributor': '甲', 'count': 1})
        request = self.request()
        settlement.generate_costs('2026-09', request['data'], base)
        self.assertEqual(len(request['data']['costs'][0]['note']), 1000)
        settlement.save_ledger(request)
        settlement.save_channel_company({'channel': '甲', 'company': '测试公司'})
        statement = settlement.statement_data('2026-09', '甲')
        self.assertEqual(len(statement['details']), 40)
        self.assertEqual(statement['total'], '1180.00')

    def test_duplicate_events_rejected_and_shared_document_capped(self):
        with self.assertRaisesRegex(ValueError, '重复登记'):
            settlement.save_ledger(self.request([self.event(), self.event()]))
        with self.assertRaisesRegex(ValueError, '总金额'):
            settlement.save_ledger(self.request([self.event(), self.event(product='产品B')]))
        settlement.save_ledger(self.request([self.event(documentTotal='100')]))
        with self.assertRaisesRegex(ValueError, '超过'):
            settlement.save_ledger(self.request([self.event(product='产品B', amount='41', documentTotal='100')], '2026-10'))
        saved = settlement.save_ledger(self.request([self.event(product='产品B', amount='40', documentTotal='100')], '2026-10'))
        self.assertEqual(saved['data']['events'][0]['amount'], '40.00')
        saved_request = {'month': '2026-10', 'version': saved['version'], 'data': saved['data']}
        settlement.save_ledger(saved_request)

    def test_shared_voucher_cannot_bypass_with_different_numbers(self):
        v = settlement.save_voucher('test.pdf', b'%PDF-1.4\nexample')
        events = [self.event(vouchers=[v['id']], documentTotal='100'),
                  self.event(product='产品B', vouchers=[v['id']], number='bank-2', documentTotal='100')]
        with self.assertRaisesRegex(ValueError, '超过'):
            settlement.save_ledger(self.request(events))

    def test_cross_product_bookings_and_duplicate_same_product(self):
        # 同号同产品同月但办理时间不同 → 视为两次独立办理都要保留；
        # 完全相同的办理时间才算重复（同一行重复上传）。
        rows = [self.row('2026-09-01'), self.row('2026-09-01', product='产品B'),
                self.row('2026-09-02'), dict(self.row('2026-09-01'))]
        dataset, _ = app._combine_business_datasets([self.bookings(rows)], 'rights_product', 2026)
        self.assertEqual(len(dataset['records']), 3)
        self.assertEqual(dataset['skippedDuplicateRowCount'], 1)

    def retention(self, records, filename='留存.xlsx'):
        dashboard = {'displayYear': '2026', 'entityMonthlyRows': [
            {'period': m, 'entity': p, 'primary': 1} for m in ['2026-08', '2026-09'] for p in ['产品A', '产品B']]}
        bookings = self.bookings([self.row('2026-08-01'), self.row('2026-09-01'),
                                  self.row('2026-08-01', product='产品B')])
        return app._build_rights_retention([{'fileName': filename, 'schema': {'businessType': 'rights_retention'},
                                           'records': records}, bookings], dashboard)

    def test_retention_filename_prevents_latest_month_drift(self):
        result = self.retention([{'手机号': '13800000001', '产品名称': '产品A'}], '9月留存.xlsx')
        august = next(r for r in result['rows'] if r['cohortMonth'] == '2026-08' and r['product'] == '产品A')
        self.assertEqual(august['stages']['T2']['retentionMonth'], '2026-09')
        # 2026-09 作为办理月不应误纳留存（除补的 T1 办理当月外无留存）
        september = next(r for r in result['rows'] if r['cohortMonth'] == '2026-09' and r['product'] == '产品A')
        self.assertEqual(list(september['stages'].keys()), ['T1'])

    def test_retention_t2_and_ambiguous_month(self):
        result = self.retention([{'手机号': '13800000001', '产品名称': '产品B', '办理月份': '2026-08', '留存月份': '2026-10'}])
        row = next(r for r in result['rows'] if r['product'] == '产品B' and r['cohortMonth'] == '2026-08')
        self.assertEqual(row['stages']['T3']['retainedCount'], 1)
        unknown = self.retention([{'手机号': '13800000001'}])
        self.assertEqual(unknown['quality']['invalidRows'], 1)
        self.assertFalse(any(k != 'T1' for r in unknown['rows'] for k in r['stages']))

    def test_invalid_aggregate_retention(self):
        for count in [-1, 0.5, 2]:
            result = self.retention([{'产品名称': '产品A', '办理月份': '2026-08', '留存月份': '2026-09', '留存量': count}])
            self.assertEqual(result['quality']['invalidRows'], 1)
            self.assertFalse(any(k != 'T1' for r in result['rows'] for k in r['stages']))

    def test_milliseconds_and_legacy_midnight(self):
        self.assertEqual(str(settlement.pricing_timestamp('2026-09-14 14:30:00.123')[0]), '2026-09-14 14:30:00.123000')
        self.assertEqual(str(settlement.pricing_timestamp('2026.09.14')[0]), '2026-09-14 00:00:00')
