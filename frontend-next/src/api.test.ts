import {describe,it,expect,vi,afterEach} from 'vitest'
import {distributorComparisons,parseDashboards,directedPct,compare,num,niceMax,request,getDashboard} from './api'
const summary={latestPeriod:'2026-10',amount:100,count:2,amountPeriodRate:.25,amountYoyRate:null,countPeriodRate:-.1}
const data={businessType:'qinghai_topup',daily:summary,monthly:summary,yearly:summary,distributorMonthlyFaces:[]}
afterEach(()=>vi.unstubAllGlobals())
describe('Existing API contract',()=>{
 it('preserves actual values and missing comparisons',()=>{const parsed=parseDashboards({dashboards:{qinghai_topup:data}});expect(parsed.qinghai_topup?.monthly.amount).toBe(100);expect(compare(summary,'qinghai_topup',true)).toBeNull();expect(compare(summary,'rights_product')).toBe(-.1);expect(num(undefined)).toBe('—');expect(num(0)).toBe('0');expect(directedPct(-.25)).toBe('↓ 25%')})
 it('accepts a genuine empty business set without generating sample data',()=>{expect(parseDashboards({dashboards:{}})).toEqual({})})
 it('rejects malformed summaries instead of presenting misleading zeros',()=>{expect(()=>parseDashboards({dashboards:{qinghai_topup:{...data,monthly:{...summary,amount:'wrong'}}}})).toThrow()})
 it('keeps chart bounds above peaks and handles empty series',()=>{expect(niceMax([2385])).toBeGreaterThan(2385);expect(niceMax([])).toBe(1);expect(niceMax([0])).toBe(1)})
 it('propagates server failures and fetch cancellation signals',async()=>{const controller=new AbortController();const fetch=vi.fn().mockResolvedValue({ok:false,status:400,json:async()=>({error:'字段缺失'})});vi.stubGlobal('fetch',fetch);await expect(request('/api/test',controller.signal)).rejects.toThrow('字段缺失');expect(fetch.mock.calls[0][1].signal).toBe(controller.signal)})
 it('only requests Qinghai statistics and preserves the year',async()=>{const fetch=vi.fn().mockResolvedValue({ok:true,json:async()=>({dashboards:{qinghai_topup:data}})});vi.stubGlobal('fetch',fetch);await getDashboard('qinghai_topup','2026');expect(fetch.mock.calls[0][0]).toBe('/api/fixed-dashboards?businessType=qinghai_topup&year=2026')})
})

describe('Migrated top-up businesses',()=>{
 it('requests each business with its selected year and preserves profit',async()=>{const {getDashboard}=await import('./api');for(const businessType of ['micro_topup','manager_topup'] as const){const fetch=vi.fn().mockResolvedValue({ok:true,json:async()=>({dashboards:{[businessType]:{...data,businessType,monthly:{...summary,profit:37.52}}}})});vi.stubGlobal('fetch',fetch);const result=await getDashboard(businessType,'2025');expect(fetch.mock.calls[0][0]).toBe('/api/fixed-dashboards?businessType='+businessType+'&year=2025');expect(result?.monthly.profit).toBe(37.52)}})
 it('reports export errors without downloading a misleading file',async()=>{const {exportSummary}=await import('./api');vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:false,json:async()=>({error:'尚未导入数据'})}));await expect(exportSummary('micro_topup','2026')).rejects.toThrow('尚未导入数据')})
})

it('links the selected month to the dashboard and export request',async()=>{
 const {getDashboard,exportSummary}=await import('./api');
 const fetch=vi.fn().mockResolvedValue({ok:true,json:async()=>({dashboards:{qinghai_topup:data}})});vi.stubGlobal('fetch',fetch);
 await getDashboard('qinghai_topup','2026',undefined,'2026-08');
 expect(fetch.mock.calls[0][0]).toBe('/api/fixed-dashboards?businessType=qinghai_topup&year=2026&month=2026-08');
 fetch.mockResolvedValue({ok:false,json:async()=>({error:'test'})});await expect(exportSummary('micro_topup','2026','2026-08')).rejects.toThrow('test');
 expect(fetch.mock.calls[1][0]).toBe('/api/export-summary?businessType=micro_topup&year=2026&month=2026-08');
})


