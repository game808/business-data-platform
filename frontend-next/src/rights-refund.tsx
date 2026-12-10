import {useEffect,useMemo,useRef,useState} from 'react'
import {useQueryClient} from '@tanstack/react-query'
import {Link} from '@tanstack/react-router'
import {useQuery} from '@tanstack/react-query'
import {CartesianGrid,Line,LineChart,ResponsiveContainer,Tooltip,XAxis,YAxis} from 'recharts'
import {request,num,money} from './api'
import {Card} from './components/ui'
import {usePeriod} from './period'

type Stage={stage:string,refundMonth?:string|null,refundCount?:number|null,refundRate?:number|null,refundAmount?:number|null,cumulativeRefundRate?:number|null,status?:string,refundPhoneCount?:number|null,supplementRegistrationCount?:number|null,issues?:string[]}
type Channel={channel?:string,bookingCount?:number|null,refundCount?:number|null,refundRate?:number|null,refundAmount?:number|null,issues?:string[]}
type Row={product:string,cohortMonth:string,bookingCount:number|null,refundCount:number|null,refundAmount:number|null,refundRate:number|null,refundForecastAmount?:number|null,refundStages?:Stage[]|null,refundChannels?:Channel[]|null,refundAsOf?:string|null}
type AuditMonth={month:string,registrationCount?:number,refundAmount?:string,cumulativeAmount?:string,allowance?:string|null,excessAmount?:string|null}
type Evidence={fileName?:string,recordNumber?:number,originalDate?:string,refundDate?:string,refundAmount?:string}
type AuditRow={auditKey:string,phone?:string|null,product:string,cohortMonth?:string|null,bookingDates?:string[],refundMonth?:string|null,registrationCount?:number,totalAmount:string,allowance?:string|null,excessAmount?:string|null,overRefund?:boolean,issues?:string[],review?:{resolved?:boolean,note?:string}|null,evidence?:Evidence[],months?:AuditMonth[]}
type Audit={checkedGroups?:number,overRefundGroups?:number,pendingGroups?:number,definition?:string,rows?:AuditRow[]}
type Payload={cohortOverview?:{rows?:Row[]},refunds?:{asOfMonth?:string,rows?:{month:string,amount?:number|string}[],audit?:Audit}}
type Forecast={products?:Record<string,{refund?:(number|null)[]}>}

const tabs=[
 {value:'overview2',label:'月度概览'},
 {value:'month',label:'月度明细'},
 {value:'year',label:'年度趋势'},
 {value:'refund2',label:'退费核对'},
 {value:'retention',label:'留存分析'},
 {value:'profit',label:'利润预估'},
]
const pct=(value:number|null|undefined)=>value==null?'—':(value*100).toFixed(2)+'%'
const seq=(stage:string)=>Number(String(stage).replace(/[^0-9]/g,''))||0
const forecastRate=(forecast:Forecast|undefined,product:string,value:number)=>{
 const rates=forecast?.products?.[String(product||'').trim()]?.refund
 const rate=rates?.[value-1]
 return rate==null?null:Number(rate)
}
/** 旧版 forecastAmountCell：Σ 原办理量 × 该月龄预测退费率 × 30 × 月序 */
const forecastAmount=(forecast:Forecast|undefined,row:Row)=>{
 const rates=forecast?.products?.[String(row.product||'').trim()]?.refund||[]
 const base=Number(row.bookingCount||0)
 if(rates.length===0||!base)return null
 return rates.reduce<number>((sum,rate,index)=>sum+(rate==null?0:base*(Number(rate)/100)*30*(index+1)),0)||null
}

