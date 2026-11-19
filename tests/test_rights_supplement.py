import unittest
from dashboards import _combine_business_datasets, _statistics_records, validate_rights_supplement
from analytics import infer_business_mapping
from auth_helpers import authenticated

PRODUCT = '山西移动-龙腾出行机场随心行联合会员'
def row(phone, month='08', product=PRODUCT, status='新增'):
    return {'日期':f'2026-{month}-01', '产品名称':product, '手机号':phone, '分销商':'测试渠道', '状态':status}
def dataset(records, supplement=False):
    return {'fileName':'权益.csv', 'schema':{'businessType':'rights_product', **({'rightsImportMode':'supplement_other'} if supplement else {})}, 'records':records}

class RightsSupplementTest(unittest.TestCase):
    def test_existing_channel_wins_and_new_other_counts_once(self):
        normal = dataset([row('13800138000')])
        extra = dataset([row('13800138000'),row('13800138001'),row('13800138001'),row('13800138000','09'),row('13800138000',product='河北移动-高铁随心行')],True)
        combined, mapping = _combine_business_datasets([extra,normal], 'rights_product')
        records = combined['records']
        self.assertEqual(len(records),4)
        attributed=[r for r in records if r['__distributor__']=='测试渠道']
        self.assertEqual(len(attributed),1)
        self.assertEqual(attributed[0]['__phone__'],'13800138000')
        self.assertEqual(sum(r['__distributor__']=='其他' for r in records),3)
        self.assertEqual(extra['records'][0]['分销商'],'测试渠道')
        self.assertEqual(len(_combine_business_datasets([normal,extra],'rights_product')[0]['records']),4)

    def test_scope_keeps_source_positions_and_raw_channels(self):
        extra=dataset([row('13800138000'),row('13800138001')],True)
        mapping=infer_business_mapping(extra['records'],'rights_product')
        validate_rights_supplement(extra['records'],mapping)
        records,_=_statistics_records(extra,mapping=mapping)
        self.assertEqual([r['分销商'] for r in records],['其他','其他'])
        self.assertEqual([r['__sourceRecord__'] for r in records],[1,2])
        self.assertEqual(extra['records'][0]['分销商'],'测试渠道')

    def test_retention_and_unidentifiable_rows_rejected(self):
        for r in [row('13800138000',status='留存'),row(''),row('123')]:
            mapping=infer_business_mapping([row('13800138000')],'rights_product')
            with self.assertRaises(ValueError):validate_rights_supplement([r],mapping)
        with self.assertRaises(ValueError):validate_rights_supplement([],{'businessType':'rights_refund'})

    def test_upload_mode_persists_and_dashboard_deduplicates(self):
        import io, json, tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from urllib.parse import quote
        import app, storage
        with tempfile.TemporaryDirectory() as tmp, patch.object(storage,'DB_PATH',Path(tmp)/'test.db'):
            storage.init_storage()
            storage.save_dataset('primary','已有权益.csv',[row('13800138000')],{'businessType':'rights_product'})
            # Different dates make the payload distinct; within-month identities still match.
            records=[{**row('13800138000'),'日期':'2026-08-02'}, row('13800138001')]
            payload=('日期,产品名称,手机号,分销商,状态\n'+'\n'.join(','.join(str(r[k]) for k in ['日期','产品名称','手机号','分销商','状态']) for r in records)).encode()
            handler=app.DashboardHandler.__new__(app.DashboardHandler)
            handler.server=SimpleNamespace(server_port=8878,server_address=('127.0.0.1',8878))
            handler.path='/api/upload'
            handler.headers={'Host':'127.0.0.1:8878','X-Dashboard-Request':'1','X-Filename':quote('补充权益.csv'),'X-Business-Type':'rights_product','X-Rights-Import-Mode':'supplement_other','Content-Length':str(len(payload))}
            handler.rfile=io.BytesIO(payload);handler._json=Mock();handler._error=Mock()
            with authenticated():
                handler.do_POST()
            handler._error.assert_not_called()
            self.assertEqual(handler._json.call_args.args[0],200)
            saved=storage.get_dataset(handler._json.call_args.args[1]['datasetId'])
            self.assertEqual(saved['schema']['rightsImportMode'],'supplement_other')
            self.assertEqual(saved['records'][0]['分销商'],'测试渠道')
            dashboard=app._latest_dashboard('rights_product',2026)
            self.assertEqual(dashboard['monthly']['count'],2)
            self.assertEqual(dashboard['skippedDuplicateRowCount'],1)
