import {describe,it,expect,vi} from 'vitest'
import {renderToStaticMarkup} from 'react-dom/server'

const store=vi.hoisted(()=>({data:null as any}))
vi.mock('@tanstack/react-router',()=>({
 useRouterState:({select}:{select:(state:any)=>any})=>select({location:{search:{}}}),
 useNavigate:()=>()=>{},
}))
vi.mock('./period',()=>({
 usePeriod:()=>({year:'',month:'',tab:undefined,entity:undefined}),
 useDashboard:()=>({data:store.data,isPending:false,isError:false,isFetching:false,error:null,refetch:()=>{}}),
}))
import {Qinghai,Micro,Manager} from './pages'

const summary={latestPeriod:'2026-11',amount:1200,count:20,profit:120}
const data={
 businessType:'qinghai_topup',displayYear:'2026',
 daily:{...summary,latestPeriod:'2026-11-05'},monthly:summary,yearly:{...summary,latestPeriod:'2026'},
 distributorMonthlyRows:[{period:'2026-11',distributor:'甲渠道',amount:1200,count:20}],
 distributorMonthlyFaces:[{distributor:'甲渠道',amount:1200,count:20,faces:[{label:'50',faceValue:50,count:20,amount:1000,amountShare:1}]}],
 currentMonthDailyRows:[{period:'2026-11-01',amount:1200,count:20,amountPeriodRate:null}],
 monthlyRows:[],entityMonthlyRows:[],entityYearlyRows:[],cityMonthlyRows:[],managerCities:[],
 comparisonDetails:{sameProgress:false},monthlyComparisonScope:'整月',yearlyComparisonScope:'全年',
 annualAsOfDate:'2026-11-05',syncUpdatedAt:'',
}
function render(Component:()=>any,type:string){
 store.data={...data,businessType:type}
 return renderToStaticMarkup(<Component/>)
}
function tabs(html:string){expect(html).toContain('月度明细');expect(html).toContain('年度趋势');expect(html).not.toContain('月度概览');expect(html).not.toContain('利润分析')}

describe('三个话费看板的默认视图',()=>{
 it('青海话费的分销商面值和逐日明细按需展开',()=>{
  const html=render(Qinghai,'qinghai_topup')
  tabs(html)
  expect(html).toContain('各分销商面值统计')
  expect(html).toContain('点击分销商查看面值明细')
  expect(html).toContain('<details class="face-group">')
  expect(html).not.toMatch(/<details class="face-group"[^>]*\sopen\b/)
  expect(html).toContain('充值面值')
  expect(html).toContain('整月逐日明细')
  expect(html).not.toContain('当月利润')
 })
 it('小额话费月度明细只保留一行当月充值额、笔数与利润',()=>{
  const html=render(Micro,'micro_topup')
  tabs(html)
  expect(html).toContain('当月充值额')
  expect(html).toContain('充值笔数')
  expect(html).toContain('当月利润')
  expect(html).not.toContain('年度利润')
  expect(html).not.toMatch(/<details class="face-group" open=""/)
 })
 it('客户经理话费直接进入客户经理明细并保留客户经理／地市切换',()=>{
  const html=render(Manager,'manager_topup')
  tabs(html)
  expect(html).toContain('当月客户经理充值统计')
  expect(html).toContain('>客户经理<')
  expect(html).toContain('>地市<')
  expect(html).not.toContain('各分销商面值统计')
 })
})
