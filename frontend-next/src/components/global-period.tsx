import {useNavigate,useRouterState} from '@tanstack/react-router'
import {useQueries} from '@tanstack/react-query'
import {getOverview,type BusinessType} from '../api'
import {dashboardRoutes,rememberPeriod,useDashboard,useFinanceMonth,usePeriod} from '../period'
import {useOwnerOptions} from '../owners'

export function GlobalPeriod({types}:{types:BusinessType[]}){
 const path=useRouterState({select:s=>s.location.pathname})
 if(path==='/finance')return <FinancePeriod/>
 if(path==='/'||path==='/business')return types.length?<HomePeriod types={types}/>:null
 return dashboardRoutes[path]?<DashboardPeriod key={path} path={path}/>:null
}

function PeriodSelects({years,months,year,month}:{years:string[],months:string[],year:string,month:string}){
 const navigate=useNavigate(),period=usePeriod()
 const path=useRouterState({select:s=>s.location.pathname}) as '/'|'/business'|'/rights'|'/qinghai'|'/micro'|'/manager'
 function change(nextYear:string,nextMonth?:string){
  rememberPeriod(path,{year:nextYear||undefined,month:nextMonth})
  void navigate({to:path,search:{...period,year:nextYear||undefined,month:nextMonth,entity:undefined}})
 }
 const roster=useOwnerOptions()
 const paths=path==='/manager'||path==='/micro'
 const owners=path==='/manager'?roster.manager_topup||[]:path==='/micro'?roster.micro_topup||[]:[]
 const yearOptions=[...new Set([...years,...(year?[year]:[])])].sort().reverse()
 const monthOptions=[...new Set([...months,...(month?[month]:[])])].sort().reverse()
 return <div className="global-period" role="group" aria-label="统计期间">
  <select aria-label="统计年度" value={year} disabled={!yearOptions.length} onChange={e=>change(e.target.value)}>
   {!year&&<option value="" disabled>选择年度</option>}
   {yearOptions.map(y=><option key={y} value={y}>{y}年</option>)}
  </select>
  <select aria-label="统计月份" value={month} disabled={!monthOptions.length} onChange={e=>change(e.target.value.slice(0,4),e.target.value)}>
   {!month&&<option value="" disabled>选择月份</option>}
   {monthOptions.map(m=><option key={m} value={m}>{Number(m.slice(5))}月</option>)}
  </select>
 {paths&&(owners.length>0?<select aria-label="负责人" value={period.owner||''} onChange={event=>void navigate({to:path,search:{...period,owner:event.target.value||undefined,entity:undefined}})}>
  <option value="">全部负责人</option>
  {owners.map(owner=><option key={owner} value={owner}>{owner}</option>)}
  <option value="unassigned">未分配</option>
 </select>:<select aria-label="负责人" disabled title="负责人名单由服务端下发；若一直为空，说明后端还没重启到新版本"><option>负责人名单未加载</option></select>)}
 </div>
}

function DashboardPeriod({path}:{path:string}){
 const {year='',month=''}=usePeriod()
 const {data}=useDashboard(dashboardRoutes[path],year)
 const selectedMonth=month||data?.monthly.latestPeriod||''
 return <PeriodSelects year={year||data?.displayYear||selectedMonth.slice(0,4)} month={selectedMonth} years={data?.availableYears||[]} months={data?.availableMonths||[]}/>
}

function HomePeriod({types}:{types:BusinessType[]}){
 const {year='',month=''}=usePeriod()
 const latest=useQueries({queries:types.map(type=>({queryKey:['overview',type],queryFn:({signal})=>getOverview(signal,type)}))})
 const data=latest.flatMap((q,i)=>q.data?.[types[i]]?[q.data[types[i]]!]:[])
 const years=[...new Set(data.flatMap(d=>d.availableYears||[d.displayYear||d.monthly.latestPeriod.slice(0,4)]))]
 const selectedYear=year||years.sort().at(-1)||''
 const latestMonth=data.flatMap(d=>[d.monthly.latestPeriod,...(d.availableMonths||[])])
  .filter(value=>value.startsWith(selectedYear+'-')).sort().at(-1)||''
 const availableMonths=[...new Set(data.flatMap(d=>d.availableMonths||[]))]
  .filter(value=>value.startsWith(selectedYear+'-')).sort()
 return <PeriodSelects year={selectedYear} month={month||latestMonth} years={years} months={availableMonths.length?availableMonths:calendarMonths(selectedYear)}/>
}

export function calendarMonths(year:string){
 return Array.from({length:12},(_,i)=>year+'-'+String(i+1).padStart(2,'0'))
}

function FinancePeriod(){
 const search=usePeriod(),navigate=useNavigate()
 const month=useFinanceMonth()
 return <div className="global-period"><input aria-label="业务年月" type="month" value={month} onChange={e=>{const value=e.target.value;if(value)void navigate({to:'/finance',search:{...search,year:value.slice(0,4),month:value}})}}/></div>
}
