import copy
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
import storage
import settlement
import rights_penalties as penalties


class PenaltyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patch = patch.object(storage, 'DB_PATH', Path(self.temp.name)/'test.db')
        self.patch.start()
        storage.init_storage()
        settlement.init_settlement()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def penalty(self, kind, amount):
        value = {'month':'2026-09', 'date':'2026-10-01', 'product':'山西会员', 'channel':'甲',
                 'kind':kind, 'amount':amount, 'reason':'测试核对', 'version':0}
        penalties.save(value)
        return penalties.list_records()[0]

    def ledger(self):
        return {'products':[{'product':'山西会员','unitPrice':'20.25','actualIncome':'200.00',
                             'refundDeduction':'0','costsConfirmed':True,'bookingCount':10}],
                'costs':[{'id':'c1','product':'山西会员','channel':'甲','label':'推广费','mode':'unit',
                          'amount':'10','quantity':10,'priceSegments':[]}], 'events':[]}

    def test_directions_precision_idempotence_and_statement_reconciliation(self):
        for kind, amount in [('upstream','10.55'), ('channel_deduct','20.10'), ('channel_cost','3.25')]:
            self.penalty(kind, amount)
        data = self.ledger()
        data['penalties'] = penalties.list_records('2026-09')
        penalties.apply_snapshot(data, '2026-09', True)
        self.assertEqual(Decimal(data['products'][0]['penaltyDeduction']), Decimal('10.55'))
        total = sum((settlement.cost_total(c) for c in data['costs']), Decimal(0))
        self.assertEqual(total, Decimal('83.15'))
        self.assertEqual(Decimal('200')-Decimal('10.55')-total, Decimal('106.30'))
        first = copy.deepcopy(data)
        penalties.apply_snapshot(data, '2026-09', True)
        self.assertEqual(data, first)
        saved = settlement.save_ledger({'month':'2026-09','version':0,'data':data})
        settlement.save_channel_company({'channel':'甲','company':'甲测试公司'})
        statement = settlement.statement_data('2026-09','甲')
        self.assertEqual(sum(Decimal(r['total']) for r in statement['details']), Decimal(statement['total']))
        self.assertEqual(Decimal(statement['total']), Decimal('83.15'))
        saved_again = settlement.save_ledger({'month':'2026-09','version':1,'data':saved['data']})
        self.assertEqual(sum(settlement.cost_total(c) for c in saved_again['data']['costs']), Decimal('83.15'))

    def test_central_edits_and_delete_do_not_rewrite_saved_snapshot(self):
        record = self.penalty('upstream','10.00')
        data = self.ledger();data['penalties']=[record]
        settlement.save_ledger({'month':'2026-09','version':0,'data':data})
        penalties.save({**record,'amount':'20.00'})
        self.assertEqual(settlement.load_ledger('2026-09')['data']['products'][0]['penaltyDeduction'], '10.00')
        with self.assertRaisesRegex(ValueError,'已变化'):
            penalties.save({**record,'amount':'30.00'})
        latest=penalties.list_records()[0]
        penalties.save({'id':latest['id'],'version':latest['version'],'action':'delete'})
        self.assertTrue(penalties.list_records()[0]['deleted'])
        deleted=penalties.list_records()[0]
        penalties.save({'id':deleted['id'],'version':deleted['version'],'action':'restore'})
        self.assertFalse(penalties.list_records()[0]['deleted'])
        self.assertEqual(settlement.load_ledger('2026-09')['version'],1)

    def test_segmented_statement_keeps_original_prices_and_separate_deduction(self):
        data = self.ledger()
        data['costs'][0].update(mode='fixed', amount='100', priceSegments=[
            {'start':'2026-09-01','end':'2026-09-15','price':'10','quantity':4},
            {'start':'2026-09-16','end':'2026-09-30','price':'20','quantity':3}])
        data['penalties']=[self.penalty('channel_deduct','10.01')]
        settlement.save_ledger({'month':'2026-09','version':0,'data':data})
        settlement.save_channel_company({'channel':'甲','company':'甲测试公司'})
        statement=settlement.statement_data('2026-09','甲')
        self.assertEqual([Decimal(r['total']) for r in statement['details']], [Decimal('-10.01'),Decimal('40'),Decimal('60')])
        self.assertEqual(Decimal(statement['total']), Decimal('89.99'))

    def test_over_deduction_blocks_save_and_paid_capacity_is_protected(self):
        data=self.ledger()
        settlement.save_ledger({'month':'2026-09','version':0,'data':data})
        settlement.save_payout({'channel':'甲','date':'2026-10-01','amount':'80','confirmed':True,
            'payee':'甲','allocations':[{'month':'2026-09','costId':'c1','amount':'80'}]})
        data['penalties']=[self.penalty('channel_deduct','30')]
        penalties.apply_snapshot(data,'2026-09')
        self.assertTrue(data['penaltyIssues'])
        with self.assertRaisesRegex(ValueError,'可抵扣'):
            settlement.save_ledger({'month':'2026-09','version':1,'data':data})
        self.assertEqual(settlement.load_ledger('2026-09')['version'],1)
        data['penalties'][0]['amount']='20.00'
        saved=settlement.save_ledger({'month':'2026-09','version':1,'data':data})
        self.assertEqual(settlement.cost_total(saved['data']['costs'][0]),Decimal('80'))

    def test_price_deletion_allows_correction_and_preserves_existing_snapshots(self):
        request={'channel':'甲','product':'山西会员','effective':'2026-09-01 12:30','amount':'15','note':'填错'}
        original=settlement.save_price(request)['prices'][0]
        data=self.ledger();settlement.save_ledger({'month':'2026-09','version':0,'data':data})
        settlement.delete_price({'id':original['id'],'createdAt':original['created_at']})
        self.assertEqual(settlement.list_prices(),[])
        self.assertEqual(len(settlement.deleted_prices()),1)
        settlement.restore_price({'id':original['id']})
        settlement.delete_price({'id':original['id'],'createdAt':original['created_at']})
        settlement.save_price({**request,'amount':'16'})
        with self.assertRaisesRegex(ValueError,'已有新价格'):
            settlement.restore_price({'id':original['id']})
        self.assertEqual(settlement.load_ledger('2026-09')['data']['costs'][0]['amount'],'10.00')

    def test_penalty_validation(self):
        for amount in ['NaN','Infinity','-1','0']:
            with self.assertRaises(ValueError):
                self.penalty('upstream',amount)
        with self.assertRaisesRegex(ValueError,'归属月份'):
            penalties.snapshot([self.penalty('upstream','1')],'2026-08')
