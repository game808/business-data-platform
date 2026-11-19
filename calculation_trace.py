"""Paginated source-backed explanation of included business facts; never changes a source or ledger."""
from decimal import Decimal
from analytics import prepare_business_measures
from business_rules import rule_selector
from dashboard_cache import DashboardCache
from storage import get_business_revision
from business_rules import rules_revision
from channel_filter import whitelist_revision

TRACE_CACHE=DashboardCache(limit=2)
import dashboards
import settlement

BUSINESSES={'rights_product','micro_topup','qinghai_topup','manager_topup'}


def _month_points(business_type, year, month, owner=""):
    def revision():
        return (get_business_revision(business_type),rules_revision(),whitelist_revision(),dashboards._reporting_cutoff_date().isoformat())
    def compute():
        sources,_ = dashboards._business_sources(business_type)
        if owner:
            from owner_assignments import select_datasets
            sources = select_datasets(sources, business_type, owner)
        combined=dashboards._combine_business_datasets(sources,business_type,year)
        if not combined: raise ValueError('所选月份没有可追溯的源数据')
        dataset,mapping=combined
        trace={'records':dataset['records'],'mapping':mapping}
        rows=[r for r in trace['records'] if str(r.get('__date__','')).startswith(month)]
        points=prepare_business_measures(rows,business_type,trace['mapping']['dateColumn'],trace['mapping']['fields'],persistent=True)
        points=[{**p,'timestamp':rows[p['sourceIndex']].get(trace['mapping']['dateColumn'],p['date'].isoformat()),'source':rows[p['sourceIndex']].get('__source__',{})} for p in points]
        return points
    return TRACE_CACHE.get((business_type,year,month,owner),revision,compute)


def details(business_type, year=None, month='', search='', page=1, page_size=20, owner=''):
    if business_type not in BUSINESSES: raise ValueError('未知业务分类')
    if month:
        settlement.valid_month(month)
        if year and str(year) != month[:4]: raise ValueError('月份与年度不一致')
        year=int(month[:4])
    dashboard=(dashboards._cached_latest_dashboard(business_type,year,None,owner) if owner else dashboards._cached_latest_dashboard(business_type,year))
    if not dashboard: return {'rows':[],'total':0,'month':month,'totals':{'count':0,'amount':None,'profit':None}}
    month=month or dashboard['monthly']['latestPeriod']
    if month not in dashboard.get('availableMonths',[]): raise ValueError('所选月份没有已纳入统计的数据')
    points=_month_points(business_type,year,month,owner) if owner else _month_points(business_type,year,month)
    needle=search.strip().casefold()
    if needle:
        points=[p for p in points if needle in ' '.join([str(p.get('timestamp') or p['date'].isoformat()),*p['dimensions'],p['distributor'],p.get('phone',''),p.get('source',{}).get('fileName','')]).casefold()]
    page_size=max(1,min(50,page_size));page=max(1,min(page,max(1,(len(points)+page_size-1)//page_size)))
    amount=[p['amount'] for p in points if p['amount'] is not None]
    profit=[p['profit'] for p in points if p['profit'] is not None]
    select=rule_selector()
    return {'month':month,'rows':[{'date':str(p['timestamp']),'dimensions':p['dimensions'],'channel':p['distributor'] if business_type=='rights_product' else '', 'phone':p.get('phone',''),
        'amount':str(p['amount']) if p['amount'] is not None else None,'profit':str(p['profit']) if p['profit'] is not None else None,
        'configurationVersion':select.version(p['date']),'source':p.get('source',{})}
        for p in points[(page-1)*page_size:page*page_size]],'total':len(points),'page':page,'pageSize':page_size,
        'totals':{'count':len(points),'amount':str(sum(amount,Decimal(0))) if amount else None,'profit':str(sum(profit,Decimal(0))) if profit else None,
                  'missingAmount':len(points)-len(amount),'missingProfit':len(points)-len(profit)},
        'info':dashboard.get('calculationInfo',{}),'scope':dashboard.get('channelScope',{}),
        'definition':'仅展示已纳入本业务的明细；源记录序号是文件解析后的明细序号，不含表头和空行。金额与利润按原公式逐笔计算，缺失值不自动当作零；筛选后的合计不替代全月总计。'}
