import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import storage
import settlement
import finance_center

class FinanceCenterTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.patch=patch.object(storage,'DB_PATH',Path(self.temp.name)/'test.db')
        self.patch.start();storage.init_storage();settlement.init_settlement()
        self.data={'products':[{'product':'测试产品','unitPrice':'20','bookingCount':10,'actualIncome':'200','refundDeduction':'0','costsConfirmed':True}],
                   'costs':[{'id':'c1','product':'测试产品','channel':'测试渠道','label':'推广费','mode':'unit','amount':'10','quantity':10}],
                   'events':[]}
    def tearDown(self):
        self.patch.stop();self.temp.cleanup()
    def save(self,version=0,action='draft'):
        return settlement.save_ledger({'month':'2026-10','version':version,'data':copy.deepcopy(self.data),'action':action})
    def test_confirmation_and_editing_preserve_prior_confirmed_snapshot(self):
        self.save()
        self.assertEqual(finance_center.overview()['attention']['draftMonths'],1)
        self.save(1,'confirm')
        old=finance_center.version('2026-10',2)
        self.assertEqual(old['data']['workflowStatus'],'confirmed')
        self.data['costs'][0]['amount']='11'
        self.save(2)
        self.assertEqual(finance_center.version('2026-10',2),old)
        self.assertEqual(finance_center.history('2026-10')['rows'][0]['status'],'draft')
        self.assertEqual(len(finance_center.history('2026-10')['rows']),3)
    def test_incomplete_cost_can_save_draft_but_cannot_confirm(self):
        self.data['costs'][0]['quantity']=None
        self.save()
        with self.assertRaisesRegex(ValueError,'补齐'):
            self.save(1,'confirm')
        self.assertEqual(settlement.load_ledger('2026-10')['version'],1)
    def test_unallocated_advance_does_not_reduce_month_payable(self):
        self.save()
        settlement.save_payout({'channel':'测试渠道','date':'2026-11-03','amount':'30','confirmed':True,'allowAdvance':True,'allocations':[{'month':'2026-10','costId':'c1','amount':'20'}],'vouchers':[]})
        snapshot=finance_center.overview()
        self.assertEqual(snapshot['months'][0]['payable'],'80.00')
        self.assertEqual(snapshot['months'][0]['receivable'],'200.00')
    def test_missing_income_is_not_reported_as_zero(self):
        self.data['products'][0]['actualIncome']=None
        self.data['products'][0]['bookingCount']=None
        self.save()
        self.assertIsNone(finance_center.overview()['months'][0]['receivable'])
