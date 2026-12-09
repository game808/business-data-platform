import {homeMoney,moneyGroupUnit} from './home-format'
import {useDashboard,usePeriod} from './period'
import {Suspense,lazy,useEffect,useMemo,useState} from 'react'
import {createPortal} from 'react-dom'
import {useRouterState,useNavigate} from '@tanstack/react-router'
import {ChevronDown,FileDown,Info,ListChecks} from 'lucide-react'

import type {ColumnDef} from '@tanstack/react-table'
import {Button,Card,Tabs} from './components/ui'
import SortControl from './components/sort-control'
import {sortRows,type SortDirection} from './sort-rows'
import {DataTable} from './components/data-table'
import {distributorComparisons,labels,num,money,exportSummary,type PurchaseChannelTotal,type TopupType,type EntityRow,type PeriodRow,type Summary} from './api'
import {Change,Loading,ErrorState,Empty} from './components/dashboard-feedback'
const Trend=lazy(()=>import('./components/trend'))
const CalculationDetails=lazy(()=>import('./components/calculation-details'))
export const topupTabs:{value:string,label:string}[]=[{value:'month',label:'月度明细'},{value:'year',label:'年度趋势'}]
export function topupSection(tab:string|undefined,micro:boolean){return micro&&tab==='profit'?'year':tab==='year'?'year':'month'}
function Metric({label,value,unit,displayUnit}:{label:string,value:number|null|undefined,unit:string,displayUnit?:'元'|'万元'}){
 const base=unit==='元'?homeMoney(value,displayUnit):undefined
 const amount=base&&displayUnit==='万元'&&value!=null?{...base,value:money(value/10_000)}:base
 return <div className="kpi"><span>{label}</span><strong title={amount?`原始金额：${amount.exact}`:undefined}>{amount?.value??num(value,unit==='笔')}<small>{amount?.unit??unit}</small></strong></div>
}

function CompactAmount({value,wan=false}:{value:number|null|undefined,wan?:boolean}){
 const base=homeMoney(value,wan?'万元':undefined)
 const amount=wan&&value!=null?{...base,value:money(value/10_000)}:base
 return <b title={`原始金额：${amount.exact}`}>{amount.value} {amount.unit}</b>
}

function PurchaseMetric({label,value,metric,rows,changes}:{label:string,value:number|null|undefined,metric:'amount'|'count'|'profit',rows:PurchaseChannelTotal[],changes?:{label:string,value:number|null|undefined}[]}){
 return <Card className="purchase-metric-group">
  <div className="purchase-metric-heading">
   <Metric label={label} value={value} unit={metric==='count'?'笔':'元'} displayUnit={metric==='count'?undefined:'万元'}/>
   {changes?.length? <div className="purchase-metric-changes">{changes.map(change=><Change key={change.label} label={change.label} value={change.value}/>)}</div>:null}
  </div>
  <dl className="purchase-metric-details">{rows.map(row=><div key={row.name}><dt>{row.name}</dt><dd>{metric==='count'?num(row.count,true):<CompactAmount value={row[metric]} wan/>}</dd></div>)}</dl>
 </Card>
}

