import {useState,type Ref} from 'react'
import {createPortal} from 'react-dom'
import HomeDailyTrend from './components/home-daily-trend'
import {useQueries,useQuery} from '@tanstack/react-query'
import {ArrowRight,Info,TriangleAlert,TrendingUp,TrendingDown} from 'lucide-react'
import {Button,Card,Modal} from './components/ui'
import {Change} from './components/dashboard-feedback'
import {homeMoney,moneyGroupUnit} from './home-format'
import {businessIcons} from './navigation'
import {businessTypes,labels,num,money,compare,getOverview,getDailyTrend,getDashboard,type Dashboard,type BusinessType} from './api'
const dashboardPaths:Record<BusinessType,string>={rights_product:'rights',qinghai_topup:'qinghai',micro_topup:'micro',manager_topup:'manager'}
export function detailHref(type:BusinessType,year?:string,month?:string,latestPeriod?:string){
 const params=new URLSearchParams()
 if(type!=='rights_product')params.set('tab','month')
 const current=month||latestPeriod
 if(current)params.set('month',current)
 if(year)params.set('year',year)
 const query=params.toString()
 return '#/'+dashboardPaths[type]+(query?'?'+query:'')
}
export function Home({year,month,headingTarget,gridRef,types=businessTypes}:{year?:string,month?:string,headingTarget?:HTMLElement|null,gridRef?:Ref<HTMLDivElement>;types?:readonly BusinessType[]}={}){
 const [productPickerTarget,setProductPickerTarget]=useState<HTMLDivElement|null>(null)
 const queries=useQueries({queries:types.map(type=>({
  queryKey:year||month?['overview',type,year,month]:['overview',type],
  queryFn:async ({signal}:{signal:AbortSignal})=>{
   if(!year&&!month)return getOverview(signal,type)
   const dashboard=await getDashboard(type,year||'',signal)
   if(!dashboard||(year&&dashboard.displayYear!==year)||(month&&!dashboard.availableMonths?.includes(month)))return {}
   const selected=month&&month!==dashboard.monthly.latestPeriod?await getDashboard(type,year||'',signal,month):dashboard
   return selected?{[type]:selected}:{} as Partial<Record<BusinessType,Dashboard>>
  }
 }))})
 const periodParams=new URLSearchParams()
 if(year)periodParams.set('year',year)
 if(month)periodParams.set('month',month)
 const refundSuffix='?tab=refund'+(periodParams.size?'&'+periodParams:'')
 const heading=<div className="home-overview-heading">
  <h1 className="header-page-title">{month?month+' 业务概况':year?year+' 年业务概况':'本月业务概况'}</h1>
 </div>
 return <div className="home-overview">
 {headingTarget?createPortal(heading,headingTarget):heading}
 {!types.length&&<div className="empty-state">当前账号暂无可查看的业务看板</div>}
 {<div className="business-grid" ref={gridRef}>{types.map((type,index)=>{const query=queries[index],d=query.data?.[type],Icon=businessIcons[type],count=type==='rights_product',rechargeUnit=moneyGroupUnit([d?.daily.amount,d?.monthly.amount,d?.yearly.amount]),profitUnit=moneyGroupUnit([d?.monthly.profit,d?.yearly.profit]);const metrics=d?[{label:count?'最新日办理':'最新日充值',value:count?d.daily.count:d.daily.amount,unit:count?'笔':'元'},{label:count?'年度办理':'当月充值笔数',value:count?d.yearly.count:d.monthly.count,unit:'笔'},...(count?[{label:'退费待核对',value:d.attention?.refundReviewGroups,unit:'组',href:'#/rights'+refundSuffix+'&entity=pending'},{label:'其中超退提醒',value:d.attention?.overRefundGroups,unit:'组',href:'#/rights'+refundSuffix+'&entity=over'}]:[...(type==='micro_topup'?[{label:'当月利润',value:d.monthly.profit,unit:'元'},{label:'年度利润',value:d.yearly.profit,unit:'元'}]:[{label:'年度充值金额',value:d.yearly.amount,unit:'元'},{label:'年度充值笔数',value:d.yearly.count,unit:'笔'}])])]:[];return <Card key={type} className={`business-card business-${type}`}><div className="business-heading"><span className="business-icon"><Icon size={21}/></span><h2>{labels[type]}</h2>{count&&<div className="home-product-picker-slot" ref={setProductPickerTarget}/>}<a href={detailHref(type,year,month,d?.monthly.latestPeriod)}  aria-label={'打开'+labels[type]+'看板'} className="detail-link card-entry">查看详情<ArrowRight size={14}/></a></div>{query.isPending?<div className="business-empty" role="status"><p>正在读取{labels[type]}统计…</p></div>:query.isError?<div className="business-empty" role="alert"><p>{query.error.message}</p><Button variant="outline" onClick={()=>query.refetch()}>重新加载</Button></div>:!d?<div className="business-empty"><h3>{year||month?'所选期间暂无数据':'等待第一份数据'}</h3><p>导入后展示月度概况</p></div>:<><div className="home-primary"><div><div className="metric-label">{d.monthly.latestPeriod} · {count?'当月办理量':'当月充值金额'}</div><div className="hero-number">{count?<>{num(d.monthly.count,true)}<small>笔</small></>:<HomeMoney value={d.monthly.amount} unit={rechargeUnit}/>}</div></div><div className="changes"><MajorChange value={compare(d.monthly,type)}/>{(compare(d.monthly,type)==null||Math.abs(compare(d.monthly,type)!)<.3)&&<Change className="home-mom-change" label="月环比" value={compare(d.monthly,type)}/>}{compare(d.monthly,type,true)!=null&&<Change label="月同比" value={compare(d.monthly,type,true)}/>}</div></div><HomeTrend data={d} pickerTarget={productPickerTarget}/><div className="detail-grid">{metrics.map(m=><div key={m.label}><span>{m.label}</span>{'href' in m?<a href={m.href}><strong><span className="home-refund-risk-value">{num(m.value,true)}</span><small>{m.unit}</small></strong><ArrowRight size={12}/></a>:<strong>{m.unit==='元'?<HomeMoney value={m.value} unit={m.label.includes('利润')?profitUnit:rechargeUnit}/>:<>{num(m.value,true)}<small>{m.unit}</small></>}</strong>}</div>)}</div>{(!month||d.channelMovements?.date===d.daily.latestPeriod)&&<HomeInsights data={d} type={type}/>}<div className="card-foot"><span>更新至 {d.daily.latestPeriod}</span><details className="home-data-note"><summary aria-label={labels[type]+'数据说明'}><Info size={14}/>数据说明</summary><div><p>{d.completenessNote||'数据以已上传并纳入统计的记录为准。'}</p>{!count&&<p>精确金额：最新日 {money(d.daily.amount)} 元；当月 {money(d.monthly.amount)} 元；年度 {money(d.yearly.amount)} 元。{type==='micro_topup'&&`当月利润 ${money(d.monthly.profit)} 元；年度利润 ${money(d.yearly.profit)} 元。`}</p>}<p>月环比按相同进度比较，缺少基数时不计算百分比。涨跌采用红涨绿跌。</p>{d.channelMovements&&<p>展示增减至少 {num(d.channelMovements.minimumChange,true)} {d.channelMovements.unit} 的渠道，按实际增减量排序，最多显示三条；变化达到 {num(d.channelMovements.minimumRate*100)}% 或新增业务时，额外标注“明显异动”。</p>}</div></details></div></>}</Card>})}</div>}

 </div>
}

