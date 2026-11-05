import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from decimal import Decimal
import storage,configuration,configuration_store,settlement
from analytics import infer_business_mapping,business_report,prepare_business_measures
from calculation_cache import get_or_build
from business_rules import load_rules
from channel_filter import filter_channels

class CalculationOptimizationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=patch.object(storage,'DB_PATH',Path(self.tmp.name)/'test.db');self.db.start()
        storage.init_storage();settlement.init_settlement()
    def tearDown(self):
        storage._get_dataset_cached.cache_clear();self.db.stop();self.tmp.cleanup()
    def rows(self):
        return [{'日期':day,'分销商':'广州白驹','订单号':str(i),'销售价':'0.10','充值金额':'9','进货价':'0.01','面值':'10','进货渠道':'普通渠道'} for i,day in enumerate(['2026-08-01','2026-09-01','2026-09-02'])]
    def test_prepared_and_direct_paths_preserve_all_report_fields(self):
        rows=self.rows();mapping=infer_business_mapping(rows,'micro_topup')
        args={'business_type':'micro_topup','date_column':mapping['dateColumn'],'fields':mapping['fields']}
        points=prepare_business_measures(rows,**args)
        for grain in ['day','month','year']:
            self.assertEqual(business_report(rows,grain=grain,**args),business_report(rows,grain=grain,prepared=points,**args))
        self.assertEqual(sum((p['amount'] for p in points),Decimal(0)),Decimal('0.30'))
        self.assertEqual(sum((p['profit'] for p in points),Decimal(0)),Decimal('0.252'))
    def test_scheduled_rules_do_not_reprice_previous_month(self):
        request=configuration.view();settings=request['settings'];settings['rules']['profitRules']['deductionRate']='0.10'
        configuration.save({'version':0,'settings':settings,'note':'9月起调整','effectiveFrom':'2026-09'})
        self.assertEqual(load_rules('2026-08-31')['profitRules']['deductionRate'],'0.06')
        self.assertEqual(load_rules('2026-09-01')['profitRules']['deductionRate'],'0.10')
        rows=self.rows();m=infer_business_mapping(rows,'micro_topup');points=prepare_business_measures(rows,'micro_topup',m['dateColumn'],m['fields'])
        self.assertEqual([p['profit'] for p in points],[Decimal('0.084'),Decimal('0.080'),Decimal('0.080')])
    def test_scheduled_whitelist_uses_business_date_and_keeps_sources(self):
        settings=configuration.view()['settings'];settings['whitelist']['micro_topup'].append('新渠道')
        configuration.save({'version':0,'settings':settings,'note':'9月新增渠道','effectiveFrom':'2026-09'})
        rows=[{'日期':d,'分销商':'新渠道'} for d in ['2026-08-01','2026-09-01']];before=copy.deepcopy(rows)
        kept,_=filter_channels(rows,{'businessType':'micro_topup','dateColumn':'日期','fields':{'distributor':'分销商'}})
        self.assertEqual(kept,[rows[1]]);self.assertEqual(rows,before)
    def test_month_artifacts_reuse_unchanged_month_and_rebuild_corruption(self):
        calls=[]
        def build(): calls.append(1);return {'amount':'0.30'}
        self.assertEqual(get_or_build('month:2026-08',['source-a'],build),{'amount':'0.30'})
        get_or_build('month:2026-08',['source-a'],build)
        get_or_build('month:2026-09',['source-b'],build)
        self.assertEqual(len(calls),2)
        with storage._connection() as db:db.execute("UPDATE calculation_artifacts SET payload=? WHERE namespace=?",(b'broken','month:2026-08'))
        get_or_build('month:2026-08',['source-a'],build);self.assertEqual(len(calls),3)
    def test_persistent_points_keep_decimal_and_dates_across_restart(self):
        rows=self.rows();m=infer_business_mapping(rows,'micro_topup')
        actual=prepare_business_measures(rows,'micro_topup',m['dateColumn'],m['fields'],persistent=True)
        with patch('analytics._prepare_business_measures',side_effect=AssertionError('must reuse monthly facts')):
            self.assertEqual(actual,prepare_business_measures(rows,'micro_topup',m['dateColumn'],m['fields'],persistent=True))
    def test_legacy_configuration_rows_remain_a_baseline_and_ledgers_stay_unchanged(self):
        settings=configuration.view()['settings'];settings['rules']['profitRules']['deductionRate']='0.07'
        configuration.save({'version':0,'settings':settings,'note':'旧版本导入'})
        self.assertEqual(load_rules('2020-01-01')['profitRules']['deductionRate'],'0.07')
        self.assertEqual(configuration_store.history()[0]['effective_from'],'')

    def test_business_revisions_invalidate_only_dependencies(self):
        before={k:storage.get_business_revision(k) for k in ['rights_product','micro_topup','qinghai_topup','manager_topup']}
        storage.save_dataset('x','manager.csv',[{'地市':'海西','日期':'2026-09-01'}],{'businessType':'manager_topup'})
        self.assertEqual(before['rights_product'],storage.get_business_revision('rights_product'))
        self.assertEqual(before['micro_topup'],storage.get_business_revision('micro_topup'))
        self.assertNotEqual(before['qinghai_topup'],storage.get_business_revision('qinghai_topup'))
        self.assertNotEqual(before['manager_topup'],storage.get_business_revision('manager_topup'))
        version=storage.get_business_revision('manager_topup');storage.delete_dataset('x')
        self.assertNotEqual(version,storage.get_business_revision('manager_topup'))

    def test_distinct_cache_versions_do_not_evict_other_businesses(self):
        from dashboard_cache import DashboardCache
        cache=DashboardCache()
        cache.get('micro',lambda:('micro',1),lambda:10)
        cache.get('rights',lambda:('rights',2),lambda:20)
        self.assertEqual(cache.get('micro',lambda:('micro',1),lambda:99),10)

    def test_trace_totals_match_month_report_and_source_positions(self):
        import dashboards,calculation_trace
        rows=self.rows();schema={'businessType':'micro_topup'}
        storage.save_dataset('source-file','真实来源.csv',rows,schema)
        result=calculation_trace.details('micro_topup',2026,'2026-09')
        self.assertEqual(result['total'],2)
        self.assertEqual(Decimal(result['totals']['amount']),Decimal('0.20'))
        self.assertEqual(Decimal(result['totals']['profit']),Decimal('0.168'))
        self.assertEqual([r['source']['record'] for r in result['rows']],[2,3])
        self.assertTrue(all(r['source']['fileName']=='真实来源.csv' for r in result['rows']))
        with patch.object(dashboards,'_business_sources',side_effect=AssertionError('search must reuse month points')):
            filtered=calculation_trace.details('micro_topup',2026,'2026-09','2026-09-02')
        self.assertEqual(filtered['total'],1)
        self.assertEqual(filtered['rows'][0]['source']['record'],3)
        self.assertEqual(storage.get_dataset('source-file')['records'],rows)

    def test_raw_upload_preparation_never_changes_input_or_original_storage(self):
        from dashboards import preprocess_upload
        rows=self.rows();before=copy.deepcopy(rows)
        storage.save_dataset('uploaded','上传.csv',rows,{'businessType':'micro_topup'})
        result=preprocess_upload(storage.get_dataset('uploaded'))
        self.assertEqual(result['status'],'ready')
        self.assertEqual(storage.get_dataset('uploaded')['records'],before)

    def test_schedule_can_be_future_and_invalid_month_is_rejected(self):
        settings=configuration.view()['settings'];settings['rules']['profitRules']['deductionRate']='0.20'
        configuration.save({'version':0,'settings':settings,'note':'未来生效','effectiveFrom':'2027-01'})
        self.assertEqual(load_rules('2026-12-31')['profitRules']['deductionRate'],'0.06')
        self.assertEqual(load_rules('2027-01-01')['profitRules']['deductionRate'],'0.20')
        with self.assertRaises(ValueError):configuration.save({'version':1,'settings':settings,'note':'无效月份','effectiveFrom':'2026-13'})

    def test_daily_dimension_preaggregation_is_lossless_with_missing_measures(self):
        rows=self.rows()*10
        rows += [dict(rows[-1],销售价='',进货价=''),dict(rows[-1],进货渠道='')]
        m=infer_business_mapping(rows,'micro_topup');args={'business_type':'micro_topup','date_column':m['dateColumn'],'fields':m['fields']}
        raw=prepare_business_measures(rows,**args)
        aggregated=prepare_business_measures(rows,aggregate=True,**args)
        self.assertLess(len(aggregated),len(raw))
        for grain in ['day','month','year']:
            self.assertEqual(business_report(rows,grain=grain,prepared=raw,**args),business_report(rows,grain=grain,prepared=aggregated,**args))

    def test_unrelated_upstream_price_change_reuses_micro_month_measures(self):
        rows=self.rows();m=infer_business_mapping(rows,'micro_topup')
        actual=prepare_business_measures(rows,'micro_topup',m['dateColumn'],m['fields'],persistent=True)
        settings=configuration.view()['settings'];settings['rules']['upstreamPrices']['山西']='21.00'
        configuration.save({'version':0,'settings':settings,'note':'仅调整权益上游价格','effectiveFrom':'2026-08'})
        with patch('analytics._prepare_business_measures',side_effect=AssertionError('unrelated rules must not rebuild micro facts')):
            self.assertEqual(actual,prepare_business_measures(rows,'micro_topup',m['dateColumn'],m['fields'],persistent=True))

    def test_imported_reserved_header_cannot_change_business_dates(self):
        import calculation_trace
        rows=self.rows()
        for row in rows: row['__sourceRecord__']=1
        storage.save_dataset('reserved','保留列.csv',rows,{'businessType':'micro_topup'})
        result=calculation_trace.details('micro_topup',2026,'2026-09')
        self.assertEqual(result['total'],2)
        self.assertEqual([r['source']['record'] for r in result['rows']],[2,3])

    def test_upload_preparation_is_consumed_by_subsequent_normalization(self):
        import dashboards
        rows=self.rows();storage.save_dataset('prepared','预处理.csv',rows,{'businessType':'micro_topup'})
        dataset=storage.get_dataset('prepared');dashboards.preprocess_upload(dataset)
        mapping=infer_business_mapping(rows,'micro_topup')
        with patch.object(settlement,'pricing_timestamp',side_effect=AssertionError('upload dates must be reused')):
            normalized=dashboards._canonical_dataset(dataset,mapping)
        self.assertEqual(len(normalized['years'][2026]),3)

    def test_optional_cache_write_failure_does_not_change_calculation_result(self):
        import sqlite3
        with patch.object(storage,'_connection',side_effect=sqlite3.OperationalError('readonly')):
            with self.assertLogs('calculation_cache',level='WARNING'):
                self.assertEqual(get_or_build('test',['a'],lambda:{'amount':'12.34'}),{'amount':'12.34'})

    def test_source_positions_survive_raw_dataset_cache_eviction(self):
        import dashboards
        rows=self.rows();rows.insert(0,{**rows[0],'日期':'2026-07-01','分销商':'不在名单'})
        storage.save_dataset('evicted','历史文件.csv',rows,{'businessType':'micro_topup'})
        sources,_=dashboards._business_sources('micro_topup')
        storage._get_dataset_cached.cache_clear()
        combined,mapping=dashboards._combine_business_datasets(sources,'micro_topup',2026)
        september=[r for r in combined['records'] if r['__date__'].startswith('2026-09')]
        self.assertEqual(len(september),2)
        self.assertEqual([r['__source__']['record'] for r in september],[3,4])

    def test_orderless_shared_rows_use_source_identity_even_with_business_aliases(self):
        import dashboards
        rows=[{'日期':'2026-09-01','分销商':'广州白驹话费','销售价':'10','充值金额':'10','面值':'10','进货渠道':'青海移动(文航)'}]
        dataset={'records':rows,'fileName':'总表.csv','schema':{'businessType':'topup_total'}}
        result=dashboards._topup_distribution(dataset)
        self.assertEqual(result['sharedRows'],1)
        self.assertEqual(result['includedRows'],1)
