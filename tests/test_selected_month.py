import unittest
from analytics import infer_business_mapping
from dashboards import _fixed_dashboard, _dataset_response
from xlsx_export import build_manager_monthly_xlsx
import upload_progress
import zipfile
import io

class SelectedMonthTests(unittest.TestCase):
    def test_selected_month_keeps_annual_totals_and_changes_daily_faces(self):
        rows = [{'日期': d, '分销商': '甲', '订单号': str(i), '充值金额': n, '面值': n, '进货渠道': '青海移动(文航)'}
                for i, (d, n) in enumerate([('2025-08-03', 25), ('2026-07-03', 50), ('2026-08-03', 100), ('2026-09-01', 300)])]
        dataset = {'id':'test','fileName':'test.xlsx','rowCount':len(rows),'records':rows}
        mapping = infer_business_mapping(rows, 'qinghai_topup')
        original = _fixed_dashboard(dataset, mapping)
        selected = _fixed_dashboard(dataset, mapping, '2026-08')
        self.assertEqual(selected['monthly']['latestPeriod'], '2026-08')
        self.assertEqual(selected['monthly']['amount'], 100)
        self.assertEqual(selected['monthly']['previousAmount'], 50)
        self.assertEqual(selected['monthly']['yoyAmount'], 25)
        self.assertEqual(selected['daily']['latestPeriod'], '2026-08-03')
        self.assertEqual([r['period'] for r in selected['currentMonthDailyRows']], ['2026-08-03'])
        self.assertEqual(selected['distributorMonthlyFaces'][0]['amount'], 100)
        self.assertEqual(selected['yearly'], original['yearly'])
        self.assertEqual(selected['monthlyRows'], original['monthlyRows'])
        self.assertEqual(selected['distributorMonthlyRows'], original['distributorMonthlyRows'])
        self.assertEqual(selected['annualAsOfDate'], original['daily']['latestPeriod'])
        self.assertFalse(selected['comparisonDetails']['sameProgress'])
        with self.assertRaises(ValueError): _fixed_dashboard(dataset, mapping, '2026-06')

    def test_import_summary_counts_status_before_booking_date(self):
        rows=[{'手机号':'13800000001','办理时间':'2026-08-01','分销商':'甲','产品名称':'广西电信-龙腾出行机场随心行联合会员','状态':s} for s in ['新增','留存']]
        schema={'businessType':'rights_product','retentionMonth':'2026-09'}
        result=_dataset_response('test',{'fileName':'9月.xlsx','records':rows,'schema':schema})
        self.assertEqual(result['importSummary']['newRows'],1)
        self.assertEqual(result['importSummary']['retentionRows'],1)

    def test_manager_month_export_only_contains_selected_column(self):
        data={'businessType':'manager_topup','displayYear':'2026','exportMonth':'2026-08','entityMonthlyRows':[{'period':'2026-08','city':'黄南','manager':'测试','primary':100,'count':2}]}
        content=build_manager_monthly_xlsx(data)
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            sheet=z.read('xl/worksheets/sheet1.xml').decode()
        self.assertIn('2026-08',sheet)
        self.assertNotIn('2026-09',sheet)

class UploadProgressTests(unittest.TestCase):
    def test_progress_is_scoped_and_expires(self):
        token='a'*32
        upload_progress.update(token,'reading')
        self.assertEqual(upload_progress.status(token)['stage'],'reading')
        upload_progress.update(token,'saving')
        self.assertEqual(upload_progress.status(token)['stage'],'saving')
        self.assertEqual(upload_progress.status('b'*32)['stage'],'pending')
        from unittest.mock import patch
        with patch('upload_progress.time.monotonic',return_value=10**12):
            self.assertEqual(upload_progress.status(token)['stage'],'pending')
