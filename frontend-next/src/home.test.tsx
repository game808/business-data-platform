import {describe,it,expect} from 'vitest'
import {renderToStaticMarkup} from 'react-dom/server'
import {QueryClient,QueryClientProvider} from '@tanstack/react-query'
import {Home,MajorChange,HomeInsightDetails,detailHref} from './home'
import {topupTabs,topupSection} from './pages'
import {businessTypes,money,num} from './api'
function renderHome(attention:Record<string,number>){const client=new QueryClient({defaultOptions:{queries:{staleTime:Infinity,retry:false}}});client.setQueryData(['finance-overview'],{attention});businessTypes.forEach(type=>{const latest=type==='rights_product'?'2026-09-30':'2026-10-04';const summary={latestPeriod:latest.slice(0,7),count:100,amount:2000,profit:123.4};client.setQueryData(['overview',type],{[type]:{businessType:type,daily:{...summary,latestPeriod:latest},monthly:summary,yearly:summary,channelMovements:{date:latest,previousDate:'2026-10-03',status:'ready',unit:'元',minimumChange:1,minimumRate:.3,rows:Array.from({length:5},(_,i)=>({entity:'渠道'+i,context:'产品',current:3500,previous:9625,delta:-6125,rate:1,count:1,previousCount:1}))}}})});return renderToStaticMarkup(<QueryClientProvider client={client}><Home/></QueryClientProvider>)}
const zero={pendingCosts:0,draftMonths:0,receivableMonths:0,payableMonths:0,unlinkedVouchers:0}
describe('overview presentation',()=>{
 it('formats currency with two decimals while preserving integer counts and missing data',()=>{expect(money(3510275)).toBe('3,510,275.00');expect(money(123.4)).toBe('123.40');expect(money(0)).toBe('0.00');expect(money(null)).toBe('—');expect(num(100,true)).toBe('100')})
 it('omits home financial tasks while retaining cutoffs and profit',()=>{const html=renderHome(zero);expect(html).not.toContain('财务待办');expect(html).not.toContain('本月无需处理的财务事项');expect(html).not.toContain('class="finance-actions"');expect(html).not.toContain('数据截止');expect(html).toContain('更新至 2026-10-04');expect(html).not.toContain('数据滞后');expect(html).toContain('红涨绿跌');expect(html).toContain('当月利润');expect(html).toContain('123.40');expect(html).not.toContain('渠道3');expect(html).toContain('渠道变化：5 条变化')})
 it('does not restore the removed task strip when finance has pending items',()=>{const html=renderHome({...zero,pendingCosts:1});expect(html).not.toContain('class="finance-actions"');expect(html).not.toContain('待完善费用');expect(html).not.toContain('home-workflows')})
})

it('distinguishes large movements without flagging small or missing comparisons',()=>{for(const value of [null,undefined,0,.05,-.299,NaN])expect(renderToStaticMarkup(<MajorChange value={value}/>)).toBe('');expect(renderToStaticMarkup(<MajorChange value={-.7997}/>)).toContain('月环比大幅下降');expect(renderToStaticMarkup(<MajorChange value={.3}/>)).toContain('月环比大幅增长')})
it('provides one accessible dashboard entry per business without nesting independent links',()=>{const html=renderHome(zero);expect(html.match(/card-entry/g)).toHaveLength(4);expect(html).toContain('aria-label="打开权益产品看板"');expect(html).not.toMatch(/<a[^>]*>[^<]*<a/);expect(html).toContain('#/qinghai?tab=month');expect(html).toContain('month=2026-10')})

describe('topup view and home navigation',()=>{
 it('limits all three topup dashboards to month detail and annual trend',()=>{
  expect(topupTabs.map(i=>i.label)).toEqual(['月度明细','年度趋势'])
  expect(topupSection(undefined,false)).toBe('month')
  expect(topupSection('overview',false)).toBe('month')
  expect(topupSection('year',false)).toBe('year')
  expect(topupSection('profit',true)).toBe('year')
  expect(topupSection('profit',false)).toBe('month')
 })
 it('carries the current month into detail links while keeping the rights overview',()=>{
  expect(detailHref('qinghai_topup',undefined,undefined,'2026-10')).toBe('#/qinghai?tab=month&month=2026-10')
  expect(detailHref('micro_topup',undefined,undefined,'2026-10')).toBe('#/micro?tab=month&month=2026-10')
  expect(detailHref('manager_topup','2026','2026-10')).toBe('#/manager?tab=month&month=2026-10&year=2026')
  expect(detailHref('rights_product',undefined,undefined,'2026-09')).toBe('#/rights?month=2026-09')
  expect(detailHref('micro_topup')).toBe('#/micro?tab=month')
 })
})

it('keeps month and channel filters on channel-change links',()=>{
 const data={businessType:'qinghai_topup',channelMovements:{date:'2026-11-05',previousDate:'2026-11-04',status:'ready',unit:'元',minimumChange:1,minimumRate:.3,rows:Array.from({length:5},(_,i)=>({entity:'渠道'+i,context:'',current:3500,previous:9625,delta:-6125,rate:-.6,count:1,previousCount:1}))}} as unknown as import('./api').Dashboard
 const html=renderToStaticMarkup(<HomeInsightDetails type="qinghai_topup" data={data}/>)
 expect(html).toMatch(/tab=month&(?:amp;)?month=2026-11&(?:amp;)?entity=/)
 expect(html).toMatch(/查看全部/)
 expect(html).toMatch(/#\/qinghai\?tab=month&(?:amp;)?month=2026-11">查看全部/)
})

it('shortens channel history values while retaining exact amounts for inspection',()=>{const html=renderToStaticMarkup(<HomeInsightDetails type="qinghai_topup" data={{businessType:'qinghai_topup',channelMovements:{date:'2026-11-05',previousDate:'2026-11-04',status:'ready',unit:'元',minimumChange:1,minimumRate:.3,rows:[{entity:'渠道',context:'',current:3500,previous:9625,delta:-6125,rate:-.6,count:1,previousCount:1}]}} as import('./api').Dashboard}/>);expect(html).toContain('9,625 → 3,500');expect(html).toContain('精确金额：9,625.00 → 3,500.00 元')})

it('renders major changes as compact inline badges with detailed hover text',()=>{
 const html=renderToStaticMarkup(<MajorChange value={.4415}/>);
 expect(html).toMatch(/^<span class="home-major-change"/);expect(html).toContain('title="月环比大幅增长 44.15%，变化幅度 ≥30%"');expect(html).toContain('<span>月环比 <strong');expect(html).not.toContain('<small>');expect(html).toContain('tabindex="0"');
})

it('lists income/cost/profit per product inside the rights card',()=>{const html=renderHome(zero);expect(html).toContain('class="home-overview"');expect(html.match(/home-insights-trigger/g)).toHaveLength(3);expect(html).toContain('rights-product-list');expect(html).toContain('上海');expect(html).toContain('广西');expect(html).toContain('山西锦江');expect(html).toContain('山西龙腾');expect(html).toContain('收入');expect(html).toContain('成本');expect(html).toContain('利润');expect(html).not.toContain('movement-list');expect(html).not.toContain('home-movements-row');expect(html).toContain('home-inline-movements');expect(html.indexOf('rights-product-list')).toBeGreaterThan(html.indexOf('home-year-trend'));expect(html.indexOf('rights-product-list')).toBeLessThan(html.indexOf('card-foot'));expect(html).not.toContain('home-workflows')})
