import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from decimal import Decimal
import storage
import settlement
import rights_penalties
from statement_export import build_statement_xlsx

class AutomaticStatementsTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.db=patch.object(storage,'DB_PATH',Path(self.temp.name)/'test.db');self.db.start()
  storage.init_storage();settlement.init_settlement()
  self.base=[{'period':'2026-09-01','timestamp':'2026-09-01 12:00:00','product':'测试产品','distributor':'甲','count':3},{'period':'2026-09-16','timestamp':'2026-09-16 12:00:00','product':'测试产品','distributor':'甲','count':2}]
 def tearDown(self):self.db.stop();self.temp.cleanup()
 def test_uploaded_rows_export_without_saved_ledger(self):
  settlement.save_price({'channel':'甲','product':'测试产品','effective':'2026-09-01','amount':'10'})
  settlement.save_price({'channel':'甲','product':'测试产品','effective':'2026-09-15','amount':'12'})
  settlement.save_channel_company({'channel':'甲','company':'甲测试公司'})
  listing=settlement.statement_list(self.base)
  self.assertEqual(listing['months'],['2026-09']);self.assertTrue(listing['rows'][0]['automatic'])
  self.assertEqual(Decimal(listing['rows'][0]['total']),Decimal('54'))
  data=settlement.statement_data('2026-09','甲',self.base)
  self.assertEqual(sum(Decimal(r['total']) for r in data['details']),Decimal('54'))
  self.assertTrue(build_statement_xlsx(data).startswith(b'PK'))
  self.assertEqual(settlement.load_ledger('2026-09')['version'],0,'export must not silently save a financial ledger')
 def test_missing_price_is_visible_and_blocks_wrong_amount(self):
  listing=settlement.statement_list(self.base);self.assertEqual(listing['rows'][0]['pending'],1)
  settlement.save_channel_company({'channel':'甲','company':'甲测试公司'})
  with self.assertRaisesRegex(ValueError,'待定价'):settlement.statement_data('2026-09','甲',self.base)
 def test_saved_snapshot_not_changed_by_new_price_or_count(self):
  value={'products':[{'product':'测试产品','unitPrice':'20','bookingCount':5,'refundDeduction':'0','costsConfirmed':True}],'costs':[{'id':'c','channel':'甲','product':'测试产品','label':'推广费','mode':'unit','amount':'7','quantity':2}],'events':[]}
  settlement.save_ledger({'month':'2026-09','version':0,'data':value})
  settlement.save_channel_company({'channel':'甲','company':'甲测试公司'})
  settlement.save_price({'channel':'甲','product':'测试产品','effective':'2026-09-01','amount':'100'})
  listing=settlement.statement_list(self.base);self.assertFalse(listing['rows'][0]['automatic']);self.assertEqual(Decimal(listing['rows'][0]['total']),Decimal('14'))
  self.assertEqual(Decimal(settlement.statement_data('2026-09','甲',self.base)['total']),Decimal('14'))