export function Qinghai(){return <Topup key='qinghai' type='qinghai_topup'/>}
export function Micro(){return <Topup key='micro' type='micro_topup'/>}
export function Manager(){return <Topup key='manager' type='manager_topup'/>}
function Topup({type}:{type:TopupType}){
 const [traceOpen,setTraceOpen]=useState(false)
 const navigate=useNavigate();
 const {year='',month='',tab:routeTab,entity:routeEntity,owner:routeOwner}=usePeriod()
 const micro=type==='micro_topup',manager=type==='manager_topup',qinghai=type==='qinghai_topup'
 const [exporting,setExporting]=useState(false),[exportError,setExportError]=useState('')
 const section=topupSection(routeTab,micro)
 const yearView=section==='year'
 const [annualMetric,setAnnualMetric]=useState<'amount'|'profit'>(routeTab==='profit'?'profit':'amount')
 useEffect(()=>{if(micro&&routeTab==='profit')setAnnualMetric('profit')},[micro,routeTab])
 const [search,setSearch]=useState(routeEntity||'')
 useEffect(()=>{setSearch(routeEntity||'')},[routeEntity,year,month])
 const owner=qinghai?'':routeOwner||''
 const query=useDashboard(type,year,month,owner)
 const data=query.data,summary:Summary|undefined=data?(section==='year'?data.yearly:data.monthly):undefined
 const rechargeUnit=moneyGroupUnit([data?.daily.amount,data?.monthly.amount,data?.yearly.amount])
 const dailyColumns=useMemo<ColumnDef<PeriodRow>[]>(()=>[{accessorKey:'period',header:'业务日期'},{accessorKey:'amount',header:'充值金额（元）',cell:({row})=>money(row.original.amount)},{accessorKey:'count',header:'充值笔数',cell:({row})=>num(row.original.count,true)},{accessorKey:'amountPeriodRate',header:'较前一业务日',cell:({row})=><Change label="" value={row.original.amountPeriodRate}/>}],[])
 const monthlyColumns=useMemo<ColumnDef<PeriodRow>[]>(()=>[{accessorKey:'period',header:'统计月份'},{accessorKey:'amount',header:'充值金额（元）',cell:({row})=>money(row.original.amount)},{accessorKey:'count',header:'充值笔数',cell:({row})=>num(row.original.count,true)},{accessorKey:'amountPeriodRate',header:'月环比',cell:({row})=><Change label="" value={row.original.amountPeriodRate}/>}],[])
 const faceComparisons=useMemo(()=>distributorComparisons(data??undefined),[data])
 const hasFaceYoy=(data?.distributorMonthlyFaces||[]).some(group=>Number.isFinite(faceComparisons.get(group.distributor)?.amountYoyRate))
 const headerActions=typeof document==='undefined'?null:document.querySelector('.header-actions')
 const yearProfit=micro&&section==='year'&&annualMetric==='profit'
 const [faceSort,setFaceSort]=useState<'amount'|'count'|'mom'|'yoy'>('amount')
 const [faceDirection,setFaceDirection]=useState<SortDirection>('desc')
 const groups=useMemo(()=>{
  const source=(data?.distributorMonthlyFaces||[]).filter(g=>g.distributor.includes(search.trim()))
  const select=(g:typeof source[number]):number|null=>{
   if(faceSort==='count')return g.count
   if(faceSort==='mom')return faceComparisons.get(g.distributor)?.amountPeriodRate??null
   if(faceSort==='yoy')return faceComparisons.get(g.distributor)?.amountYoyRate??null
   return g.amount
  }
  return sortRows(source,select,faceDirection)
 },[data,search,faceSort,faceDirection,faceComparisons])
 return <>{headerActions&&createPortal(<><Button className="header-operation" variant="outline" disabled={!data||query.isFetching} onClick={()=>setTraceOpen(true)}><ListChecks size={15}/>计算明细</Button>{<Button className="header-operation" variant="outline" disabled={exporting||!data||query.isFetching} onClick={async()=>{setExporting(true);setExportError('');try{await exportSummary(type,year||data?.displayYear||'',section==='year'?'':data?.monthly.latestPeriod||'',owner)}catch(e){setExportError((e as Error).message)}finally{setExporting(false)}}}><FileDown size={15}/>{exporting?'导出中…':section==='year'?'导出年度摘要':'导出本月摘要'}</Button>}</>,headerActions)}<Tabs value={section} onValueChange={tab=>void navigate({to:micro?'/micro':manager?'/manager':'/qinghai',search:{year:year||undefined,month:month||undefined,tab,entity:routeEntity,owner:owner||undefined}})} items={topupTabs}/>

 {query.isFetching&&!query.isPending&&<p className="operation-notice" role="status">正在更新统计，暂时保留上次结果…</p>}{exportError&&<p className="form-error" role="alert">{exportError}</p>}{query.isPending?<Loading/>:query.isError?<ErrorState error={query.error} retry={()=>query.refetch()}/>:!data||!summary?owner?<Card className="empty-state"><Info size={32}/><h2>该负责人在所选期间暂无统计数据</h2><p>请确认配置中心已分配并保存该负责人的渠道或地市，且所选期间有业务记录。</p><Button variant="outline" onClick={()=>void navigate({to:manager?'/manager':'/micro',search:{year:year||undefined,month:month||undefined,tab:routeTab}})}>查看全部数据</Button></Card>:<Empty business={labels[type]}/>: <>{micro?<div className="micro-summary" aria-label={yearView?'年度指标':'月度指标'}>
 <PurchaseMetric label={yearView?'本年总充值额':'当月充值额'} value={summary.amount} metric="amount" changes={[
  {label:yearView?'年度环比':'月度环比',value:summary.amountPeriodRate},
  {label:yearView?'年度同比':'月度同比',value:summary.amountYoyRate},
 ].filter(change=>Number.isFinite(change.value))} rows={data.purchaseChannelBreakdown?.[yearView?'yearly':'monthly']||[]}/>
 <PurchaseMetric label={yearView?'本年充值笔数':'所选月充值笔数'} value={summary.count} metric="count" changes={[{label:yearView?'年度环比':'月度环比',value:summary.countPeriodRate}]} rows={data.purchaseChannelBreakdown?.[yearView?'yearly':'monthly']||[]}/>
 <PurchaseMetric label={yearView?'年度利润':'当月利润'} value={summary.profit} metric="profit" changes={[{label:yearView?'年度环比':'月度环比',value:summary.profitPeriodRate}]} rows={data.purchaseChannelBreakdown?.[yearView?'yearly':'monthly']||[]}/>
 </div>:<Card className="topup-metrics" aria-label={yearView?'年度指标':'月度指标'}>
 <Metric label={yearView?'本年总充值额':'当月充值额'} value={summary.amount} unit="元" displayUnit={rechargeUnit}/>
 <Metric label={yearView?'本年充值笔数':'所选月充值笔数'} value={summary.count} unit="笔"/>
 {Number.isFinite(summary.amountPeriodRate)&&<div className="kpi"><span>{yearView?'年度':'月度'}环比</span><Change label="" value={summary.amountPeriodRate}/></div>}
 {Number.isFinite(summary.amountYoyRate)&&<div className="kpi"><span>{yearView?'年度':'月度'}同比</span><Change label="" value={summary.amountYoyRate}/></div>}
 </Card>}
 {section==='year'&&<Card className="trend-card"><div className="section-heading"><div><h2>{`${data.displayYear} 年每月${yearProfit?'利润':'充值金额'}`}</h2><p>统计更新至 {data.annualAsOfDate||data.daily.latestPeriod} · 单位：元</p></div>{micro&&<div className="segmented" role="group" aria-label="年度趋势指标"><Button variant="ghost" aria-pressed={annualMetric==='amount'} onClick={()=>setAnnualMetric('amount')}>金额</Button><Button variant="ghost" aria-pressed={annualMetric==='profit'} onClick={()=>setAnnualMetric('profit')}>利润</Button></div>}</div><Suspense fallback={<div className="chart chart-empty" role="status">正在加载图表…</div>}><Trend rows={data.monthlyRows||[]} metric={yearProfit?'profit':'amount'} year/></Suspense></Card>}

 {manager&&<ManagerDetails key={owner} data={data} yearView={section==='year'}/>}
 {section==='month'&&!manager&&<Card className="faces-card"><div className="section-heading"><div><h2>各分销商面值统计</h2>{!hasFaceYoy&&<span className="missing-comparison">月同比 —</span>}<p>{data.monthly.latestPeriod} · 按充值金额降序，点击分销商查看面值明细；环比、同比按充值金额比较{data.comparisonDetails?.sameProgress?`（同进度截至 ${Number(data.comparisonDetails.throughDay)} 日）`:'（整月）'}</p></div><input aria-label="筛选分销商" placeholder="筛选分销商名称" value={search} onChange={e=>setSearch(e.target.value)}/><SortControl options={[{key:"amount",label:"充值金额"},{key:"count",label:"充值笔数"},{key:"mom",label:"月环比"},{key:"yoy",label:"月同比"}]} value={faceSort} direction={faceDirection} onChange={key=>setFaceSort(key as "amount"|"count"|"mom"|"yoy")} onDirectionChange={setFaceDirection}/>{search&&<Button variant="ghost" onClick={()=>setSearch('')}>清除筛选</Button>}</div>{!groups.length?<p className="empty-row">{search?'未找到匹配的分销商':'暂无分销商面值明细'}</p>:groups.map(g=><details className="face-group" key={g.distributor}><summary><ChevronDown size={16}/><strong>{g.distributor}</strong><span>{num(g.count,true)} 笔</span><CompactAmount value={g.amount} wan/><div className="face-comparisons" title={`比较基数：上月 ${money(faceComparisons.get(g.distributor)?.previousAmount)} 元；去年同月 ${money(faceComparisons.get(g.distributor)?.yoyAmount)} 元。基数缺失或为零时不计算增减率。`}><Change label="月环比" value={faceComparisons.get(g.distributor)?.amountPeriodRate}/>{Number.isFinite(faceComparisons.get(g.distributor)?.amountYoyRate)&&<Change label="月同比" value={faceComparisons.get(g.distributor)?.amountYoyRate}/>}</div></summary><div className="table-scroll"><table><thead><tr><th>充值面值</th><th className="numeric">笔数</th><th className="numeric">充值金额（万元）</th><th className="numeric">月充值金额占比</th></tr></thead><tbody>{g.faces.map(f=><tr key={f.label}><td>{f.label}{f.faceValue!=null?' 元':''}</td><td className="numeric">{num(f.count,true)}</td><td className="numeric" title={`原始金额：${money(f.amount)} 元`}>{money(f.amount/10_000)}</td><td className="numeric"><span className="share"><i style={{width:`${Math.max(0,Math.min(100,(f.amountShare||0)*100))}%`}}/></span>{f.amountShare==null?'—':`${num(f.amountShare*100)}%`}</td></tr>)}</tbody><tfoot><tr><th>合计</th><td className="numeric">{num(g.count,true)}</td><td className="numeric" title={`原始金额：${money(g.amount)} 元`}>{money(g.amount/10_000)}</td><td className="numeric">{g.amount>0?'100%':'—'}</td></tr></tfoot></table></div></details>)}</Card>}
 <Card>{section==='year'?<details><summary className="section-heading"><h2>每月金额与笔数{micro?'及利润':''}</h2><ChevronDown size={18}/></summary><DataTable label={yearView?'每月金额与笔数':'当月每日金额与笔数'} data={data.monthlyRows||[]} columns={micro?[...monthlyColumns,{accessorKey:'profit',header:'利润（元）',cell:({row})=>money(row.original.profit)}]:monthlyColumns}/></details>:<details><summary className="section-heading"><h2>整月逐日明细</h2><ChevronDown size={18}/></summary><DataTable label="当月每日金额与笔数" data={data.currentMonthDailyRows||[]} columns={dailyColumns}/></details>}</Card>
 {traceOpen&&<Suspense fallback={null}><CalculationDetails owner={owner} open={traceOpen} onOpenChange={setTraceOpen} type={type} year={data.displayYear} month={data.monthly.latestPeriod}/></Suspense>}<footer className="compact-data-source"><span>更新至 {section==='year'?data.annualAsOfDate||data.daily.latestPeriod:data.daily.latestPeriod}</span><details><summary aria-label="查看统计口径与数据说明"><Info size={14}/></summary><div className="data-note-popover"><p>{micro?'充值金额按销售价统计；仅有指定进货渠道（见渠道白名单）进货记录的分销商不计入小额话费，负责人筛选在此范围内生效。利润沿用配置中心规则。':manager?'全部客户经理数据纳入统计，按地市负责人配置筛选。':'充值金额沿用配置中心的取数规则。'}</p><p>{section==='year'?data.yearlyComparisonScope:data.monthlyComparisonScope}</p><p>统计期间：{summary.latestPeriod}；统计金额：{money(summary.amount)} 元。</p>{section!=='year'&&data.comparisonDetails&&<p>环比期间：{data.comparisonDetails.previousMonth}；同比期间：{data.comparisonDetails.yoyMonth}；{data.comparisonDetails.sameProgress?`均截至对应月份 ${Number(data.comparisonDetails.throughDay)} 日`:'按整月累计比较'}。</p>}<p>环比基数：{money(summary.previousAmount as number|null|undefined)} 元；同比基数：{money(summary.yoyAmount as number|null|undefined)} 元。缺失基数或基数为零时不计算百分比。</p><p>月环比、同比和年度对比沿用原统计接口。无记录日期可能无业务或未上传，不自动填零。</p><p>分销商金额及面值占比使用当前配置口径，不在网页端重新计算利润。</p><p>数据同步：{data.syncUpdatedAt||'以业务截止日期为准'}</p></div></details></footer></>}
 </>
}

