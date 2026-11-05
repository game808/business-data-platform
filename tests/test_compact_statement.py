import io
import unittest
import zipfile
from xml.etree import ElementTree as ET
from statement_export import build_statement_xlsx,q
class CompactStatementTests(unittest.TestCase):
 def test_five_columns_dates_and_totals_preserved(self):
  details=[{'start':'2026-09-01 00:00:00','end':'2026-09-30 23:59:59','product':'测试产品','quantity':2,'price':'18','total':'36'},{'start':'2026-09-01 12:30:00','end':'2026-09-30 23:59:59','product':'调价产品','quantity':3,'price':'20','total':'60'}]
  value={'issuer':'测试公司','company':'测试渠道','month':'2026-09','end':'2026-09-30','total':'96','details':details}
  with zipfile.ZipFile(io.BytesIO(build_statement_xlsx(value))) as z:
   root=ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
   self.assertEqual(len(root.find(q('cols'))),5)
   self.assertEqual(root.find(q('pageSetup')).get('fitToHeight'),'1')
   self.assertIn('_xlnm.Print_Area',z.read('xl/workbook.xml').decode())
   self.assertEqual(root.find(q('sheetViews')).find(q('sheetView')).get('zoomScale'),'100')
   self.assertEqual(root.find(q('cols'))[1].get('width'),'39')
   cells={c.get('r'):c for row in root.find(q('sheetData')) for c in row}
   self.assertFalse(any(ref.startswith('F') for ref in cells))
   self.assertIn('9.1-9.30',''.join(cells['A6'].itertext()))
   self.assertIn('12:30',''.join(cells['A7'].itertext()))
   self.assertEqual(cells['E8'].find(q('f')).text,'SUM(E6:E7)')
   self.assertEqual(cells['E8'].find(q('v')).text,'96')
   self.assertTrue(all('F' not in m.get('ref') for m in root.find(q('mergeCells'))))
 def test_non_midnight_hour_price_boundaries_keep_time(self):
  rows=[{'start':'2026-08-01 00:00:00','end':'2026-08-20 16:59:59','product':'测试产品','quantity':2,'price':'19','total':'38'},{'start':'2026-08-20 17:00:00','end':'2026-08-31 23:59:59','product':'测试产品','quantity':3,'price':'21','total':'63'}]
  value={'issuer':'测试公司','company':'测试渠道','month':'2026-08','end':'2026-08-31','total':'101','details':rows}
  with zipfile.ZipFile(io.BytesIO(build_statement_xlsx(value))) as z:
   root=ET.fromstring(z.read('xl/worksheets/sheet1.xml'));cells={c.get('r'):c for r in root.find(q('sheetData')) for c in r}
   self.assertIn('16:59:59',''.join(cells['A6'].itertext()))
   self.assertIn('17:00',''.join(cells['A7'].itertext()))
   self.assertEqual(cells['E8'].find(q('v')).text,'101')
   styles=ET.fromstring(z.read('xl/styles.xml'))
   self.assertTrue(all(c.get('rgb')=='FF94A7BA' for b in styles.find(q('borders')) for e in b if e.get('style') for c in e if c.tag==q('color')))
 def test_deduction_keeps_amount_and_appears_after_service(self):
  from statement_export import prepare_statement
  rows=[{'start':'2026-09-01','end':'2026-09-30','product':'渠道扣罚','quantity':None,'price':None,'total':'-5.25'}, {'start':'2026-09-01','end':'2026-09-30','product':'服务费','quantity':2,'price':'18','total':'36.00'}]
  value={'issuer':'测试公司','company':'测试渠道','month':'2026-09','end':'2026-09-30','total':'30.75','details':rows}
  prepared=prepare_statement(value)
  self.assertEqual(prepared['quantityTotal'],2)
  self.assertEqual(prepared['details'][-1]['total'],'-5.25')
  self.assertEqual(value['details'][0]['product'],'渠道扣罚')
  with zipfile.ZipFile(io.BytesIO(build_statement_xlsx(value))) as z:
   root=ET.fromstring(z.read('xl/worksheets/sheet1.xml'));cells={c.get('r'):c for r in root.find(q('sheetData')) for c in r}
   self.assertEqual(cells['E7'].find(q('v')).text,'-5.25')
   self.assertIsNone(cells['E7'].find(q('f')))
   self.assertEqual(cells['E8'].find(q('v')).text,'30.75')
   self.assertEqual(cells['E8'].find(q('f')).text,'SUM(E6:E7)')
  value['total']='36.00'
  with self.assertRaisesRegex(ValueError,'明细与合计不一致'):
   build_statement_xlsx(value)

 def test_short_download_filename(self):
  from statement_export import statement_filename
  self.assertEqual(statement_filename('2026-09','匠心慧巨'),'2026.9月权益对账单（匠心慧巨）.xlsx')
  self.assertEqual(statement_filename('2026-11','杭州翔宇'),'2026.11月权益对账单（杭州翔宇）.xlsx')
  self.assertEqual(statement_filename('2026-09','渠道/测试'),'2026.9月权益对账单（渠道_测试）.xlsx')
