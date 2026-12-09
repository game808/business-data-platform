import {useMemo,useState} from 'react'
import {useQuery} from '@tanstack/react-query'
import {request,money,num} from './api'
import {Card} from './components/ui'

type Stage={stage:string,refundMonth?:string|null,refundCount?:number|null,refundAmount?:number|null,refundRate?:number|null,cumulativeRefundCount?:number|null,registrationCount?:number|null}
type CohortRow={product:string,cohortMonth:string,bookingCount:number|null,refundCount:number|null,refundAmount:number|null,refundRate:number|null,refundStages?:Stage[]|null,refundAsOf?:string|null,issues?:string[]}
type AuditMonth={month:string,registrationCount:number,refundAmount:string,cumulativeAmount:string,allowance:string|null,excessAmount:string|null}
type AuditRow={phone:string|null,product:string,cohortMonth:string|null,totalAmount:string,allowance:string|null,excessAmount:string|null,maxExcessAmount:string,overRefund:boolean,issues?:string[],months?:AuditMonth[],review?:{resolved?:boolean,note?:string}|null,evidence?:{fileName?:string,recordNumber?:number,refundAmount?:string,refundDate?:string}[],auditKey?:string}
type Payload={cohortOverview?:{rows?:CohortRow[]},refunds?:{asOfMonth?:string,asOfDate?:string,definition?:string,audit?:{checkedGroups?:number,overRefundGroups?:number,pendingGroups?:number,definition?:string,rows?:AuditRow[]}}}
type Forecast={products?:Record<string,{refund?:(number|null)[]}>}

const percent=(value:number|null|undefined)=>value==null?'—':(value*100).toFixed(2)+'%'
const sequence=(stage:string)=>Number(String(stage).replace(/[^0-9]/g,''))||0

