import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import settlement
import storage


class SettlementIndexTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = patch.object(storage, 'DB_PATH', Path(self.folder.name)/'test.db')
        self.path.start()
        storage.init_storage()
        settlement.init_settlement()

    def tearDown(self):
        self.path.stop()
        self.folder.cleanup()

    def event(self, product, amount='30', number='', vouchers=None, kind='invoice', **extra):
        return dict(kind=kind, product=product, channel='', amount=amount,
                    number=number, vouchers=vouchers or [], confirmed=True, **extra)

    def seed(self, month, events=None, costs=None):
        with storage._connection() as db:
            db.execute('INSERT INTO rights_ledgers VALUES(?,?,?,?)',
                       (month, 1, json.dumps(dict(products=[], events=events or [], costs=costs or [])), 'now'))

    def validate(self, events, month='2026-09'):
        with storage._connection() as db:
            settlement.validate_event_allocations(db, month, events)

    def test_bridge_merges_multiple_groups_before_cap_validation(self):
        self.seed('2026-08', [self.event('A', number='one', documentTotal='100'),
                              self.event('B', vouchers=['voucher'], documentTotal='100')])
        self.validate([self.event('C', '40', number='one', vouchers=['voucher'], documentTotal='100')])
        with self.assertRaisesRegex(ValueError, '超过'):
            self.validate([self.event('C', '41', number='one', vouchers=['voucher'], documentTotal='100')])

    def test_unchanged_legacy_duplicate_remains_savable_but_changes_checked(self):
        events = [self.event('A', number='same'), self.event('B', number='same')]
        self.seed('2026-09', events)
        self.validate(events)
        with self.assertRaisesRegex(ValueError, '总金额'):
            self.validate([events[0], {**events[1], 'amount': '31'}])

    def test_kind_namespace_unconfirmed_payment_and_unkeyed_events(self):
        self.seed('2026-08', [self.event('A', '100', number='same', kind='payment', documentTotal='100')])
        self.validate([self.event('B', '100', number='same', documentTotal='100')])
        self.validate([{**self.event('B', '1000', number='same', kind='payment'), 'confirmed': False}])
        self.validate([self.event('A'), self.event('A')])

    def test_statement_list_reads_single_snapshot_without_per_month_load(self):
        for month in ['2026-08', '2026-09']:
            self.seed(month, costs=[dict(channel='甲', amount='12.50', mode='unit', quantity=2),
                                    dict(channel='甲', amount=None, mode='fixed'),
                                    dict(channel='其他', amount='999', mode='fixed')])
        queries = []
        connect = storage._connect
        def traced():
            db = connect()
            db.set_trace_callback(queries.append)
            return db
        with patch.object(storage, '_connect', side_effect=traced), patch.object(settlement, 'load_ledger', side_effect=AssertionError('per-month read')):
            result = settlement.statement_list()
        self.assertEqual(result['months'], ['2026-09', '2026-08'])
        self.assertEqual(len(result['rows']), 2)
        self.assertEqual(result['rows'][0]['total'], '25.00')
        self.assertEqual(result['rows'][0]['pending'], 1)
        self.assertEqual(len([q for q in queries if q.startswith('SELECT')]), 2)
