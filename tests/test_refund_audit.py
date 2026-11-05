import unittest
from datetime import date
from decimal import Decimal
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

    def test_unmatched_records_are_pending_not_false_overpayments(self):
        result = self.audit([('2026-09-10', '100')], matched=False)
        self.assertEqual(result['pendingGroups'], 1)
        self.assertEqual(result['overRefundGroups'], 0)
        self.assertIsNone(result['rows'][0]['allowance'])

    def test_cross_year(self):
        self.assertEqual(self.audit([('2027-01-10', '60')], original='2026-12-08')['overRefundGroups'], 0)

    def test_invalid_amount_is_pending(self):
        self.assertEqual(self.audit([('2026-09-10', None)])['pendingGroups'], 1)
