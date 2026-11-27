import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from unittest.mock import Mock
from types import SimpleNamespace
from urllib.parse import quote
from datetime import datetime

import analytics
import app
import dashboards
import settlement
import storage
from auth_helpers import authenticated


NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'


def workbook(sheets, extra_padding=0):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        names = ''.join(f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>' for i, (name, _) in enumerate(sheets, 1))
        z.writestr('xl/workbook.xml', f'<workbook xmlns="{NS}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>{names}</sheets></workbook>')
        rels = ''.join(f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets)+1))
        z.writestr('xl/_rels/workbook.xml.rels', f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rels}</Relationships>')
        for i, (_, rows) in enumerate(sheets, 1):
            with z.open(f'xl/worksheets/sheet{i}.xml', 'w') as stream:
                stream.write(f'<worksheet xmlns="{NS}"><dimension ref="A1:XFD1048576"/><sheetData>'.encode())
                for r, cells in enumerate(rows, 1):
                    content = ''.join(f'<c r="{chr(65+c)}{r}" t="inlineStr"><is><t>{value}</t></is></c>' for c, value in enumerate(cells))
                    stream.write(f'<row r="{r}">{content}<c r="XFD{r}" s="0"/></row>'.encode())
                stream.write(b'</sheetData>')
                while extra_padding > 0:
                    n = min(extra_padding, 64*1024)
                    stream.write(b' '*n)
                    extra_padding -= n
                stream.write(b'</worksheet>')
    return out.getvalue()