function HomeTrend({data,pickerTarget}:{data:Dashboard;pickerTarget:HTMLDivElement|null}){
 const month=data.monthly.latestPeriod
 const needsDailyRows=data.currentMonthDailyRows===undefined
 const needsProducts=data.businessType==='rights_product'&&data.rightsDailyFilterRows===undefined
 const query=useQuery({
  queryKey:['home-daily-trend',data.businessType,month,data.daily.latestPeriod,data.syncUpdatedAt],
  queryFn:({signal})=>getDailyTrend(data.businessType,month,signal),
  enabled:needsDailyRows||needsProducts,
 })
 const rows=data.currentMonthDailyRows??query.data?.currentMonthDailyRows
 if(!rows&&query.isError)return <div className="home-year-trend" role="alert"><span>每日趋势读取失败</span><Button variant="ghost" onClick={()=>query.refetch()}>重试</Button></div>
 if(!rows)return <div className="home-year-trend" role="status">正在读取当月每日趋势…</div>
 return <HomeDailyTrend pickerTarget={pickerTarget} data={{...data,currentMonthDailyRows:rows,rightsDailyFilterRows:data.rightsDailyFilterRows??query.data?.rightsDailyFilterRows}}/>
}

function HomeInsights({data,type}:{data:Dashboard,type:BusinessType}){
 const [open,setOpen]=useState(false),m=data.channelMovements,label=type==='manager_topup'?'客户经理变化':'渠道变化';
 const summary=!m?'待更新':m.status==='insufficient'?'待比较':m.rows.length?`${m.rows.length} 条变化`:'暂无明显变化';
 return <section className="home-movement-business"><div className="home-movement-business-heading"><h3>{label}</h3><button className="home-insights-trigger" onClick={()=>setOpen(true)} aria-label={`${labels[type]}${label}：${summary}`}><span>{summary}</span><ArrowRight size={12}/></button></div>{m?.status==='ready'&&m.rows.length>0?<ul className="home-inline-movements">{m.rows.slice(0,3).map(r=><li key={r.entity+'|'+r.context}><a href={'#/'+dashboardPaths[type]+'?tab=month&month='+m.date.slice(0,7)+'&entity='+encodeURIComponent(r.entity)} title={`${r.entity}${r.context?' · '+r.context:''}；${num(r.previous)} → ${num(r.current)} ${m.unit}`}><span>{r.entity}</span><strong className={r.delta>0?'positive':'negative'}>{r.delta>0?'↑':'↓'} {num(Math.abs(r.delta))}<small>{m.unit}</small></strong></a></li>)}</ul>:<p>{summary==='待比较'?'可比数据不足，查看详情':summary==='待更新'?'变化数据待更新':'暂无明显变化'}</p>}<Modal className="home-movements-modal" open={open} onOpenChange={setOpen} title={`${labels[type]} · ${label}`} description={m?`${m.date} 对比 ${m.previousDate}`:'按最近业务日比较渠道变化。'}><HomeInsightDetails data={data} type={type}/></Modal></section>
}