/** 退费核对：按批次看 M1–M12 实际退费率与预测退费率，并列出超退/待核对记录。 */
export default function RightsRefund(){
 const year=new Date().getFullYear()
 const [product,setProduct]=useState('')
 const [onlyOver,setOnlyOver]=useState(false)
 const [expanded,setExpanded]=useState<string>('')
 const query=useQuery({queryKey:['rights-refund',year],queryFn:async({signal})=>{const payload=await request<{dashboards?:Record<string,Payload>}>('/api/fixed-dashboards?businessType=rights_product&year='+year,signal);return payload.dashboards?.rights_product||{}}})
 const forecast=useQuery({queryKey:['rights-forecast'],queryFn:({signal})=>request<Forecast>('/api/rights-forecast',signal)})
 const rows=(query.data?.cohortOverview?.rows||[]).filter(row=>row.product.includes('山西'))
 const products=useMemo(()=>Array.from(new Set(rows.map(row=>row.product))).sort(),[rows])
 const visible=rows.filter(row=>!product||row.product===product).sort((a,b)=>b.cohortMonth.localeCompare(a.cohortMonth))
 const audit=(query.data?.refunds?.audit||{})
 const auditRows=(audit.rows||[]).filter(row=>!onlyOver||row.overRefund).sort((a,b)=>Number(b.maxExcessAmount||0)-Number(a.maxExcessAmount||0))
 if(query.isPending)return <Card><p>正在读取退费核对数据…</p></Card>
 if(query.isError)return <Card><p role="alert">{query.error.message}</p></Card>
 const stageSeqs=Array.from(new Set(visible.flatMap(row=>(row.refundStages||[]).map(stage=>sequence(stage.stage))))).filter(seq=>seq>0).sort((a,b)=>a-b)
 const predicted=(name:string,seq:number)=>{
  const series=forecast.data?.products?.[name]?.refund
  const value=series?.[seq-1]
  return value==null?null:value/100
 }
 return <>
  <Card>
   <div className="section-heading"><div><h2>退费核对</h2><p>按产品与办理批次看 M1–M12 实际退费率，并与预测退费率对比；退费数据截至 {query.data?.refunds?.asOfMonth||'—'}。</p></div>
    <div className="filters">
     <label>产品<select aria-label="产品" value={product} onChange={event=>setProduct(event.target.value)}><option value="">全部产品</option>{products.map(name=><option key={name} value={name}>{name}</option>)}</select></label>
     <label><input type="checkbox" checked={onlyOver} onChange={event=>setOnlyOver(event.target.checked)}/>只看超退</label>
    </div></div>
   <div className="finance-kpis" aria-label="退费核对汇总">
    <div className="finance-kpi"><span>退费待核对</span><strong>{num(audit.pendingGroups,true)} 组</strong></div>
    <div className="finance-kpi"><span>超退</span><strong>{num(audit.overRefundGroups,true)} 组</strong></div>
    <div className="finance-kpi"><span>已核对</span><strong>{num(audit.checkedGroups,true)} 组</strong></div>
   </div>
   <div className="table-scroll"><table><thead><tr><th>产品</th><th>办理月份</th><th className="numeric">原办理量</th>{stageSeqs.map(seq=><th key={seq} className="numeric">M{seq}</th>)}<th className="numeric">累计退费率</th><th className="numeric">累计退费金额</th></tr></thead>
    <tbody>{visible.map(row=>{
     const key=row.product+row.cohortMonth
     const stages=new Map((row.refundStages||[]).map(stage=>[sequence(stage.stage),stage]))
     const cumulative=row.refundRate??(row.bookingCount?((row.refundCount||0)/row.bookingCount):null)
     return <tr key={key} onClick={()=>setExpanded(current=>current===key?'':key)} className={expanded===key?'is-active':undefined}>
      <td>{row.product}</td><td>{row.cohortMonth}</td><td className="numeric">{num(row.bookingCount,true)}</td>
      {stageSeqs.map(seq=>{
       const stage=stages.get(seq)
       const actual=stage?.refundRate??(stage?.refundCount!=null&&row.bookingCount?stage.refundCount/row.bookingCount:null)
       const plan=predicted(row.product,seq)
       return <td key={seq} className="numeric">{percent(actual)}{plan!=null&&<><br/><small className={actual!=null&&actual>plan?'profit-negative':'muted'}>预测 {percent(plan)}</small></>}</td>
      })}
      <td className="numeric">{percent(cumulative)}</td><td className="numeric">{money(row.refundAmount)}</td>
     </tr>
    })}</tbody></table></div>
   <p className="muted">点击任意批次行可展开或收起该批次的分月明细分表（见下方）。</p>
  </Card>
  {expanded&&(()=>{
   const row=visible.find(item=>item.product+item.cohortMonth===expanded)
   if(!row)return null
   const stages=[...(row.refundStages||[])].sort((a,b)=>sequence(a.stage)-sequence(b.stage))
   return <Card><div className="section-heading"><div><h2>{row.product} · {row.cohortMonth} 分月退费明细</h2><p>M1＝办理当月，各月退费率均除以原办理量 {num(row.bookingCount,true)}</p></div></div>
    <div className="table-scroll"><table><thead><tr><th>月龄</th><th>退费月份</th><th className="numeric">当月退费笔数</th><th className="numeric">当月退费率</th><th className="numeric">当月退费金额（元）</th><th className="numeric">累计笔数</th></tr></thead>
     <tbody>{stages.map(stage=><tr key={stage.stage}><td>{stage.stage}</td><td>{stage.refundMonth||'—'}</td><td className="numeric">{num(stage.refundCount,true)}</td><td className="numeric">{percent(stage.refundRate??(stage.refundCount!=null&&row.bookingCount?stage.refundCount/row.bookingCount:null))}</td><td className="numeric">{money(stage.refundAmount)}</td><td className="numeric">{num(stage.cumulativeRefundCount,true)}</td></tr>)}</tbody></table></div></Card>
  })()}
  <Card>
   <div className="section-heading"><div><h2>退费核对明细（超退与待核对）</h2><p>{query.data?.refunds?.audit?.definition||'按号码、产品与办理月份核对退费额度'}</p></div></div>
   {auditRows.length===0?<p className="empty-row">没有需要核对的退费记录</p>:
    <div className="table-scroll"><table><thead><tr><th>号码</th><th>产品</th><th>办理月份</th><th className="numeric">累计退费（元）</th><th className="numeric">额度（元）</th><th className="numeric">超额（元）</th><th>状态</th><th>依据</th></tr></thead>
     <tbody>{auditRows.slice(0,50).map(row=><tr key={row.auditKey||row.phone+row.product}>
      <td>{row.phone||'—'}</td><td>{row.product}</td><td>{row.cohortMonth||'—'}</td>
      <td className="numeric">{money(Number(row.totalAmount))}</td><td className="numeric">{row.allowance??'—'}</td>
      <td className={'numeric '+(row.overRefund?'profit-negative':'')}>{money(Number(row.excessAmount||0))}</td>
      <td>{row.review?.resolved?<span className="muted">已核实</span>:row.overRefund?<span className="warning">超退</span>:<span className="muted">待核对</span>}</td>
      <td>{(row.evidence||[]).length===0?'—':<details><summary>{row.evidence!.length} 条</summary><ul>{row.evidence!.map((item,index)=><li key={index}>{item.fileName||'来源未提供'}{item.recordNumber?` · 第 ${item.recordNumber} 条`:''}{item.refundDate?` · ${item.refundDate}`:''}{item.refundAmount?` · ${item.refundAmount} 元`:''}</li>)}</ul></details>}</td>
     </tr>)}</tbody></table></div>}
   {auditRows.length>50&&<p className="muted">仅显示超额最多的 50 组，共 {auditRows.length} 组。</p>}
  </Card>
 </>
}
