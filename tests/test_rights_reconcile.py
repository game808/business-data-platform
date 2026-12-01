import unittest
from datetime import date

from rights_reconcile import (build_orders, distributor_diff, order_key,
                              refund_link, retention_check, topup_check)


def booking(phone='13800000001', product='山西移动-龙腾', day='2026-09-10', **extra):
    return {'phone': phone, 'product': product, 'date': date.fromisoformat(day),
            'distributor': '渠道A', **extra}


class OrderKeyTests(unittest.TestCase):
    def test_order_number_wins_over_natural_key(self):
        self.assertEqual(order_key('138', 'P', date(2026, 9, 10), 'A1'), ('order', 'A1'))
        self.assertEqual(order_key('138', 'P', date(2026, 9, 10)), ('natural', '138', 'P', '2026-09-10'))

    def test_same_key_is_marked_duplicate_and_counted_once(self):
        rows = [booking(), booking(), booking(day='2026-09-11')]
        result = build_orders(rows)
        self.assertEqual(result['rawCount'], 3)
        self.assertEqual(result['uniqueCount'], 2)
        self.assertEqual(result['duplicateRowCount'], 1)
        self.assertEqual(result['duplicates'][0]['count'], 2)
        self.assertEqual(result['duplicates'][0]['rows'][0]['phone'], '13800000001')


class RetentionTests(unittest.TestCase):
    def orders(self):
        return build_orders([booking(phone='1'), booking(phone='2'), booking(phone='3'),
                             booking(phone='4', product='其他产品')])['orders']

    def test_status_enum_drives_retained_and_lost(self):
        retention = [
            {'phone': '1', 'product': '山西移动-龙腾', 'status': '生效'},
            {'phone': '2', 'product': '山西移动-龙腾', 'status': '已退订'},
        ]
        result = retention_check(self.orders(), retention)
        self.assertEqual(result['base'], 4)
        self.assertEqual(result['retained'], 1)
        self.assertEqual(result['nonRetained'], 1)
        self.assertEqual(result['lost'], 2)
        self.assertEqual(result['retentionRate'], 25.0)

    def test_missing_status_column_counts_as_retained(self):
        retention = [{'phone': '1', 'product': '山西移动-龙腾', 'status': ''}]
        result = retention_check(self.orders(), retention)
        self.assertEqual(result['retained'], 1)

    def test_unknown_status_follows_config(self):
        retention = [{'phone': '1', 'product': '山西移动-龙腾', 'status': '待激活'}]
        kept = retention_check(self.orders(), retention)
        lost = retention_check(self.orders(), retention, {'unknownStatus': '流失'})
        self.assertEqual(kept['retained'], 1)
        self.assertEqual(lost['nonRetained'], 1)
        self.assertEqual(kept['unknownStatus'], {'待激活': 1})

    def test_orphans_are_listed(self):
        retention = [{'phone': '9', 'product': '山西移动-龙腾', 'status': '生效'}]
        result = retention_check(self.orders(), retention)
        self.assertEqual([(row['phone'], row['product']) for row in result['orphans']],
                         [('9', '山西移动-龙腾')])

    def test_dispatch_outside_window_is_flagged_not_used_for_matching(self):
        retention = [{'phone': '1', 'product': '山西移动-龙腾', 'status': '生效',
                      'dispatch': date(2026, 9, 1)}]
        result = retention_check(self.orders(), retention, {'snapshotDate': '2026-09-30'})
        self.assertEqual(result['retained'], 1)
        self.assertEqual(result['invalidDispatches'][0]['problems'], ['下发时间早于办理时间'])
        self.assertEqual(result['snapshotDate'], date(2026, 9, 30))


class RefundLinkTests(unittest.TestCase):
    def orders(self):
        return build_orders([booking(phone='1', day='2026-09-10'),
                             booking(phone='2', day='2026-09-20')])['orders']

    def refund(self, **extra):
        return {'bookingPhone': '1', 'product': '山西移动-龙腾', 'bookingDate': date(2026, 9, 28),
                'refundPhone': '13900000000', 'refundDate': date(2026, 10, 2),
                'distributor': '渠道B', 'amount': 30, **extra}

    def test_month_only_key_matches_across_days(self):
        result = refund_link([self.refund()], self.orders())
        self.assertEqual(result['linkedCount'], 1)
        self.assertEqual(result['linked'][0]['phone'], '1')
        self.assertEqual(result['linked'][0]['distributor'], '渠道A')

    def test_unmatched_goes_to_its_own_list(self):
        result = refund_link([self.refund(bookingPhone='9')], self.orders())
        self.assertEqual(result['unmatchedCount'], 1)
        self.assertEqual(result['linkedCount'], 0)

    def test_one_to_many_lists_all_candidates(self):
        orders = build_orders([booking(phone='1', day='2026-09-10'),
                               booking(phone='1', day='2026-09-11')])['orders']
        result = refund_link([self.refund()], orders)
        self.assertEqual(result['ambiguousCount'], 1)
        self.assertEqual(result['ambiguous'][0]['candidateCount'], 2)

    def test_distributor_diff_uses_booking_as_truth(self):
        diffs = distributor_diff([self.refund()], self.orders())
        self.assertEqual(diffs[0]['refundDistributor'], '渠道B')
        self.assertEqual(diffs[0]['bookingDistributor'], '渠道A')


class TopupTests(unittest.TestCase):
    def refund(self, **extra):
        return {'bookingPhone': '1', 'refundPhone': '2', 'product': 'P',
                'bookingDate': date(2026, 9, 10), 'refundDate': date(2026, 9, 20),
                'amount': 30, **extra}

    def test_two_phone_columns_are_reported_separately(self):
        topups = {'1': [{'date': date(2026, 9, 12), 'result': '成功', 'amount': 30}],
                  '2': [{'date': date(2026, 9, 18), 'result': '失败', 'amount': 30}]}
        row = topup_check([self.refund()], topups)[0]
        self.assertTrue(row['办理号码']['success'])
        self.assertFalse(row['退费号码']['success'])
        self.assertTrue(row['anySuccess'])
        self.assertEqual(row['退费号码']['hitCount'], 1)

    def test_window_excludes_outside_topups(self):
        topups = {'2': [{'date': date(2026, 9, 25), 'result': '成功', 'amount': 30}]}
        row = topup_check([self.refund()], topups)[0]
        self.assertEqual(row['退费号码']['hitCount'], 0)

    def test_any_success_counts_and_amounts_are_summed(self):
        topups = {'2': [{'date': date(2026, 9, 11), 'result': '失败', 'amount': 30},
                        {'date': date(2026, 9, 12), 'result': '成功', 'amount': 50},
                        {'date': date(2026, 9, 13), 'result': '成功', 'amount': 10}]}
        row = topup_check([self.refund()], topups)[0]['退费号码']
        self.assertEqual(row['hitCount'], 3)
        self.assertEqual(row['successCount'], 2)
        self.assertEqual(row['successAmount'], 60)


if __name__ == '__main__':
    unittest.main()
