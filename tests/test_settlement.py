import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import settlement
import storage
from voucher_recognition import parse_fields


class SettlementTests(unittest.TestCase):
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
        return {'month': '2026-09', 'version': 0, 'data': {
            'products': [{'product': '山西会员', 'unitPrice': '20.25', 'actualIncome': None,
                          'refundDeduction': 0, 'costsConfirmed': False}],
            'costs': [{'product': '山西会员', 'channel': '甲', 'label': '推广费',
                       'mode': 'unit', 'amount': '15.25', 'quantity': 100}], 'events': []}}

    def test_month_isolation_precision_and_conflict(self):
        request = self.request()
        saved = settlement.save_ledger(request)
        self.assertEqual(saved['data']['products'][0]['unitPrice'], '20.25')
        self.assertEqual(saved['version'], 1)
        self.assertEqual(settlement.load_ledger('2026-10')['version'], 0)
        with self.assertRaisesRegex(ValueError, '其他页面'):
            settlement.save_ledger(request)
        request['version'] = 1
        request['data']['products'][0]['actualIncome'] = '2025.005'
        settlement.save_ledger(request)
        self.assertEqual(settlement.load_ledger('2026-09')['data']['products'][0]['actualIncome'], '2025.01')
        with storage._connection() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM rights_ledger_history').fetchone()[0], 2)

    def test_voucher_reuse_and_payment_confirmation(self):
        content = b'%PDF-1.4\nexample'
        voucher = settlement.save_voucher('银行回单.pdf', content)
        self.assertEqual(voucher['id'], settlement.save_voucher('相同回单.pdf', content)['id'])
        self.assertEqual(settlement.get_voucher(voucher['id'])['content'], content)
        request = self.request()
        request['data']['events'] = [
            {'kind': 'payment', 'product': '山西会员', 'date': '2026-10-01', 'amount': '500',
             'confirmed': False, 'vouchers': [voucher['id']]},
            {'kind': 'payment', 'product': '山西会员', 'date': '2026-10-02', 'amount': '1000',
             'confirmed': True, 'vouchers': [voucher['id']]}]
        saved = settlement.save_ledger(request)
        self.assertFalse(saved['data']['events'][0]['confirmed'])
        self.assertTrue(saved['data']['events'][1]['confirmed'])
        self.assertEqual(len(settlement.list_vouchers()), 1)
        target = sqlite3.connect(Path(self.temp.name) / 'backup.sqlite')
        with storage._connection() as source:
            source.backup(target)
        self.assertEqual(target.execute('SELECT content FROM rights_vouchers').fetchone()[0], content)
        target.close()

    def test_invalid_financial_inputs_are_rejected(self):
        for value in ['NaN', 'Infinity', '-1']:
            with self.assertRaises(ValueError):
                settlement.money(value)
        request = self.request()
        request['data']['costs'][0]['quantity'] = '1.5'
        with self.assertRaises(ValueError):
            settlement.save_ledger(request)
        with self.assertRaises(ValueError):
            settlement.save_voucher('script.html', b'<script>alert(1)</script>')
        self.assertEqual(settlement.load_ledger('2026-09')['version'], 0)

    def test_generated_costs_preserve_manual_prices_and_do_not_duplicate(self):
        data = self.request()['data']
        base = [{'product': '山西会员', 'distributor': '甲', 'count': 100},
                {'product': '河北会员', 'distributor': '甲', 'count': 30},
                {'product': '河北会员', 'distributor': '甲', 'count': 20}]
        settlement.generate_costs('2026-09', data, base)
        settlement.generate_costs('2026-09', data, base)
        self.assertEqual(len(data['costs']), 2)
        self.assertEqual(data['costs'][0]['amount'], '15.25')
        self.assertEqual(data['costs'][1]['sourceQuantity'], 50)
        self.assertIsNone(data['costs'][1]['amount'])

    def test_self_operated_other_has_no_downstream_cost_or_payout(self):
        request = self.request()
        request['data']['costs'][0]['channel'] = '其他'
        saved = settlement.save_ledger(request)
        self.assertEqual(saved['data']['costs'][0]['amount'], '0.00')
        self.assertEqual(settlement.cost_total(saved['data']['costs'][0]), 0)
        self.assertEqual(settlement.payout_overview()['costs'], [])
        data = {'costs': []}
        settlement.generate_costs('2026-09', data,
            [{'product': '山西会员', 'distributor': '其他', 'count': 100}])
        self.assertEqual(data['costs'][0]['sourceQuantity'], 100)
        self.assertEqual(data['costs'][0]['amount'], '0.00')
        with self.assertRaisesRegex(ValueError, '自有收益'):
            settlement.save_payout({'channel': '其他'})

    def test_price_effective_dates_and_saved_snapshot(self):
        for effective, amount in [('2026-08-01', '18'), ('2026-08-15', '20')]:
            settlement.save_price({'channel': '甲', 'product': '山西会员',
                                   'effective': effective, 'amount': amount})
        base = [{'product': '山西会员', 'distributor': '甲', 'period': d, 'count': n}
                for d, n in [('2026-08-14', 100), ('2026-08-15', 200)]]
        data = {'costs': []}
        settlement.generate_costs('2026-08', data, base)
        self.assertEqual(settlement.cost_total(data['costs'][0]), 5800)
        self.assertEqual(data['costs'][0]['sourceQuantity'], 300)
        self.assertIn('18.00元×100笔', data['costs'][0]['note'])
        settlement.save_price({'channel': '甲', 'product': '山西会员',
                               'effective': '2026-08-10', 'amount': '19'})
        settlement.generate_costs('2026-08', data, base)
        self.assertEqual(settlement.cost_total(data['costs'][0]), 5800)
        settlement.generate_costs('2026-08', data, base, reprice=True)
        self.assertEqual(settlement.cost_total(data['costs'][0]), 5900)
        with self.assertRaisesRegex(ValueError, '已有价格'):
            settlement.save_price({'channel': '甲', 'product': '山西会员',
                                   'effective': '2026-08-10', 'amount': '9'})

    def test_price_gap_is_pending_and_manual_cost_is_preserved(self):
        settlement.save_price({'channel': '甲', 'product': '山西会员',
                               'effective': '2026-09-15', 'amount': '20'})
        base = [{'product': '山西会员', 'distributor': '甲', 'period': '2026-09-14', 'count': 10}]
        data = {'costs': []}
        settlement.generate_costs('2026-09', data, base)
        self.assertIsNone(data['costs'][0]['amount'])
        self.assertIn('10笔未匹配价格', data['costs'][0]['note'])
        manual = self.request()['data']
        settlement.generate_costs('2026-09', manual, base, reprice=True)
        self.assertEqual(manual['costs'][0]['amount'], '15.25')

    def test_intraday_price_boundary_and_missing_time(self):
        for effective, amount in [('2026-09-01', '18'), ('2026-09-14T14:30', '20')]:
            settlement.save_price({'channel': '甲', 'product': '山西会员', 'effective': effective, 'amount': amount})
        base = [{'product': '山西会员', 'distributor': '甲', 'period': '2026-09-14', 'timestamp': stamp, 'count': 1}
                for stamp in ['2026-09-14 14:29:59', '2026-09-14 14:30:00', '2026-09-14 14:30:01']]
        data = {'costs': []}
        settlement.generate_costs('2026-09', data, base)
        self.assertEqual(settlement.cost_total(data['costs'][0]), 58)
        self.assertIn('2026-09-14 14:30:00起 20.00元×2笔', data['costs'][0]['note'])
        request = self.request()
        request['data']['costs'] = data['costs']
        settlement.save_ledger(request)
        settlement.save_channel_company({'channel':'甲', 'company':'甲测试有限公司'})
        statement = settlement.statement_data('2026-09', '甲')
        self.assertEqual(statement['details'][0]['end'], '2026-09-14 14:29:59')
        self.assertEqual(statement['details'][1]['start'], '2026-09-14 14:30:00')
        unknown = {'costs': []}
        settlement.generate_costs('2026-09', unknown, [{**base[0], 'timestamp':''}])
        self.assertIsNone(unknown['costs'][0]['amount'])
        self.assertIn('缺少办理时间', unknown['costs'][0]['note'])

    def test_legacy_date_price_is_midnight_and_duplicate_is_rejected(self):
        with storage._connection() as db:
            db.execute('INSERT INTO rights_prices VALUES(?,?,?,?,?,?,?)',
                ('legacy', '甲', '山西会员', '2026-09-01', '18.00', '', storage._now()))
        self.assertEqual(settlement.list_prices()[0]['effective'], '2026-09-01 00:00:00')
        with self.assertRaisesRegex(ValueError, '已有价格'):
            settlement.save_price({'channel':'甲', 'product':'山西会员', 'effective':'2026-09-01T00:00', 'amount':'20'})
        dt, precise = settlement.pricing_timestamp('2026/09/14 14:30:00')
        self.assertTrue(precise)
        self.assertEqual(dt.hour, 14)

    def test_statement_snapshot_and_company_validation(self):
        request = self.request()
        request['data']['costs'][0]['id'] = 'cost-a'
        request['data']['costs'].append({'product': '山西会员', 'channel': '乙', 'label': '推广费',
                                       'mode': 'fixed', 'amount': '900', 'id': 'cost-b'})
        settlement.save_ledger(request)
        with self.assertRaisesRegex(ValueError, '公司全称'):
            settlement.statement_data('2026-09', '甲')
        settlement.save_channel_company({'channel': '甲', 'company': '甲测试有限公司'})
        data = settlement.statement_data('2026-09', '甲')
        self.assertEqual(data['total'], '1525.00')
        self.assertEqual(len(data['details']), 1)
        self.assertEqual(data['details'][0]['quantity'], 100)
        self.assertEqual(data['end'], '2026-09-30')
        self.assertEqual(data['company'], '甲测试有限公司')
        with self.assertRaisesRegex(ValueError, '保存'):
            settlement.statement_data('2026-10', '甲')
        request['version'] = 1
        request['data']['costs'][0]['amount'] = None
        settlement.save_ledger(request)
        with self.assertRaisesRegex(ValueError, '待定价'):
            settlement.statement_data('2026-09', '甲')

    def test_statement_export_split_rates_and_formulas(self):
        import io
        import zipfile
        from decimal import Decimal
        from xml.etree import ElementTree as ET
        from statement_export import build_statement_xlsx, NS
        request = self.request()
        request['data']['costs'] = [{'id': 'split', 'product': '山西会员', 'channel': '甲',
            'label': '推广费', 'mode': 'fixed', 'amount': '5800', 'autoGenerated': True,
            'sourceQuantity': 300, 'note': '按生效日期分段计费：2026-08-01起 18.00元×100笔；2026-08-15起 20.00元×200笔'}]
        request['month'] = '2026-08'
        settlement.save_ledger(request)
        settlement.save_channel_company({'channel': '甲', 'company': '甲测试有限公司'})
        data = settlement.statement_data('2026-08', '甲')
        self.assertEqual(len(data['details']), 2)
        self.assertEqual(data['details'][0]['end'], '2026-08-14')
        self.assertEqual(data['details'][1]['start'], '2026-08-15')
        self.assertEqual(sum(Decimal(d['total']) for d in data['details']), Decimal(data['total']))
        with zipfile.ZipFile(io.BytesIO(build_statement_xlsx(data))) as z:
            for name in z.namelist():
                if name.endswith('.xml'): ET.fromstring(z.read(name))
            root = ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
            cells = {c.get('r'): c for c in root.findall('.//{'+NS+'}c')}
            self.assertEqual(cells['E8'].find('{'+NS+'}f').text, 'SUM(E6:E7)')
            self.assertEqual(cells['E8'].find('{'+NS+'}v').text, '5800.00')
            self.assertEqual(cells['E7'].find('{'+NS+'}f').text, 'ROUND(C7*D7,2)')
            self.assertEqual(cells['A2'].find('.//{'+NS+'}t').text, '致：甲测试有限公司')

    def test_supplier_invoice_is_channel_owned_and_separate_from_upstream(self):
        request = self.request()
        request['data']['events'] = [
            {'kind': 'supplier_invoice', 'channel': '甲', 'product': '山西会员',
             'date': '2026-10-01', 'amount': '1525', 'vouchers': []},
            {'kind': 'invoice', 'product': '山西会员', 'date': '2026-10-02', 'amount': '2025', 'vouchers': []},
            {'kind': 'payment', 'product': '山西会员', 'date': '2026-10-03', 'amount': '2025', 'confirmed': True, 'vouchers': []}]
        result = settlement.save_ledger(request)
        supplier, upstream_invoice, receipt = result['data']['events']
        self.assertEqual(supplier['channel'], '甲')
        self.assertEqual(supplier['product'], '')
        self.assertEqual(upstream_invoice['product'], '山西会员')
        self.assertEqual(upstream_invoice['channel'], '')
        self.assertEqual(receipt['amount'], '2025.00')
        request['version'] = 1
        request['data']['events'][0]['channel'] = ''
        with self.assertRaises(ValueError):
            settlement.save_ledger(request)

    def test_combined_payment_cross_month_and_overpayment_guard(self):
        september = settlement.save_ledger(self.request())
        october = self.request(); october['month'] = '2026-10'
        october = settlement.save_ledger(october)
        first = september['data']['costs'][0]['id']
        second = october['data']['costs'][0]['id']
        payment = {'channel': '甲', 'date': '2026-10-15', 'amount': '2000', 'confirmed': True,
                   'number': 'bank-0001', 'allocations': [
                       {'month': '2026-09', 'costId': first, 'amount': '1525'},
                       {'month': '2026-10', 'costId': second, 'amount': '475'}]}
        result = settlement.save_payout(payment)
        self.assertEqual(result['costs'][0]['paid'], '475.00')
        self.assertEqual(result['costs'][1]['paid'], '1525.00')
        with self.assertRaisesRegex(ValueError, '流水号'):
            settlement.save_payout(payment)
        payment['number'] = 'bank-0002'
        with self.assertRaisesRegex(ValueError, '未付余额'):
            settlement.save_payout(payment)
        request = self.request(); request['version'] = 1; request['data']['costs'] = []
        with self.assertRaisesRegex(ValueError, '已有付款'):
            settlement.save_ledger(request)

    def test_unallocated_payment_requires_explicit_advance(self):
        payment = {'channel': '甲', 'date': '2026-10-15', 'amount': '200', 'allocations': [], 'confirmed': True}
        with self.assertRaisesRegex(ValueError, '预付款'):
            settlement.save_payout(payment)
        payment['allowAdvance'] = True
        result = settlement.save_payout(payment)
        self.assertEqual(result['payouts'][0]['advance'], '200.00')

    def test_recognition_prefers_receipt_amount_over_account_numbers(self):
        result = parse_fields('收款户名：渠道甲有限公司\n收款账号：1234567890\n交易金额：18,000.00\n交易日期：2026-10-15\n交易流水号：BANK20261015001')
        self.assertEqual(result['amount'], '18000.00')
        self.assertEqual(result['date'], '2026-10-15')
        self.assertEqual(result['number'], 'BANK20261015001')
        self.assertIsNone(parse_fields('¥100.00\n¥200.00')['amount'])
        invoice = parse_fields('发票号码：\n开票日期：\n26372000000000000001\n2026年09月15日\n合计 ¥100.00 ¥6.00\n价税合计（大写） 壹佰零陆元 ¥106.00\n（小写）')
        self.assertEqual(invoice['amount'], '106.00')
        self.assertEqual(invoice['date'], '2026-09-15')
        self.assertEqual(invoice['number'], '26372000000000000001')