export function HomeInsightDetails({data:d,type}:{data:Dashboard,type:BusinessType}){
 const m=d.channelMovements,count=type==='rights_product'
 const route=dashboardPaths[type]
 return <section className="home-insights" aria-label="业务分析与异动"><div className="insight-heading"><h3>{type==='manager_topup'?'客户经理变化':'渠道变化'}</h3>{m&&<small>{m.date} 对比 {m.previousDate}</small>}</div>
 {!m?<p className="muted" role="status">异动分析服务尚未更新，请重启平台服务后刷新。</p>:m.status==='insufficient'?<p className="muted">缺少 {m.previousDate} 或 {m.date} 的可比记录，暂不判断。</p>:m.rows.length===0?<p className="muted">暂无达到展示门槛的变化。</p>:<ul className="movement-list">{m.rows.slice(0,3).map(r=>{const Up=r.delta>0?TrendingUp:TrendingDown;return <li key={r.entity+'|'+r.context}><a href={'#/'+route+'?tab=month&month='+m.date.slice(0,7)+'&entity='+encodeURIComponent(r.entity)}><Up size={16} className={r.delta>0?'positive':'negative'}/><span><strong>{r.entity}</strong>{r.significant&&<em className="movement-alert">需关注</em>}{r.context&&<small>{r.context}</small>}<span title={!count?`精确金额：${money(r.previous)} → ${money(r.current)} 元`:undefined}>{num(r.previous,true)} → {num(r.current,true)} {m.unit}{!count?` · ${num(r.count,true)} 笔`:''}</span></span><span className={'movement-change '+(r.delta>0?'positive':'negative')}>{r.delta>0?'增加':'减少'} {count?num(Math.abs(r.delta),true):money(Math.abs(r.delta))} {m.unit}<small>{r.rate==null?'新增业务':`${num(Math.abs(r.rate)*100)}%`}</small></span></a></li>})}</ul>}{m&&m.rows.length>3&&<a className="detail-link" href={'#/'+route+'?tab=month&month='+m.date.slice(0,7)}>查看全部<ArrowRight size={14}/></a>}
</section>
}

export function MajorChange({value}:{value:number|null|undefined}){
 if(value==null||!Number.isFinite(value)||Math.abs(value)<.3)return null;
 const description=`月环比大幅${value>0?'增长':'下降'} ${num(Math.abs(value)*100)}%，变化幅度 ≥30%`;
 return <span className="home-major-change" data-direction={value>0?"up":"down"} title={description} aria-label={description} tabIndex={0}><TriangleAlert size={13}/><span>月环比 <strong className={value>0?'positive':'negative'}>{num(Math.abs(value)*100)}%</strong></span></span>
}

function HomeMoney({value,unit}:{value:number|null|undefined,unit?:'元'|'万元'}){const amount=homeMoney(value,unit);return <span className="home-money" title={amount.exact} aria-label={amount.exact}>{amount.value}<small>{amount.unit}</small></span>}
