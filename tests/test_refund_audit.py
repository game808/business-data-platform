import unittest
from datetime import date
from decimal import Decimal
import refund_sync
from refund_sync import build_refund_audit


class RefundAuditTests(unittest.TestCase):
    def audit(self, amounts, original='2026-08-08', matched=True):
        events = [dict(phone='13800000001', product='产品', original=date.fromisoformat(original),
                       registered=date.fromisoformat(day), amount=Decimal(amount) if amount is not None else None)
                  for day, amount in amounts]
        bookings = {('13800000001', '产品', original[:7]): {original}} if matched else {}
        return build_refund_audit(events, bookings)

    def test_supplements_share_allowance_and_order_does_not_matter(self):
        result = self.audit([('2026-09-20', '20'), ('2026-08-10', '10'),
                             ('2026-09-01', '10'), ('2026-08-12', '20')])
        self.assertEqual(result['checkedGroups'], 1)
        self.assertEqual(result['overRefundGroups'], 0)
        self.assertEqual(result['pendingGroups'], 0)

    def test_each_month_includes_booking_month(self):
        for day, amount in [('2026-08-10', '30'), ('2026-09-10', '60'), ('2026-10-10', '90')]:
            self.assertEqual(self.audit([(day, amount)])['overRefundGroups'], 0)

    def test_prior_refunds_count_against_next_month_and_precise_cents(self):
        row = self.audit([('2026-08-10', '30'), ('2026-09-10', '30.01')])['rows'][0]
        self.assertEqual(Decimal(row['maxExcessAmount']), Decimal('0.01'))
        self.assertEqual(row['registrationCount'], 2)

    def test_historical_overpayment_remains_flagged(self):
        row = self.audit([('2026-08-10', '60'), ('2026-09-10', '0')])['rows'][0]
        self.assertTrue(row['overRefund'])
        self.assertEqual(Decimal(row['maxExcessAmount']), 30)
        self.assertEqual(Decimal(row['excessAmount']), 0)

    def test_refund_rows_are_attributed_to_their_own_business_by_timestamp(self):
        """同号办了两个山西业务：退费表业务名称写错时，按办理时间归到各自的业务，不合并判多退。"""
        longteng, jinjiang = '山西移动-龙腾出行机场随心行联合会员', '山西移动-锦江荟金卡会员联合会员'
        events = [
            dict(phone='13800000002', product=longteng, original=date(2026, 9, 14),
                 registered=date(2026, 11, 3), amount=Decimal('90'),
                 rawOriginal='2026-09-14 09:25:51.000001'),
            dict(phone='13800000002', product=longteng, original=date(2026, 10, 18),
                 registered=date(2026, 11, 3), amount=Decimal('60'),
                 rawOriginal='2026-10-18 12:14:51'),
        ]
        bookings = {('13800000002', longteng, '2026-09'): {'2026-09-14'},
                    ('13800000002', jinjiang, '2026-10'): {'2026-10-18'}}
        stamps = {'13800000002': {
            '2026-09-14 11:40:41': {(longteng, '2026-09')},
            '2026-10-18 12:14:51': {(jinjiang, '2026-10')},
        }}
        result = build_refund_audit(events, bookings, stamps)
        self.assertEqual(result['checkedGroups'], 2)
        self.assertEqual(result['overRefundGroups'], 0)

    def test_unmatched_records_are_pending_not_false_overpayments(self):
        result = self.audit([('2026-09-10', '100')], matched=False)
        self.assertEqual(result['pendingGroups'], 1)
        self.assertEqual(result['overRefundGroups'], 0)
        self.assertIsNone(result['rows'][0]['allowance'])

    def test_cross_year(self):
        self.assertEqual(self.audit([('2027-01-10', '60')], original='2026-12-08')['overRefundGroups'], 0)

    def test_invalid_amount_is_pending(self):
        self.assertEqual(self.audit([('2026-09-10', None)])['pendingGroups'], 1)

    def test_same_booking_month_does_not_require_matching_calendar_day(self):
        event = dict(phone='13800000001', product='产品', original=date(2026, 8, 14),
                     registered=date(2026, 8, 27), amount=Decimal('30'))
        bookings = {('13800000001', '产品', '2026-08'): {'2026-08-18'}}
        audit = build_refund_audit([event], bookings)
        self.assertEqual(audit['pendingGroups'], 0)
        self.assertEqual(audit['rows'], [])
        audit = build_refund_audit([{**event, 'amount': Decimal('60')}], bookings)
        self.assertEqual(audit['pendingGroups'], 0)
        self.assertEqual(audit['overRefundGroups'], 1)
        self.assertEqual(audit['rows'][0]['excessAmount'], '30')
        # 退费表原办理时间填成 8 月，但办理记录实际在 9 月：号码+产品一致即匹配，
        # 办理月份以办理记录为准，时间对不上不再视为异常（不报未匹配、不进入核对）。
        audit = build_refund_audit([event], {('13800000001', '产品', '2026-09'): {'2026-09-18'}})
        self.assertEqual(audit['pendingGroups'], 0)
        self.assertEqual(audit['overRefundGroups'], 0)
        self.assertEqual(audit['rows'], [])


class DateOnlyOriginalMatchTests(unittest.TestCase):
    """退费表只填日期（00:00:00）时，也要按办理日期唯一对上正确的业务与办理月。"""

    def test_date_only_original_date_matches_other_product(self):
        bookings = {('15000000000', '锦江', '2026-08'): {'2026-08-21'},
                    ('15000000000', '龙腾', '2026-09'): {'2026-09-22'}}
        timestamps = {'15000000000': {'2026-08-21 15:49:57': {('锦江', '2026-08')},
                                      '2026-09-22 13:19:06': {('龙腾', '2026-09')}}}
        dates = {'15000000000': {'2026-08-21': {('锦江', '2026-08')},
                                 '2026-09-22': {('龙腾', '2026-09')}}}
        events = [
            {'phone': '15000000000', 'product': '锦江', 'original': date(2026, 8, 21),
             'registered': date(2026, 9, 13), 'amount': Decimal(60), 'rawOriginal': '2026-08-21 15:49:55.999998'},
            {'phone': '15000000000', 'product': '锦江', 'original': date(2026, 9, 22),
             'registered': date(2026, 9, 23), 'amount': Decimal(30), 'rawOriginal': '2026-09-22 00:00:00'},
        ]
        audit = refund_sync.build_refund_audit(events, bookings, timestamps, None, dates)
        products = {(row['product'], row['cohortMonth']) for row in audit['rows']}
        self.assertNotIn('龙腾', {name for name, _ in products})
        self.assertNotIn('锦江', {name for name, _ in products})
