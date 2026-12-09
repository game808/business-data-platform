import {useEffect,useMemo,useRef,useState} from 'react'
import {Link} from '@tanstack/react-router'
import {useQuery} from '@tanstack/react-query'
import {CartesianGrid,Line,ComposedChart,ResponsiveContainer,Tooltip,XAxis,YAxis} from 'recharts'
import {request,num} from './api'
import {Card} from './components/ui'
import {usePeriod} from './period'

type KpiRow={product:string,dailyCount:number,monthlyCount:number}
type DailyRow={period:string,count?:number}
type RefundDaily={period:string,product?:string,refundCount?:number}
type Payload={
 rightsProductKpis?:KpiRow[],
 daily?:{latestPeriod?:string},
 monthly?:{latestPeriod?:string},
 currentMonthDailyRows?:DailyRow[],
 rightsDailyFilterRows?:{period:string,product?:string,count?:number}[],
 refunds?:{cohortDailyRows?:RefundDaily[],asOfMonth?:string},
 refundDailyAsOf?:string,
 syncUpdatedAt?:string,
 uploadFileCount?:number,
 quality?:{validRows?:number,invalidAmountRows?:number,amountSourceWarning?:string},
 retention?:{quality?:{monthConflictRows?:number}},
 skippedDuplicateRowCount?:number,
 channelScope?:{enabled?:boolean,channelCount?:number,unlistedChannelRows?:number,missingChannelRows?:number},
 cutoffExcludedRows?:number,
}

const tabs=[
 {value:'overview2',label:'月度概览'},
 {value:'month',label:'月度明细'},
 {value:'year',label:'年度趋势'},
 {value:'refund',label:'退费核对'},
 {value:'retention',label:'留存分析'},
 {value:'profit',label:'利润预估'},
]
const day=(period:string)=>`${Number(period.slice(8,10))}日`
const clock=(value?:string)=>value?value.replace('T',' ').slice(0,19):'—'

