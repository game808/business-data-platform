import unittest
from datetime import datetime
from decimal import Decimal
from business_insights import channel_movements

class MovementTests(unittest.TestCase):
 def point(self,day,name,value=0,count=1,product='产品甲'):
  return {'date':datetime.fromisoformat(day),'distributor':name,'dimensions':(product,name), 'count':count,'amount':Decimal(str(value))}
 def test_material_count_changes_small_base_and_limit(self):
  points=[]
  for i in range(5):
   points += [self.point('2026-11-01',str(i),count=100),self.point('2026-11-02',str(i),count=200+i*50)]
  points += [self.point('2026-11-01','小基数',count=1),self.point('2026-11-02','小基数',count=3)]
  result=channel_movements(points,'rights_product','2026-11-02')
  self.assertEqual(len(result['rows']),3)
  self.assertEqual(result['rows'][0]['delta'],300)
  self.assertEqual(result['previousDate'],'2026-11-01')
 def test_missing_day_not_drop_and_cross_month(self):
  result=channel_movements([self.point('2026-11-01','甲',2000)],'qinghai_topup','2026-11-01')
  self.assertEqual(result['status'],'insufficient')
  points=[self.point('2026-10-31','甲',2000),self.point('2026-11-01','乙',3000)]
  result=channel_movements(points,'qinghai_topup','2026-11-01')
  self.assertEqual(result['previousDate'],'2026-10-31')
  self.assertIsNone(result['rows'][0]['rate'])
  self.assertEqual(result['rows'][1]['rate'],-1)
 def test_amount_uses_prepared_rule_result_and_invalid_is_not_zero(self):
  a=self.point('2026-11-01','甲',2000);b=self.point('2026-11-02','甲',500)
  result=channel_movements([a,b],'micro_topup','2026-11-02')
  self.assertEqual(result['rows'][0]['delta'],-1500)
  b['invalidAmountRows']=1
  self.assertEqual(channel_movements([a,b],'micro_topup','2026-11-02')['rows'],[])
 def test_manager_city_and_product_channel_stay_separate(self):
  rows=[self.point('2026-11-01','经理甲',1000,product='海东'),self.point('2026-11-02','经理甲',3000,product='海东')]
  r=channel_movements(rows,'manager_topup','2026-11-02')['rows'][0]
  self.assertEqual((r['entity'],r['context']),('经理甲','海东'))
 def test_dashboard_exposes_insights_without_changing_summary(self):
  from dashboards import _fixed_dashboard
  from analytics import infer_business_mapping
  rows=[{'日期':day,'分销商':'测试渠道','充值金额':amount,'面值':amount,'进货渠道':'青海文航'} for day,amount in [('2026-11-01',2000),('2026-11-02',4000)]]
  d=_fixed_dashboard({'id':'insight-test','fileName':'示例.xlsx','rowCount':len(rows),'records':rows},infer_business_mapping(rows,'qinghai_topup'))
  self.assertEqual(d['monthly']['amount'],6000)
  self.assertEqual(d['monthly']['count'],2)
  self.assertEqual(d['channelMovements']['rows'][0]['delta'],2000)

 def test_rights_counts_do_not_require_amount_column(self):
  points=[self.point('2026-11-01','甲',count=100),self.point('2026-11-02','甲',count=320)]
  for p in points:p.update(amount=None,invalidAmountRows=p['count'])
  self.assertEqual(channel_movements(points,'rights_product','2026-11-02')['rows'][0]['delta'],220)

 def test_home_summary_keeps_movement_payload(self):
  from unittest.mock import patch
  from dashboards import _cached_business_analysis
  d={'businessType':'micro_topup','daily':{'latestPeriod':'2026-11-04'},'monthly':{},'yearly':{},'currentMonthDailyRows':[{'period':'2026-11-03'},{'period':'2026-11-04'}],'channelMovements':{'date':'2026-11-04','previousDate':'2026-11-03','status':'ready','rows':[]}}
  with patch('dashboards._cached_latest_dashboard',return_value=d):
   self.assertEqual(_cached_business_analysis('micro_topup')['channelMovements']['status'],'ready')

 def test_largest_changes_include_below_fifty_percent_with_separate_alert(self):
  points=[]
  for name,before,current in [('甲','35166','28579.75'),('乙','13790.5','15898.4'),('丙','2439.45','1235.4'),('丁','1000','3000'),('小基数','10','100')]:
   points += [self.point('2026-11-03',name,before),self.point('2026-11-04',name,current)]
  result=channel_movements(points,'micro_topup','2026-11-04')
  self.assertEqual([r['entity'] for r in result['rows']],['甲','乙','丁'])
  self.assertEqual(result['rows'][0]['delta'],-6586.25)
  self.assertFalse(result['rows'][0]['significant'])
  self.assertTrue(result['rows'][2]['significant'])
  self.assertEqual(result['selectionMode'],'largest_changes')

class HomeMonthlyTrendContractTests(unittest.TestCase):
 def test_overview_exposes_existing_monthly_totals_without_recalculating(self):
  from unittest.mock import patch
  from dashboards import _cached_business_analysis
  rows=[{'period':'2026-08','amount':500,'count':10,'profit':20}]
  dashboard={'businessType':'micro_topup','displayYear':'2026','daily':{'latestPeriod':'2026-08-01'},'monthly':{'latestPeriod':'2026-08'},'yearly':{},'monthlyRows':rows,'currentMonthDailyRows':[{'period':'2026-08-01'}]}
  with patch('dashboards._cached_latest_dashboard',return_value=dashboard):
   result=_cached_business_analysis('micro_topup')
  self.assertIs(result['monthlyRows'],rows)