function ManagerDetails({data,yearView}:{data:import('./api').Dashboard,yearView:boolean}){
 const routeEntity=useRouterState({select:s=>s.location.search.entity})
 const [search,setSearch]=useState(routeEntity||''),[city,setCity]=useState(''),[mode,setMode]=useState('manager')
 useEffect(()=>{setSearch(routeEntity||'');if(routeEntity){setCity('');setMode('manager')}},[routeEntity,data.monthly.latestPeriod])
 const [entitySort,setEntitySort]=useState<'primary'|'count'|'periodRate'|'yoyRate'>('primary')
 const [entityDirection,setEntityDirection]=useState<SortDirection>('desc')
 const rows=useMemo(()=>{
  const source=mode==='city'?data.cityMonthlyRows||[]:yearView?data.entityYearlyRows||[]:data.entityMonthlyRows||[]
  const filtered=source.filter(r=>(yearView||r.period===data.monthly.latestPeriod)&&(yearView||Number(r.primary)||Number(r.count)||0)&&(!city||r.city===city)&&(!search.trim()||`${r.city||''} ${r.manager||''} ${r.entity}`.includes(search.trim())))
  const select=(row:(typeof filtered)[number]):number|null=>{
   if(entitySort==='count')return row.count
   if(entitySort==='periodRate')return row.periodRate??null
   if(entitySort==='yoyRate')return row.yoyRate??null
   return row.primary
  }
  return sortRows(filtered,select,entityDirection)
 },[data,yearView,mode,city,search,entitySort,entityDirection])
 const columns=useMemo<ColumnDef<EntityRow>[]>(()=>[{accessorKey:'entity',header:mode==='city'?'地市':'地市 / 客户经理'},{accessorKey:'period',header:yearView&&mode==='city'?'月份':'统计周期'},{accessorKey:'primary',header:'充值金额（元）',cell:({row})=>money(row.original.primary)},{accessorKey:'count',header:'充值笔数',cell:({row})=>num(row.original.count,true)},...(!yearView?[{accessorKey:'periodRate',header:'月环比',cell:({row}:{row:{original:EntityRow}})=><Change label="" value={row.original.periodRate}/>},{accessorKey:'yoyRate',header:'月同比',cell:({row}:{row:{original:EntityRow}})=><Change label="" value={row.original.yoyRate}/>}]:[])],[mode,yearView])
 return <Card className="manager-details-card"><div className="section-heading"><div><h2>{yearView?(mode==='city'?'年内各月地市充值明细':'年度客户经理充值统计'):(mode==='city'?'当月地市充值统计':'当月客户经理充值统计')}</h2></div><div className="filters"><div className="segmented"><Button variant="ghost" aria-pressed={mode==='manager'} onClick={()=>setMode('manager')}>客户经理</Button><Button variant="ghost" aria-pressed={mode==='city'} onClick={()=>setMode('city')}>地市</Button></div><label>地市<select value={city} onChange={e=>setCity(e.target.value)}><option value="">全部地市</option>{data.managerCities?.map(c=><option key={c}>{c}</option>)}</select></label><input aria-label="搜索地市或客户经理" placeholder="搜索地市或客户经理" value={search} onChange={e=>setSearch(e.target.value)}/><SortControl options={yearView?[{key:"primary",label:"充值金额"},{key:"count",label:"充值笔数"}]:[{key:"primary",label:"充值金额"},{key:"count",label:"充值笔数"},{key:"periodRate",label:"月环比"},{key:"yoyRate",label:"月同比"}]} value={entitySort} direction={entityDirection} onChange={key=>setEntitySort(key as "primary"|"count"|"periodRate"|"yoyRate")} onDirectionChange={setEntityDirection}/>{(search||city)&&<Button variant="ghost" onClick={()=>{setSearch('');setCity('')}}>清除筛选</Button>}</div></div><DataTable label={yearView?(mode==='city'?'年内各月地市充值明细':'年度客户经理充值统计'):(mode==='city'?'当月地市充值统计':'当月客户经理充值统计')} key={`${yearView}-${mode}-${city}`} data={rows} columns={columns}/></Card>
}