/** 权益概览：产品办理量汇总卡 + 山西每日办理量与退费笔数双轴曲线 + 数据来源页脚。 */
export default function RightsOverview(){
 const search=usePeriod()
 const [openDetails,setOpenDetails]=useState(false)
 const dialogRef=useRef<HTMLDialogElement|null>(null)
 useEffect(()=>{
  const dialog=dialogRef.current
  if(!dialog)return
  if(openDetails&&!dialog.open)dialog.showModal()
  if(!openDetails&&dialog.open)dialog.close()
 },[openDetails])
 const query=useQuery({queryKey:['rights-overview',new Date().getFullYear()],queryFn:async({signal})=>{
  const payload=await request<{dashboards?:Record<string,Payload>}>('/api/fixed-dashboards?businessType=rights_product&year='+new Date().getFullYear(),signal)
  return payload.dashboards?.rights_product||{}
 }})
 const data=query.data
 const trend=useMemo(()=>{
  if(!data)return []
  const counts=new Map<string,number>(),refunds=new Map<string,number>()
  for(const row of data.rightsDailyFilterRows||[]){
   if(!String(row.product||'').trim().startsWith('山西'))continue
   counts.set(row.period,(counts.get(row.period)||0)+Number(row.count||0))
  }
  for(const row of (data.refunds?.cohortDailyRows||[])){
   if(!String(row.product||'').trim().startsWith('山西'))continue
   refunds.set(row.period,(refunds.get(row.period)||0)+Number(row.refundCount||0))
  }
  return [...(data.currentMonthDailyRows||[])].sort((a,b)=>a.period.localeCompare(b.period)).map(row=>({
   period:row.period,label:day(row.period),count:counts.get(row.period)||0,refund:refunds.get(row.period)||0,
  }))
 },[data])
 if(query.isPending)return <Card><p>正在读取权益概览…</p></Card>
 if(query.isError)return <Card><p role="alert">{query.error.message}</p></Card>
 if(!data)return null
 const kpis=data.rightsProductKpis||[]
 const retentionQuality=data.retention?.quality||{}
 const amountWarning=[data.quality?.amountSourceWarning||'',data.quality?.invalidAmountRows?` 有 ${num(data.quality.invalidAmountRows,true)} 条金额缺失或无效，当前金额汇总不完整。`:''].join('').trim()
 const scope=data.channelScope||{}
 const filterText=scope.enabled?`白名单 ${num(scope.channelCount||0,true)} 个，未纳入 ${num((scope.unlistedChannelRows||0)+(scope.missingChannelRows||0),true)} 行`:'未启用额外渠道过滤'
 const deferredText=data.cutoffExcludedRows?`今天及未来日期暂缓 ${num(data.cutoffExcludedRows,true)} 行`:'无待处理的未来日期数据'
 const duplicateText=data.skippedDuplicateRowCount?`，已剔除 ${num(data.skippedDuplicateRowCount,true)} 行重复`:'，未发现重复明细'
 return <div className="rights-overview">
  <div className="rights-navigation"><nav className="tabs" aria-label="权益产品视图">
   {tabs.map(item=><Link key={item.value} to="/rights" search={{...search,tab:item.value}} aria-current={item.value==='overview2'?'page':undefined}>{item.label}</Link>)}
  </nav></div>
  {retentionQuality.monthConflictRows?<article className="card warning-badge" role="alert">
   <strong>{num(retentionQuality.monthConflictRows,true)} 条留存月份待核对，未计入留存率</strong>
   <p>原始数据已保存，正常新增和留存照常统计。</p>
  </article>:null}
  {amountWarning?<article className="card warning-badge" role="alert">{amountWarning}</article>:null}
  <h2 className="section-title">汇总</h2>
  <div className="kpis fixed-kpis rights-product-kpis">
   {kpis.length===0?<article className="card kpi product-kpi"><div className="kpi-label">产品办理量</div><div className="kpi-value">—</div><div className="kpi-note">{data.daily?.latestPeriod||'—'} · 暂无产品明细</div></article>:
    kpis.map(row=><article className="card kpi product-kpi" key={row.product}>
     <div className="kpi-label" title={row.product}>{row.product}</div>
     <div className="product-kpi-values">
      <div className="product-kpi-metric"><span>当天办理</span><strong>{num(row.dailyCount,false)} 笔</strong></div>
      <div className="product-kpi-metric"><span>当月办理</span><strong>{num(row.monthlyCount,false)} 笔</strong></div>
     </div>
     <div className="kpi-note">统计截止：{data.daily?.latestPeriod||'—'} · {data.monthly?.latestPeriod||'—'} 累计</div>
    </article>)}
  </div>
  <h2 className="section-title">趋势</h2>
  <article className="card trend-card">
   <div className="trend-card-head"><div className="chart-legend" aria-label="曲线图例">
    <span><i/>山西每日办理量</span><span><i className="refund-line"/>对应办理日退费笔数</span></div></div>
   {/* U4 待办：旧版在出现极端值（首值 > 次值×4）时显示「聚焦日常 / 完整范围」分段控件，尚未还原 */}
   <p className="muted">仅山西两个产品 · 退费按原办理日回溯{data.refundDailyAsOf?`，截至 ${data.refundDailyAsOf}`:''}</p>
   {trend.length===0?<div className="trend-empty">上传本月明细后自动生成曲线</div>:
    <div className="trend-chart-wrap"><ResponsiveContainer width="100%" height={320}>
     <ComposedChart data={trend} margin={{top:12,right:16,bottom:4,left:4}}>
      <CartesianGrid stroke="var(--line)" vertical={false}/>
      <XAxis dataKey="label" tick={{fontSize:12,fill:'var(--muted)'}} tickLine={false} axisLine={{stroke:'var(--line)'}}/>
      <YAxis yAxisId="left" tick={{fontSize:12,fill:'var(--muted)'}} tickLine={false} axisLine={false} label={{value:'办理量（笔）',angle:-90,position:'insideLeft',fill:'var(--muted)',fontSize:12}}/>
      <YAxis yAxisId="right" orientation="right" tick={{fontSize:12,fill:'var(--muted)'}} tickLine={false} axisLine={false} label={{value:'退费笔数（笔）',angle:90,position:'insideRight',fill:'var(--muted)',fontSize:12}}/>
      <Tooltip/>
      <Line yAxisId="left" type="monotone" dataKey="count" name="山西每日办理量" stroke="var(--brand)" strokeWidth={2} dot={{r:2}}/>
      <Line yAxisId="right" type="monotone" dataKey="refund" name="对应办理日退费笔数" stroke="var(--chart-accent)" strokeWidth={2} dot={{r:2}}/>
     </ComposedChart>
    </ResponsiveContainer></div>}
  </article>
  <div className="source-status-bar">
   <span className="source-sync-copy"><span className="source-status"/><strong>数据更新至 {clock(data.syncUpdatedAt)} · 已加载 {num(data.uploadFileCount||1,false)} 份文件</strong></span>
   <button className="source-details-btn" type="button" onClick={()=>setOpenDetails(value=>!value)}>查看同步详情 →</button>
  </div>
  <dialog className="source-details-dialog" ref={dialogRef} onClose={()=>setOpenDetails(false)} onCancel={()=>setOpenDetails(false)}>
   <h3>同步详情</h3>
   <div className="footer-details-grid">
    <div className="footer-detail-item"><strong>纳入统计</strong>{num(data.quality?.validRows,true)} 行{duplicateText}</div>
    <div className="footer-detail-item"><strong>规则过滤</strong>{filterText}</div>
    <div className="footer-detail-item"><strong>暂缓说明</strong>{deferredText}</div>
   </div>
   <div className="manual-actions"><button type="button" onClick={()=>setOpenDetails(false)}>关闭</button></div>
  </dialog>
 </div>
}