if __name__ == '__main__':
    unittest.main()

    def test_unpriced_other_product_does_not_block_saving_valid_cost_draft(self):
        request = self.request()
        request['data']['products'][0]['bookingCount'] = 100
        request['data']['products'].append({'product':'四川医保宝会员','unitPrice':'','bookingCount':4,
            'actualIncome':None,'refundDeduction':'0','costsConfirmed':False})
        request['data']['costs'][0].update(amount='12.2',quantity=3473)
        saved = settlement.save_ledger(request)
        self.assertEqual(saved['data']['costs'][0]['amount'],'12.20')
        self.assertEqual(saved['data']['costs'][0]['quantity'],3473)
        self.assertIsNone(saved['data']['products'][1]['unitPrice'])
        self.assertIsNone(saved['data']['calculationAudit']['netIncome'])
        self.assertIsNone(saved['data']['calculationAudit']['profit'])
        import finance_center
        self.assertIsNone(finance_center.overview()['months'][0]['receivable'])
        request.update(version=saved['version'],data=saved['data'],action='confirm')
        with self.assertRaisesRegex(ValueError,'四川医保宝会员'):
            settlement.save_ledger(request)
        self.assertEqual(settlement.load_ledger('2026-09')['version'],saved['version'])
        request['data']['products'][1]['unitPrice']='10'
        confirmed=settlement.save_ledger(request)
        self.assertEqual(confirmed['data']['workflowStatus'],'confirmed')
        self.assertEqual(confirmed['data']['calculationAudit']['netIncome'],'2065.00')

    def test_missing_price_can_use_explicit_actual_income_but_invalid_price_still_fails(self):
        request=self.request()
        request['data']['products'][0].update(unitPrice=None,actualIncome='500',costsConfirmed=True)
        request['action']='confirm'
        saved=settlement.save_ledger(request)
        self.assertEqual(saved['data']['calculationAudit']['netIncome'],'500.00')
        request.update(version=saved['version'],action='draft')
        request['data']['products'][0]['unitPrice']='不是金额'
        with self.assertRaises(ValueError):
            settlement.save_ledger(request)
