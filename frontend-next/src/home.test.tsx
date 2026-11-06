import {describe,it,expect} from 'vitest'
import {renderToStaticMarkup} from 'react-dom/server'
import {QueryClient,QueryClientProvider} from '@tanstack/react-query'
import {Home,MajorChange} from './home'
import {businessTypes,money,num} from './api'
function renderHome(attention:Record<string,number>){const client=new QueryClient({defaultOptions:{queries:{staleTime:Infinity,retry:false}}});client.setQueryData(['finance-overview'],{attention});businessTypes.forEach(type=>{const latest=type==='rights_product'?'2026-09-30':'2026-10-04';const summary={latestPeriod:latest.slice(0,7),count:100,amount:2000,profit:123.4};client.setQueryData(['overview',type],{[type]:{businessType:type,daily:{...summary,latestPeriod:latest},monthly:summary,yearly:summary,channelMovements:{date:latest,previousDate:'2026-10-03',status:'ready',unit:'元',minimumChange:1,minimumRate:.3,rows:Array.from({length:5},(_,i)=>({entity:'渠道'+i,context:'产品',current:3500,previous:9625,delta:-6125,rate:1,count:1,previousCount:1}))}}})});return renderToStaticMarkup(<QueryClientProvider client={client}><Home/></QueryClientProvider>)}
const zero={pendingCosts:0,draftMonths:0,receivableMonths:0,payableMonths:0,unlinkedVouchers:0}
describe('overview presentation',()=>{
 it('formats currency with two decimals while preserving integer counts and missing data',()=>{expect(money(3510275)).toBe('3,510,275.00');expect(money(123.4)).toBe('123.40');expect(money(0)).toBe('0.00');expect(money(null)).toBe('—');expect(num(100,true)).toBe('100')})
 it('collapses only known zero financial tasks, highlights different cutoff dates, and promotes profit',()=>{const html=renderHome(zero);expect(html).toContain('本月无需处理的财务事项');expect(html).not.toContain('class="finance-actions"');expect(html).toContain('数据截止 2026-10-04');expect(html).toContain('数据滞后');expect(html).toContain('红涨绿跌');expect(html).toContain('当月利润');expect(html).toContain('123.40');expect(html).not.toContain('渠道3');expect(html).toContain('查看全部')})
 it('keeps nonzero tasks visible',()=>{expect(renderHome({...zero,pendingCosts:1})).toContain('class="finance-actions"')})
})

it('distinguishes large movements without flagging small or missing comparisons',()=>{for(const value of [null,undefined,0,.05,-.299,NaN])expect(renderToStaticMarkup(<MajorChange value={value}/>)).toBe('');expect(renderToStaticMarkup(<MajorChange value={-.7997}/>)).toContain('月环比大幅下降');expect(renderToStaticMarkup(<MajorChange value={.3}/>)).toContain('月环比大幅增长')})
it('provides one accessible dashboard entry per business without nesting independent links',()=>{const html=renderHome(zero);expect(html.match(/card-entry/g)).toHaveLength(4);expect(html).toContain('aria-label="打开权益产品看板"');expect(html).not.toMatch(/<a[^>]*>[^<]*<a/);expect(html).toContain('#/rights?tab=refund')})

it('shortens channel history values while retaining exact amounts for inspection',()=>{const html=renderHome(zero);expect(html).toContain('9,625 → 3,500');expect(html).toContain('精确金额：9,625.00 → 3,500.00 元')})