/** 权益退费核对：山西产品按办理批次的 M1–M12 退费率、预测对比与分渠道/分月明细。 */
export default function RightsRefund(){
 const search=usePeriod()
 const [month,setMonth]=useState(''),[product,setProduct]=useState(''),[expanded,setExpanded]=useState('')
 const [status,setStatus]=useState('pending'),[auditSearch,setAuditSearch]=useState(''),[page,setPage]=useState(1)
 const client=useQueryClient()
 const [review,setReview]=useState<AuditRow|null>(null),[note,setNote]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false)
 const reviewRef=useRef<HTMLDialogElement|null>(null)
 useEffect(()=>{const dialog=reviewRef.current;if(!dialog)return;if(review&&!dialog.open)dialog.showModal();if(!review&&dialog.open)dialog.close()},[review])
 const closeReview=()=>{setReview(null);setNote('');setError('')}
 async function submitReview(){
  if(!review)return
  if(!note.trim()){setError('请填写核对备注');return}
  setBusy(true);setError('')
  try{
   await request('/api/refund-review',undefined,{auditKey:review.auditKey,resolved:!review.review?.resolved,note})
   await client.invalidateQueries({queryKey:['rights-refund']})
   closeReview()
  }catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }
 const query=useQuery({queryKey:['rights-refund',new Date().getFullYear()],queryFn:async({signal})=>{
  const payload=await request<{dashboards?:Record<string,Payload>}>('/api/fixed-dashboards?businessType=rights_product&year='+new Date().getFullYear(),signal)
  return payload.dashboards?.rights_product||{}
 }})
 const forecast=useQuery({queryKey:['rights-forecast'],queryFn:({signal})=>request<Forecast>('/api/rights-forecast',signal)})
 const rows=query.data?.cohortOverview?.rows||[]
 const shanxi=useMemo(()=>rows.filter(row=>String(row.product||'').trim().startsWith('山西')),[rows])
 const months=useMemo(()=>Array.from(new Set(shanxi.map(row=>row.cohortMonth))).sort().reverse(),[shanxi])
 const products=useMemo(()=>Array.from(new Set(shanxi.map(row=>String(row.product||'').trim()))).sort(),[shanxi])
 const visible=shanxi.filter(row=>(!month||row.cohortMonth===month)&&(!product||String(row.product||'').trim()===product))
 const stageSeqs=useMemo(()=>Array.from(new Set(visible.flatMap(row=>(row.refundStages||[]).filter(stage=>stage.status!=='not_due').map(stage=>seq(stage.stage))))).filter(v=>v>0).sort((a,b)=>a-b),[visible])
 const trend=useMemo(()=>{
  const buckets=new Map<string,number>()
  for(const row of query.data?.refunds?.rows||[])buckets.set(row.month,(buckets.get(row.month)||0)+(Number(row.amount)||0))
  return [...buckets.entries()].sort((a,b)=>a[0].localeCompare(b[0])).map(([label,amount])=>({label,amount}))
 },[query.data])
 const audit=query.data?.refunds?.audit
 const auditRows=audit?.rows||[]
 const matches=(row:AuditRow,value:string)=>{
  const resolved=!!row.review?.resolved
  if(value==='all')return true
  if(value==='resolved')return resolved
  if(resolved)return false
  if(value==='pending')return true
  if(value==='over')return !!row.overRefund
  if(value==='missing')return !row.overRefund
  return true
 }
 const statusFilters=[['pending','待处理'],['over','超退'],['missing','资料待核对'],['resolved','已处理'],['all','全部']] as const
 const keyword=auditSearch.trim().toLowerCase()
 const filtered=auditRows.filter(row=>matches(row,status)&&(!keyword||`${row.phone||''} ${row.product}`.toLowerCase().includes(keyword)))
 const pageSize=50,pages=Math.max(1,Math.ceil(filtered.length/pageSize)),current=Math.min(page,pages)
 const pageRows=filtered.slice((current-1)*pageSize,current*pageSize)
 if(query.isPending)return <Card><p>正在读取退费核对…</p></Card>
 if(query.isError)return <Card><p role="alert">{query.error.message}</p></Card>
 if(shanxi.length===0)return <Card><p role="alert">暂无山西产品原办理数据，请先导入山西产品办理明细。</p></Card>
 return <div className="rights-overview">
  <div className="rights-navigation"><nav className="tabs" aria-label="权益产品视图">
   {tabs.map(item=><Link key={item.value} to="/rights" search={{...search,tab:item.value}} aria-current={item.value==='refund2'?'page':undefined}>{item.label}</Link>)}
  </nav></div>
  <h2 className="section-title">趋势</h2>
  <Card>
   <div className="section-heading"><div><h2>退费登记金额趋势</h2><p>按退费登记月份汇总 · 单位为元</p></div></div>
   {trend.length===0?<p className="empty-row">暂无退费登记数据</p>:
    <div className="trend-chart-wrap"><ResponsiveContainer width="100%" height={310}>
     <LineChart data={trend} margin={{top:12,right:16,bottom:4,left:4}}>
      <CartesianGrid stroke="var(--line)" vertical={false}/>
      <XAxis dataKey="label" tick={{fontSize:12,fill:'var(--muted)'}} tickLine={false} axisLine={{stroke:'var(--line)'}}/>
      <YAxis tick={{fontSize:12,fill:'var(--muted)'}} tickLine={false} axisLine={false}/>
      <Tooltip/>
      <Line type="monotone" dataKey="amount" name="退费登记金额" stroke="var(--brand)" strokeWidth={2} dot={{r:2}}/>
     </LineChart>
    </ResponsiveContainer></div>}
  </Card>
  <h2 className="section-title">明细</h2>
  <Card>
   <div className="section-heading"><div><h2>山西产品退费情况</h2><p>退费数据截至 {query.data?.refunds?.asOfMonth||'—'}；M1＝办理当月，各月退费率均除以原办理量，单元格下方为预测退费率。</p></div>
    <div className="filters">
     <label>办理月份<select aria-label="办理月份" value={month} onChange={event=>setMonth(event.target.value)}><option value="">全部月份</option>{months.map(item=><option key={item} value={item}>{item}</option>)}</select></label>
     <label>产品筛选<select aria-label="产品筛选" value={product} onChange={event=>setProduct(event.target.value)}><option value="">全部产品</option>{products.map(name=><option key={name} value={name}>{name}</option>)}</select></label>
    </div></div>
   <div className="table-scroll"><table>
    <thead><tr><th>产品名称</th><th>办理月份</th><th className="numeric">原办理量</th>{stageSeqs.map(value=><th key={value} className="numeric">M{value}</th>)}<th className="numeric">累计退费率</th><th className="numeric">累计退费金额</th><th className="numeric">预测退费金额</th></tr></thead>
    <tbody>{visible.map(row=>{
     const key=row.product+row.cohortMonth
     const stages=new Map((row.refundStages||[]).map(stage=>[seq(stage.stage),stage]))
     const isOpen=expanded===key
     const colspan=6+stageSeqs.length
     return [
      <tr key={key}>
       <td><button type="button" className="stage-cell" onClick={()=>setExpanded(current=>current===key?'':key)} aria-expanded={isOpen} title="点击展开分渠道与分月明细">{String(row.product||'').trim()}</button></td>
       <td>{row.cohortMonth}</td>
       <td className="numeric">{num(row.bookingCount,true)}</td>
       {stageSeqs.map(value=>{
        const stage=stages.get(value)
        const plan=forecastRate(forecast.data,row.product,value)
        return <td key={value} className="numeric">{stage?<>{pct(stage.refundRate)}{plan!=null?<><br/><small className={stage.refundRate!=null&&stage.refundRate*100>plan?'profit-negative':'muted'}>预测 {plan.toFixed(2)}%</small></>:null}</>:<span className="empty-value">—</span>}</td>
       })}
       <td className="numeric">{pct(row.refundRate)}</td>
       <td className="numeric">{money(row.refundAmount)}</td>
       <td className="numeric">{money(forecastAmount(forecast.data,row))}</td>
      </tr>,
      isOpen?<tr key={key+'-detail'} className="refund-detail-row"><td colSpan={colspan}><div className="refund-stage-panel">
       <section className="refund-detail-section"><div className="refund-detail-heading"><strong>各渠道退费明细</strong><span>办理量按手机号去重；退费率按登记笔数计算。号码数单列，追加登记仍全部计入</span></div>
        <div className="table-scroll"><table><thead><tr><th>渠道名称</th><th className="numeric">原办理量</th><th className="numeric">累计退费笔数</th><th className="numeric">累计退费率</th><th className="numeric">累计退费金额</th><th>状态</th></tr></thead>
         <tbody>{(row.refundChannels||[]).length===0?<tr><td colSpan={6}>原办理数据中暂无可匹配的渠道信息</td></tr>:(row.refundChannels||[]).map((channel,index)=><tr key={index}>
          <td>{channel.channel||'未填写渠道'}</td><td className="numeric">{num(channel.bookingCount,true)}</td><td className="numeric">{num(channel.refundCount,true)}</td>
          <td className="numeric">{pct(channel.refundRate)}</td><td className="numeric">{money(channel.refundAmount)}</td>
          <td>{(channel.issues||[]).length>0?<span className="warning-badge">⚠ 待核对</span>:<span className="stage-status">已统计</span>}</td></tr>)}</tbody></table></div></section>
       <section className="refund-detail-section"><div className="refund-detail-heading"><strong>M1–M12 分月退费明细</strong><span>M1＝办理当月，M2＝办理次月，各月均除以原办理量</span></div>
        <div className="table-scroll"><table><thead><tr><th>月龄</th><th>退费月份</th><th className="numeric">当月退费笔数</th><th className="numeric">当月退费率</th><th className="numeric">当月退费金额</th><th className="numeric">累计退费率</th><th>状态</th></tr></thead>
         <tbody>{(row.refundStages||[]).map(stage=>{const pending=stage.status==='not_due';return <tr key={stage.stage}>
          <td><strong>{stage.stage}</strong></td><td>{stage.refundMonth||'—'}</td>
          <td className="numeric">{pending?'—':<>{num(stage.refundCount,true)} 笔{stage.refundPhoneCount!=null?<small className="muted">涉及 {num(stage.refundPhoneCount,true)} 个号码 · 追加登记 {num(stage.supplementRegistrationCount||0,true)} 笔</small>:null}</>}</td>
          <td className="numeric">{pending?'—':pct(stage.refundRate)}</td><td className="numeric">{pending?'—':money(stage.refundAmount)}</td>
          <td className="numeric">{pending?'—':pct(stage.cumulativeRefundRate)}</td>
          <td>{pending?<span className="stage-status pending">未到期</span>:(stage.issues||[]).length>0?<span className="warning-badge">⚠ {(stage.issues||[]).join('；')}</span>:<span className="stage-status">已统计</span>}</td></tr>})}</tbody></table></div></section>
      </div></td></tr>:null,
     ]
    })}</tbody></table></div>
   {visible.length===0?<p className="empty-row">所选筛选条件下没有批次</p>:null}
  </Card>
  {audit?<Card>
   <div className="refund-audit-controls refund-status-filters" role="group" aria-label="核对状态">
    {statusFilters.map(([value,label])=><button key={value} type="button" className="refund-status-filter" aria-pressed={status===value} onClick={()=>{setStatus(value);setPage(1)}}>{label} <span>{num(auditRows.filter(row=>matches(row,value)).length,false)}</span></button>)}
   </div>
   <div className="refund-audit-controls"><input aria-label="搜索退费核对号码或产品" placeholder="搜索手机号或产品" value={auditSearch} onChange={event=>{setAuditSearch(event.target.value);setPage(1)}}/></div>
   <div className="table-scroll"><table><thead><tr><th>产品 / 手机号</th><th>原办理月 / 日期</th><th>最后退费月 / 登记条数</th><th className="numeric">已退累计（元）</th><th className="numeric">可退累计（元）</th><th className="numeric">超退金额（元）</th><th>核对状态</th><th>操作</th></tr></thead>
    <tbody>{pageRows.length===0?<tr><td colSpan={8}>{audit.checkedGroups?'当前筛选下没有记录':'导入退费明细后自动核对，原办理明细需先上传'}</td></tr>:pageRows.map(row=>{
     const current=Number(row.excessAmount||0)
     return <tr key={row.auditKey} className={'refund-audit-row'+(row.overRefund?' refund-audit-over':' refund-audit-pending')}>
      <td><div className="refund-audit-identity"><span className="refund-audit-product">{row.product}</span><span className="refund-audit-phone">{row.phone||'号码无效'}</span></div></td>
      <td>{row.cohortMonth||'待核对'}<br/><small>{(row.bookingDates||[]).join('、')||'未填写'}</small></td>
      <td>{row.refundMonth||'待核对'}<br/><small>共 {num(row.registrationCount,false)} 条登记（含补退）</small></td>
      <td className="numeric">{Number(row.totalAmount).toFixed(2)}</td>
      <td className="numeric">{row.allowance==null?'待核对':Number(row.allowance).toFixed(2)}</td>
      <td className="numeric refund-excess">{row.allowance==null?'—':current>0?'+'+current.toFixed(2):'—'}</td>
      <td>{row.review?.resolved?'已处理':row.overRefund?'超退':'待处理'}{(row.issues||[]).length>0?<><br/><small>{(row.issues||[]).join('；')}</small></>:null}
       {(row.evidence||[]).length>0?<details className="refund-evidence"><summary>查看核对依据</summary><div>{(row.evidence||[]).map((item,index)=><div className="refund-evidence-record" key={index}><dl>
        <dt>登记来源</dt><dd>{item.fileName||'来源未提供'}{item.recordNumber?` · 第 ${num(item.recordNumber,false)} 条数据记录`:''}</dd>
        <dt>登记原办理日期</dt><dd>{item.originalDate||'空值'}</dd><dt>登记退费日期</dt><dd>{item.refundDate||'空值'}</dd>
        <dt>登记退费金额</dt><dd>{item.refundAmount||'空值'}</dd></dl></div>)}</div></details>:null}
      </td>
      <td><button type="button" className="refund-process-btn" onClick={()=>{setReview(row);setNote('')}}>{row.review?.resolved?'撤销处理':'处理'}</button><details><summary>逐月核对</summary><table><thead><tr><th>退费月</th><th>登记条数</th><th>本月退费</th><th>已退累计</th><th>可退累计</th><th>超退</th></tr></thead>
       <tbody>{(row.months||[]).map(item=><tr key={item.month}><td>{item.month}</td><td className="numeric">{num(item.registrationCount,false)}</td><td className="numeric">{item.refundAmount??'—'}</td><td className="numeric">{item.cumulativeAmount??'—'}</td><td className="numeric">{item.allowance??'待核对'}</td><td className="numeric">{item.excessAmount??'—'}</td></tr>)}</tbody></table></details></td>
     </tr>})}</tbody></table></div>
   <div className="refund-audit-controls">
    <button type="button" disabled={current===1} onClick={()=>setPage(current-1)}>上一页</button>
    <span>第 {current} / {pages} 页 · {num(filtered.length,false)} 组记录 · 每页50组</span>
    <button type="button" disabled={current===pages} onClick={()=>setPage(current+1)}>下一页</button>
   </div>
   <p className="kpi-note" style={{padding:'0 20px 16px'}}>{audit.definition}</p>
   <dialog className="manual-dialog" ref={reviewRef} onClose={closeReview} onCancel={closeReview}>
    <h3>{review?.review?.resolved?'撤销核对处理':'处理待核对记录'}</h3>
    <p>{review?.product} · {review?.phone||'号码无效'}</p>
    <p>仅更新核对状态，不更改退费金额或匹配结果。明细变化后需要重新核对。</p>
    <form onSubmit={event=>{event.preventDefault();void submitReview()}}>
     <label>核对备注<textarea required maxLength={1000} rows={4} value={note} onChange={event=>setNote(event.target.value)} placeholder="填写核实依据或撤销原因"/></label>
     <p className="review-error" style={{color:'var(--danger-strong)'}}>{error}</p>
     <div className="manual-actions">
      <button type="button" onClick={closeReview}>取消</button>
      <button type="submit" disabled={busy}>{review?.review?.resolved?'撤销处理':'确认已核实'}</button>
     </div>
    </form>
   </dialog>
  </Card>:null}
 </div>
}