class LargeRightsImportTests(unittest.TestCase):
    def test_fast_reader_keeps_dates_zero_boolean_rich_text_and_chunked_cdata(self):
        special='<c r="XFD1" s="1"/>'+'汉'*100000
        xml=f'''<worksheet xmlns="{NS}"><sheetData><row r="1">
          <c r="A1"><v>0</v></c><c r="B1" t="b"><v>0</v></c>
          <c r="C1" s="1"><v>2.5</v></c>
          <c r="D1" t="inlineStr"><is><r><t>甲&amp;</t></r><r><t>乙</t></r></is></c>
          <c r="E1" t="s"><v>0</v></c><c r="F1"><f>1+2</f><v>3</v></c>
          <c r="G1" t="inlineStr"><is><t><![CDATA[{special}]]></t></is></c>
          <c r="XFD1" s="1"/></row></sheetData></worksheet>'''
        output=io.BytesIO()
        with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as z:z.writestr('sheet.xml',xml)
        with zipfile.ZipFile(io.BytesIO(output.getvalue())) as z:
            rows=list(analytics._xlsx_sheet_rows(z,'sheet.xml',['共享文字'],{1},datetime(1899,12,30)))
        self.assertEqual(rows,[[0,False,datetime(1900,1,1,12),'甲&乙','共享文字',3,special]])

    def test_fast_reader_rejects_dtd_and_entities(self):
        output=io.BytesIO()
        with zipfile.ZipFile(output,'w') as z:
            z.writestr('sheet.xml',f'<!DOCTYPE worksheet [<!ENTITY x "test">]><worksheet xmlns="{NS}"><sheetData/></worksheet>')
        with zipfile.ZipFile(io.BytesIO(output.getvalue())) as z:
            with self.assertRaisesRegex(ValueError,'DTD'):
                list(analytics._xlsx_sheet_rows(z,'sheet.xml',[],set(),datetime(1899,12,30)))

    def test_guangxi_september_counts_include_all_channels_and_match_august(self):
        product=analytics.RIGHTS_SHEET_PRODUCTS['广西电信']
        def row(phone, date, status, channel='广州白驹'):
            return {'手机号':str(phone),'办理时间':date,'分销商':channel,'状态':status,
                    '产品名称':product,'__工作表__':'广西电信'}
        rows=[row(13400000000+i,'2026-08-01 06:10:05','新增') for i in range(7173)]
        rows += [row(13500000000+i,'2026-09-01 06:10:05','新增',
                     '成都匠心慧巨' if i < 1308 else '广州白驹') for i in range(5590)]
        rows += [row(13400000000+i,'2026-09-01 06:10:05','留存') for i in range(4205)]
        dataset={'id':'gx','fileName':'权益结算明细.xlsx','records':rows,'schema':{'businessType':'rights_product','retentionMonth':'2026-09'}}
        with patch.object(dashboards,'list_datasets',return_value=[{'datasetId':'gx','businessType':'rights_product'}]),patch.object(dashboards,'get_dataset',return_value=dataset):
            result=app._latest_dashboard('rights_product',2026)
        self.assertEqual(result['monthly']['count'],5590)
        self.assertEqual(result['channelScope']['excludedRows'],0)
        august=next(r for r in result['retention']['rows'] if r['cohortMonth']=='2026-08')
        self.assertEqual(august['baseCount'],7173)
        self.assertEqual(august['stages']['T2']['retainedCount'],4205)
        self.assertAlmostEqual(august['stages']['T2']['retentionRate'],4205/7173)

    def test_previous_fallback_32mb_limit_no_longer_rejects(self):
        payload = workbook([('Sheet1', [['日期', '金额'], ['2026-08-01', '10']])], 33*1024*1024)
        result = analytics.read_xlsx_bytes(payload)
        self.assertEqual(result, [{'日期': '2026-08-01', '金额': '10'}])

    def test_sheet_streaming_never_reads_whole_xml(self):
        payload = workbook([('Sheet1', [['日期'], ['2026-08-01']])])
        original = zipfile.ZipFile.read
        def guard(z, name, *args, **kwargs):
            if str(name).startswith('xl/worksheets/'):
                raise AssertionError('Worksheet must be streamed')
            return original(z, name, *args, **kwargs)
        with patch.object(zipfile.ZipFile, 'read', guard):
            self.assertEqual(len(analytics.read_xlsx_bytes(payload)), 1)

    def test_five_products_new_and_retained_are_separated(self):
        sheets = []
        for i, name in enumerate(analytics.RIGHTS_SHEET_PRODUCTS):
            phone = str(13800000000+i)
            sheets.append((name, [['手机号', '办理时间', '分销商', '状态'],
                [phone, '2026/8/1 6:10:05', '其他', '新增'],
                [phone, '2026/9/1 6:10:05', '其他', '上月留存']]))
        records = analytics.read_xlsx_bytes(workbook(sheets))
        self.assertEqual(len(records), 10)
        kind, mapping = app._detect_upload_business_type(records, '9月权益.xlsx')
        self.assertEqual(kind, 'rights_product')
        self.assertEqual(mapping['dateColumn'], '办理时间')
        dataset = {'id':'book', 'fileName':'9月权益.xlsx', 'records':records,
                   'schema':{'businessType':kind, 'retentionMonth':'2026-09'}}
        retained = app._embedded_rights_retention(dataset, mapping)
        new, _ = app._statistics_records(dataset, mapping=mapping)
        self.assertEqual(len(new), 5)
        self.assertEqual(len(retained['records']), 5)
        self.assertEqual({r['产品名称'] for r in records}, set(analytics.RIGHTS_SHEET_PRODUCTS.values()))
        combined, normalized_mapping = app._combine_business_datasets([{**dataset, 'records':new}], kind, 2026)
        dashboard = app._fixed_dashboard(combined, normalized_mapping)
        self.assertEqual(dashboard['monthly']['count'], 5)
        self.assertTrue(all(r['timestamp']=='2026-08-01 06:10:05' for r in dashboard['rightsSettlementRows']))
        retention = app._build_rights_retention([retained, {**dataset, 'records':new}], dashboard)
        self.assertEqual(retention['quality']['matchedPhoneRows'], 5)
        self.assertTrue(all(r['stages']['T2']['retentionRate']==1 for r in retention['rows']))
        with tempfile.TemporaryDirectory() as tmp, patch.object(storage, 'DB_PATH', Path(tmp)/'test.db'):
            storage.init_storage()
            settlement.init_settlement()
            storage.save_dataset('book','9月权益.xlsx',records,dataset['schema'])
            actual = app._latest_dashboard('rights_product',2026)
            self.assertEqual(actual['monthly']['count'],5)
            self.assertEqual(actual['retention']['quality']['matchedPhoneRows'],5)
        storage._get_dataset_cached.cache_clear()

    def test_ambiguous_retention_month_is_not_guessed(self):
        rows=[{'手机号':'13800000000','办理时间':'','分销商':'其他','产品名称':'产品A','状态':'留存'}]
        mapping=analytics.infer_business_mapping(rows,'rights_product')
        with self.assertRaisesRegex(ValueError,'留存观察月份'):
            app._embedded_rights_retention({'records':rows,'schema':{}},mapping)
        rows[0]['状态']='未知'
        with self.assertRaisesRegex(ValueError,'无法识别'):
            app._statistics_records({'records':rows,'schema':{'businessType':'rights_product'}},mapping=mapping)

    def test_limits_count_actual_data_and_keep_security_cap(self):
        payload=workbook([('Sheet1',[['日期'],['2026-08-01'],['2026-08-02']])])
        with patch.object(analytics,'MAX_ROWS',1):
            with self.assertRaises(ValueError):
                analytics.read_xlsx_bytes(payload)
        with patch.object(analytics,'MAX_XLSX_EXPANDED',100):
            with self.assertRaises(ValueError):
                analytics.read_xlsx_bytes(payload)
        self.assertEqual(analytics.parse_date('2026/8/1 6:10:05').isoformat(),'2026-08-01')
        self.assertEqual(str(settlement.pricing_timestamp('2026/8/1 6:10:05')[0]),'2026-08-01 06:10:05')

    def test_real_upload_handler_keeps_original_and_separates_retention(self):
        payload=workbook([('山西龙腾', [['手机号','办理时间','分销商','状态'],
            ['13800000000','2026/8/1 6:10:05','其他','新增'],
            ['13800000000','2026/9/1 6:10:05','其他','留存']])],33*1024*1024)
        with tempfile.TemporaryDirectory() as tmp, patch.object(storage,'DB_PATH',Path(tmp)/'test.db'):
            storage.init_storage()
            handler=app.DashboardHandler.__new__(app.DashboardHandler)
            handler.server=SimpleNamespace(server_port=8878,server_address=('127.0.0.1',8878))
            handler.path='/api/upload'
            handler.headers={'Host':'127.0.0.1:8878','X-Dashboard-Request':'1',
                'X-Filename':quote('权益新增及留存.xlsx'),'X-Retention-Month':'2026-09','Content-Length':str(len(payload))}
            handler.rfile=io.BytesIO(payload)
            handler._json=Mock();handler._error=Mock()
            with authenticated():
                handler.do_POST()
            handler._error.assert_not_called()
            self.assertEqual(handler._json.call_args.args[0],200)
            self.assertEqual(handler._json.call_args.args[1]['businessType'],'rights_product')
            saved=storage.list_datasets(limit=None)
            self.assertEqual(len(saved),1)
            original=storage.get_dataset(saved[0]['datasetId'])
            self.assertEqual(len(original['records']),2)
            board=app._latest_dashboard('rights_product',2026)
            self.assertEqual(board['monthly']['count'],1)
            self.assertEqual(board['retention']['quality']['matchedPhoneRows'],1)
        storage._get_dataset_cached.cache_clear()

    def test_september_retention_matches_prior_new_orders_not_same_month(self):
        payload=workbook([('山西龙腾', [['手机号','办理时间','分销商','状态'],
            ['13800000000','2026/8/1 6:10:05','其他','新增'],
            ['13800000000','2026/9/1 6:10:05','其他','留存'],
            ['13800000001','2026/9/1 6:10:05','其他','新增'],
            ['13800000001','2026/9/1 6:10:05','其他','留存'],
            ['13800000002','2025/8/1 6:10:05','其他','留存']])])
        with tempfile.TemporaryDirectory() as tmp, patch.object(storage,'DB_PATH',Path(tmp)/'test.db'):
            storage.init_storage()
            handler=app.DashboardHandler.__new__(app.DashboardHandler)
            handler.server=SimpleNamespace(server_port=8880,server_address=('127.0.0.1',8880))
            handler.path='/api/upload'
            handler.headers={'Host':'127.0.0.1:8880','X-Dashboard-Request':'1',
                'X-Filename':quote('权益新增留存.xlsx'),'X-Retention-Month':'2026-09','Content-Length':str(len(payload))}
            handler.rfile=io.BytesIO(payload);handler._json=Mock();handler._error=Mock()
            with authenticated():
                handler.do_POST()
            handler._error.assert_not_called()
            response=handler._json.call_args.args[1]
            self.assertEqual(response['retentionImportIssues']['count'],0)
            stored=storage.get_dataset(response['datasetId'])
            self.assertEqual(len(stored['records']),5)
            self.assertEqual(stored['schema']['retentionMonth'],'2026-09')
            board=app._latest_dashboard('rights_product',2026)
            self.assertEqual(sum(r['count'] for r in board['monthlyRows']),2)
            quality=board['retention']['quality']
            self.assertEqual(quality['matchedPhoneRows'],1)
            self.assertEqual(quality['monthConflictRows'],0)
            self.assertEqual(quality['unmatchedPhoneRows'],2)
            self.assertEqual(quality['invalidRows'],2)
            august=next(r for r in board['retention']['rows'] if r['cohortMonth']=='2026-08')
            self.assertEqual(august['stages']['T2']['retentionRate'],1)
            september=next(r for r in board['retention']['rows'] if r['cohortMonth']=='2026-09')
            self.assertEqual(list(september['stages'].keys()),['T1'])
        storage._get_dataset_cached.cache_clear()

    def test_retention_only_named_month_keeps_original_booking_timestamp(self):
        product = '上海移动-航旅卡锦江荟组合包'
        booking = {'手机号':'13800000000','办理时间':'2026-08-10','分销商':'其他','产品名称':product,'状态':'新增'}
        retained = {**booking, '状态':'留存'}
        dataset = {'id':'sh','fileName':'上海9月留存.xlsx','records':[retained], 'schema':{'businessType':'rights_product'}}
        mapping = analytics.infer_business_mapping([retained], 'rights_product')
        observed = app._embedded_rights_retention(dataset, mapping)
        self.assertEqual(observed['records'][0]['办理月份'], '2026-08')
        self.assertEqual(observed['records'][0]['留存月份'], '2026-09')
        board = {'displayYear':'2026','entityMonthlyRows':[{'period':'2026-08','entity':product,'primary':1}]}
        result = app._build_rights_retention([observed, {**dataset,'id':'new','records':[booking]}], board)
        self.assertEqual(result['rows'][0]['stages']['T2']['retainedCount'], 1)
        self.assertEqual(result['quality']['invalidRows'], 0)
        self.assertEqual(retained['办理时间'], '2026-08-10')

    def test_named_retention_month_does_not_override_explicit_observation(self):
        row={'手机号':'13800000000','办理时间':'2026-08-10','观察月份':'2026-10','分销商':'其他','产品名称':'产品A','状态':'留存'}
        mapping=analytics.infer_business_mapping([row],'rights_product')
        observed=app._embedded_rights_retention({'fileName':'上海9月留存.xlsx','records':[row],'schema':{}},mapping)
        self.assertEqual(observed['records'][0]['留存月份'],'2026-10')

    def test_named_retention_only_file_resolves_cross_year(self):
        row={'手机号':'13800000000','办理时间':'2026-12-10','分销商':'其他','产品名称':'产品A','状态':'留存'}
        mapping=analytics.infer_business_mapping([row],'rights_product')
        for filename in ('上海1月留存.xlsx','上海2027年1月留存.xlsx'):
            observed=app._embedded_rights_retention({'fileName':filename,'records':[row],'schema':{}},mapping)
            self.assertEqual(observed['records'][0]['办理月份'],'2026-12')
            self.assertEqual(observed['records'][0]['留存月份'],'2027-01')

    def test_phone_only_october_retention_matches_august_bookings(self):
        product='河北移动-高铁随心行'
        bookings=[{'手机号':'13800000000','办理时间':'2026-08-10','分销商':'渠道甲','产品名称':product,'状态':'新增'}]
        retained={'id':'oct','fileName':'河北10月留存.xlsx','schema':{'businessType':'rights_retention'},
                  'records':[{'充值账号':'13800000000','产品名称':product}, {'充值账号':'13900000000','产品名称':product}]}
        board={'displayYear':'2026','entityMonthlyRows':[{'period':'2026-08','entity':product,'primary':1}]}
        result=app._build_rights_retention([retained,{'id':'new','fileName':'8月新增.xlsx','records':bookings,'schema':{'businessType':'rights_product'}}],board)
        self.assertEqual(result['rows'][0]['stages']['T3']['retentionMonth'],'2026-10')
        self.assertEqual(result['rows'][0]['stages']['T3']['retainedCount'],1)
        self.assertEqual(result['quality']['unmatchedPhoneRows'],1)
        self.assertEqual(result['rows'][0]['baseCount'],1)

    def test_observation_date_wins_over_filewide_default_and_never_becomes_cohort(self):
        rows=[{'手机号':'13800000000','办理时间':'2026/8/1 6:10:05','分销商':'其他','产品名称':'产品A','状态':'新增'},
              {'手机号':'13800000000','办理时间':'2026/9/1 6:10:05','分销商':'其他','产品名称':'产品A','状态':'上月留存'}]
        mapping=analytics.infer_business_mapping(rows,'rights_product')
        result=app._embedded_rights_retention({'records':rows,'schema':{'retentionMonth':'2026-10'}},mapping)
        self.assertEqual(result['records'][0]['留存月份'],'2026-09')
        self.assertIsNone(result['records'][0]['办理月份'])

    def test_retention_searches_older_months_and_stays_within_product(self):
        rows=[{'手机号':'13800000000','办理时间':date,'分销商':'成都匠心慧巨','产品名称':p,'状态':status}
              for date,p,status in [('2026-06-01','产品A','新增'),('2026-08-01','产品B','新增'),
                                     ('2026-09-01','产品A','留存')]]
        mapping=analytics.infer_business_mapping(rows,'rights_product')
        dataset={'records':rows,'fileName':'权益.xlsx','schema':{'businessType':'rights_product'}}
        observed=app._embedded_rights_retention(dataset,mapping)
        new,_=app._statistics_records(dataset,mapping=mapping)
        dashboard={'displayYear':'2026','entityMonthlyRows':[{'period':'2026-06','entity':'产品A','primary':1},
                                                             {'period':'2026-08','entity':'产品B','primary':1}]}
        result=app._build_rights_retention([observed,{**dataset,'records':new}],dashboard)
        a=next(r for r in result['rows'] if r['product']=='产品A')
        self.assertEqual(a['stages']['T4']['retainedCount'],1)
        self.assertEqual(result['quality']['unmatchedPhoneRows'],0)

    def test_upstream_billing_uses_actual_retention_separately_from_new_orders(self):
        from rights_retention import rights_billing_counts
        cohorts=[{'product':'河北移动','cohortMonth':'2026-08','baseCount':100,
                  'stages':{'T1':{'retentionMonth':'2026-09','retainedCount':80},'T2':{'retentionMonth':'2026-10','retainedCount':70}}},
                 {'product':'河北移动','cohortMonth':'2026-09','baseCount':30,
                  'stages':{'T1':{'retentionMonth':'2026-10','retainedCount':20}}}]
        september=rights_billing_counts(cohorts,'2026-09')['河北移动']
        self.assertEqual((september['newCount'],september['retainedCount'],september['billableCount']),(30,80,110))
        october=rights_billing_counts(cohorts,'2026-10')['河北移动']
        self.assertEqual((october['newCount'],october['retainedCount'],october['billableCount']),(0,90,90))
        self.assertIsNone(rights_billing_counts(cohorts,'2026-11')['河北移动']['billableCount'])
        sh=[{'product':'上海移动','cohortMonth':'2026-08','baseCount':100,
             'stages':{'T6':{'retentionMonth':'2027-02','retainedCount':50}}}]
        self.assertEqual(rights_billing_counts(sh,'2027-02')['上海移动']['billableCount'],0)
