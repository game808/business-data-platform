import unittest
from app import _fixed_dashboard, _monthly_distributor_faces
from analytics import infer_business_mapping


class DistributorFaceTests(unittest.TestCase):
    def test_micro_face_groups_use_sales_price_and_match_monthly_amount(self):
        rows=[{'日期':'2026-10-01','分销商':'甲','面值':face,'销售价':sale,
               '充值金额':face,'进货渠道':'全国移动小额'} for face,sale in [(10,9),(10,8),(50,45)]]
        mapping=infer_business_mapping(rows,'micro_topup')
        board=_fixed_dashboard({'id':'micro','fileName':'test.csv','rowCount':3,'records':rows},mapping)
        group=board['distributorMonthlyFaces'][0]
        self.assertEqual(group['amount'],62)
        self.assertEqual(group['amount'],board['monthly']['amount'])
        self.assertEqual(group['faces'][0]['faceValue'],10)
        self.assertEqual(group['faces'][0]['count'],2)
        self.assertEqual(group['faces'][0]['amount'],17)
        self.assertAlmostEqual(group['faces'][0]['amountShare'],17/62)

    def test_amount_share_uses_each_distributor_month_total_not_order_count(self):
        rows = [
            {'日期':'2026-10-01','分销商':'甲','面值':10,'充值金额':1,'进货渠道':'青海文航'},
            {'日期':'2026-10-02','分销商':'甲','面值':'10.0','充值金额':1,'进货渠道':'青海文航'},
            {'日期':'2026-10-03','分销商':'甲','面值':50,'充值金额':1,'进货渠道':'青海文航'},
            {'日期':'2026-10-03','分销商':'乙','面值':100,'充值金额':1,'进货渠道':'青海文航'},
            {'日期':'2026-09-01','分销商':'甲','面值':1000,'充值金额':1,'进货渠道':'青海文航'},
        ]
        mapping = infer_business_mapping(rows,'qinghai_topup')
        board = _fixed_dashboard({'id':'test','fileName':'test.csv','rowCount':len(rows),'records':rows},mapping)
        groups = board['distributorMonthlyFaces']
        self.assertEqual([g['distributor'] for g in groups],['乙','甲'])
        a = groups[1]
        self.assertEqual(a['amount'],70)
        self.assertEqual(a['count'],3)
        self.assertEqual(a['period'],'2026-10')
        self.assertEqual([f['faceValue'] for f in a['faces']],[10,50])
        self.assertEqual(a['faces'][0]['count'],2)
        self.assertAlmostEqual(a['faces'][0]['amountShare'],20/70)
        self.assertAlmostEqual(sum(f['amountShare'] for f in a['faces']),1)
        self.assertEqual(sum(g['amount'] for g in groups),board['monthly']['amount'])
        self.assertEqual(groups[0]['faces'][0]['amountShare'],1)

    def test_complete_section_and_zero_amount_are_safe(self):
        rows=[{'period':'2026-10','distributor':'甲','face_value':str(i),'amount':i,'count':1} for i in range(1,10002)]
        rows.append({'period':'2026-10','distributor':'零值','face_value':'0','amount':0,'count':1})
        result=_monthly_distributor_faces({'summary':{'latestPeriod':'2026-10'},'detail':rows[:10],
                                            'sections':{'distributorFaces':rows}})
        self.assertEqual(len(result[0]['faces']),10001)
        ranked=_monthly_distributor_faces({'summary':{'latestPeriod':'2026-10'},'sections':{'distributorFaces':[
            {'period':'2026-10','distributor':'甲','face_value':'10','amount':10,'count':1},
            {'period':'2026-10','distributor':'甲','face_value':'50','amount':150,'count':3}]}})
        self.assertEqual([f['count'] for f in ranked[0]['faces']],[3,1])
        self.assertEqual(result[-1]['faces'][0]['amountShare'],None)
