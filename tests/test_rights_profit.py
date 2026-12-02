import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import rights_profit
import storage


class RightsProfitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patcher = patch.object(storage, 'DB_PATH', Path(self.temp.name) / 'test.db')
        self.patcher.start()
        storage.init_storage()

    def tearDown(self):
        self.patcher.stop()
        self.temp.cleanup()

    def test_save_reload_and_concurrent_edit(self):
        body = {'year': '2026', 'version': 0, 'products': {'A': {'2026-08': {'price': 20.25, 'refundCost': 0}}}}
        saved = rights_profit.save(body)
        self.assertEqual(saved, rights_profit.assumptions('2026'))
        self.assertEqual(saved['version'], 1)
        with self.assertRaises(ValueError):
            rights_profit.save(body)
        self.assertEqual(rights_profit.assumptions('2027')['products'], {})

    def test_reject_invalid_values_without_saving(self):
        for field, value in [('price', -1), ('price', float('inf')), ('newUsers', 1.2), ('retentionRate', 101), ('unknown', 1)]:
            with self.assertRaises(ValueError):
                rights_profit.save({'year': '2026', 'version': 0, 'products': {'A': {'2026-08': {field: value}}}})
        self.assertEqual(rights_profit.assumptions('2026')['version'], 0)

    def test_prices_follow_saved_settlement_then_month_defaults(self):
        import json
        import settlement
        settlement.init_settlement()
        with storage._connection() as db:
            db.execute('INSERT INTO rights_ledgers VALUES(?,?,?,?)', ('2026-08',1,json.dumps({'products':[{'product':'上海移动产品','unitPrice':'21.50'}]}),'now'))
        cohorts=[{'product':'上海移动产品','cohortMonth':'2026-08'}, {'product':'未知产品','cohortMonth':'2026-08'}]
        def rules(day):
            return {'upstreamPrices':{'上海':'20.25' if day<'2026-09-01' else '22.00','上海移动':'20.50'}}
        with patch('business_rules.load_rules', side_effect=rules):
            prices=rights_profit.settlement_prices(cohorts)
        self.assertEqual(prices['上海移动产品']['2026-08']['price'],21.5)
        self.assertEqual(prices['上海移动产品']['2026-09']['price'],20.5)
        self.assertIsNone(prices['未知产品']['2026-08']['price'])
        with patch('business_rules.load_rules', side_effect=lambda day:{'upstreamPrices':{'上海':'20.25' if day<'2026-09-01' else '22.00'}}):
            self.assertEqual(rights_profit.settlement_prices(cohorts)['上海移动产品']['2026-09']['price'],22)

    def test_downstream_totals_use_saved_expenses_not_payment_events(self):
        import json
        import settlement
        settlement.init_settlement()
        product='上海移动产品'
        payload={'products':[{'product':product}], 'costs':[
            {'product':product,'channel':'渠道甲','mode':'unit','amount':'2.50','quantity':10,'penaltyDeduction':'1.00'},
            {'product':product,'channel':'渠道乙','mode':'fixed','amount':'5.00'},
            {'product':product,'channel':'其他','mode':'unit','amount':'99','quantity':100}],
            'events':[{'product':product,'kind':'payment','amount':'100000','confirmed':True}]}
        with storage._connection() as db:
            db.execute('INSERT INTO rights_ledgers VALUES(?,?,?,?)',('2026-08',1,json.dumps(payload),'now'))
        result=rights_profit.downstream_costs([{'product':product,'cohortMonth':'2026-08'}],[])
        self.assertEqual(result[product]['2026-08']['amount'],29)
        self.assertEqual(result[product]['2026-09']['amount'],0)
        with storage._connection() as db:
            self.assertEqual(json.loads(db.execute('SELECT payload FROM rights_ledgers').fetchone()[0]),payload)

    def test_downstream_draft_uses_channel_prices_and_preserves_missing_price(self):
        import settlement
        settlement.init_settlement()
        product='上海移动产品'
        settlement.save_price({'channel':'渠道甲','product':product,'effective':'2026-08-01','amount':'2.50'})
        cohorts=[{'product':product,'cohortMonth':'2026-08'}]
        base=[{'product':product,'distributor':'渠道甲','period':'2026-08-10','count':10}]
        self.assertEqual(rights_profit.downstream_costs(cohorts,base)[product]['2026-08']['amount'],25)
        base.append({'product':product,'distributor':'未定价渠道','period':'2026-08-10','count':1})
        result=rights_profit.downstream_costs(cohorts,base)[product]['2026-08']
        self.assertIsNone(result['amount'])
        self.assertEqual(result['knownAmount'],25)
        self.assertEqual(len(result['pendingItems']),1)
        self.assertEqual(result['pendingItems'][0]['channel'],'未定价渠道')
        self.assertEqual(result['pendingItems'][0]['quantity'],1)
        self.assertTrue(result['pendingItems'][0]['missingPrice'])

    def test_shanxi_new_order_costs_exclude_only_two_distributors(self):
        cohorts=[{'product':'山西移动产品','cohortMonth':'2026-08','baseCount':15},
                 {'product':'山西移动产品','cohortMonth':'2026-09','baseCount':2},
                 {'product':'上海移动产品','cohortMonth':'2026-08','baseCount':100}]
        base=[{'product':'山西移动产品','period':'2026-08-01','distributor':channel,'count':n}
              for channel,n in [('杭州翔宇',3),(' 北京九星时代 ',2),('渠道甲',10)]]
        base.append({'product':'山西移动产品','period':'2026-09-01','distributor':'渠道甲','count':2})
        result=rights_profit.shanxi_development_costs(cohorts,base)
        self.assertEqual(result['山西移动产品']['2026-08'],{'accountCost':10,'unlockCost':5,'eligibleCount':10,'excludedCount':5})
        self.assertEqual(result['山西移动产品']['2026-09']['accountCost'],2)
        self.assertEqual(result['山西移动产品']['2026-09']['unlockCost'],1)
        self.assertEqual(result['山西移动产品']['2026-10']['accountCost'],0)
        self.assertNotIn('上海移动产品',result)

    def test_missing_shanxi_channel_details_are_not_treated_as_free(self):
        result=rights_profit.shanxi_development_costs([{'product':'山西产品','cohortMonth':'2026-08','baseCount':10}],[])
        self.assertIsNone(result['山西产品']['2026-08']['accountCost'])
        self.assertIsNone(result['山西产品']['2026-08']['unlockCost'])

    def test_manual_overrides_round_trip_and_validate_counts(self):
        body={'year':'2026','version':0,'products':{'山西产品':{'2026-08':{'manual_price':20.25,'manual_accountCost':0,'manual_billable':123,'manual_newUsers':100}}}}
        saved=rights_profit.save(body)
        self.assertEqual(saved['products'],body['products'])
        body['version']=saved['version']
        body['products']['山西产品']['2026-08']['manual_billable']=1.5
        with self.assertRaises(ValueError):
            rights_profit.save(body)
        self.assertEqual(rights_profit.assumptions('2026'),saved)

    def test_actual_refund_totals_include_registered_unmatched_amounts_and_flag_invalid_amounts(self):
        board={'displayYear':'2026','availableYears':['2026'],'daily':{'latestPeriod':'2026-09-01'},
               'retention':{'rows':[]},'refunds':{'asOfMonth':'2026-09','rows':[
                   {'product':'山西产品','month':'2026-08','amount':12.0,'invalidAmountCount':0},
                   {'product':'山西产品','month':'2026-08','amount':8.0,'invalidAmountCount':0},
                   {'product':'山西产品','month':'2026-09','amount':3.0,'invalidAmountCount':1}]}}
        with patch('dashboards._cached_latest_dashboard',return_value=board):
            result=rights_profit.view('2026')
        self.assertEqual(result['actualRefunds']['山西产品']['2026-08']['amount'],20)
        self.assertEqual(result['actualRefunds']['山西产品']['2026-09']['amount'],3)
        self.assertEqual(result['actualRefunds']['山西产品']['2026-09']['invalidAmountCount'],1)