it('requests each overview card independently while keeping the full-summary API compatible',async()=>{
 const {getOverview}=await import('./api');
 const fetch=vi.fn().mockResolvedValue({ok:true,json:async()=>({dashboards:{qinghai_topup:data}})});vi.stubGlobal('fetch',fetch);
 const controller=new AbortController();
 await getOverview(controller.signal,'qinghai_topup');
 expect(fetch.mock.calls[0][0]).toBe('/api/business-analysis?businessType=qinghai_topup');
 expect(fetch.mock.calls[0][1].signal).toBe(controller.signal);
 await getOverview();expect(fetch.mock.calls[1][0]).toBe('/api/business-analysis');
})

describe('Distributor face summary comparisons',()=>{
 it.each(['qinghai_topup','micro_topup'] as const)('reads %s distributor rates for the selected month',type=>{
  const d=parseDashboards({dashboards:{[type]:{...data,businessType:type,distributorMonthlyRows:[{distributor:'代理甲',period:'2026-09',amount:80,count:1,amountPeriodRate:-.2},{distributor:'代理甲',period:'2026-10',amount:100,count:2,previousAmount:80,yoyAmount:50,amountPeriodRate:.25,amountYoyRate:1},{distributor:'新代理',period:'2026-10',amount:20,count:1,previousAmount:null,amountPeriodRate:null}]}}})[type]
  const rows=distributorComparisons(d)
  expect(rows.get('代理甲')?.amountPeriodRate).toBe(.25)
  expect(rows.get('代理甲')?.amountYoyRate).toBe(1)
  expect(rows.get('代理甲')?.previousAmount).toBe(80)
  expect(rows.get('新代理')?.amountPeriodRate).toBeNull()
  expect(rows.size).toBe(2)
 })
})

describe('Home daily trend fallback',()=>{
 it.each(['rights_product','qinghai_topup','micro_topup','manager_topup'] as const)('reads %s actual daily totals from the dashboard endpoint',async businessType=>{
  const {getDailyTrend}=await import('./api'),rows=[{period:'2026-08-01',count:123,amount:456.78,profit:12.34}],controller=new AbortController();
  const fetch=vi.fn().mockResolvedValue({ok:true,json:async()=>({dashboards:{[businessType]:{...data,businessType,currentMonthDailyRows:rows}}})});vi.stubGlobal('fetch',fetch);
  expect((await getDailyTrend(businessType,'2026-08',controller.signal)).currentMonthDailyRows).toEqual(rows);
  expect(fetch.mock.calls[0][0]).toBe(`/api/fixed-dashboards?businessType=${businessType}&year=2026&month=2026-08`);expect(fetch.mock.calls[0][1].signal).toBe(controller.signal);
 })
 it('does not turn a missing daily field into a false empty result',async()=>{
  const {getDailyTrend}=await import('./api');vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:true,json:async()=>({dashboards:{qinghai_topup:data}})}));
  await expect(getDailyTrend('qinghai_topup','2026-08')).rejects.toThrow('服务未返回每日趋势');
 })
})

it('treats an empty owner selection as valid query data',async()=>{
 const {QueryClient}=await import('@tanstack/react-query')
 vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:true,json:async()=>({dashboards:{}})}))
 const client=new QueryClient({defaultOptions:{queries:{retry:false}}})
 const result=await client.fetchQuery({
  queryKey:['micro_topup','','','邱桂'],
  queryFn:()=>getDashboard('micro_topup','',undefined,'','邱桂'),
 })
 expect(result).toBeNull()
 expect(client.getQueryState(['micro_topup','','','邱桂'])?.status).toBe('success')
 client.clear()
})
