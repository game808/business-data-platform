import {useMemo,useState} from 'react'
import {useQuery} from '@tanstack/react-query'
import {request,money,num} from './api'
import {Card} from './components/ui'

type CohortRow={product:string,cohortMonth:string,bookingCount:number|null,retainedCount:number|null,retentionMonth:string|null,retentionRate:number|null,refundCount:number|null,refundAmount:number|null,refundRate:number|null,supplementRegistrationCount?:number|null,issues?:string[]}
type RightsPayload={cohortOverview?:{definition?:string,rows?:CohortRow[]},refunds?:{asOfMonth?:string},retention?:{definition?:string}}

const percent=(value:number|null|undefined)=>value==null?'—':(value*100).toFixed(2)+'%'

/** 权益概览：按产品与办理批次看办理量、留存、退费与退费率。 */
export default function RightsOverview(){
 const [product,setProduct]=useState('')
 const query=useQuery({queryKey:['rights-overview',new Date().getFullYear()],queryFn:async({signal})=>{const payload=await request<{dashboards?:Record<string,RightsPayload>}>('/api/fixed-dashboards?businessType=rights_product&year='+new Date().getFullYear(),signal);return payload.dashboards?.rights_product||{}}})
 const rows=query.data?.cohortOverview?.rows||[]
 const products=useMemo(()=>Array.from(new Set(rows.map(row=>row.product))).sort(),[rows])
 const months=Array.from(new Set(rows.map(row=>row.cohortMonth))).sort().reverse()
 const [month,setMonth]=useState('')
 const activeMonth=month||months[0]||''
 const visible=rows.filter(row=>(!product||row.product===product)&&(!activeMonth||row.cohortMonth===activeMonth)).sort((a,b)=>a.product.localeCompare(b.product,'zh-CN'))
 const totals=visible.reduce((sum,row)=>({booking:sum.booking+(row.bookingCount||0),refund:sum.refund+(row.refundAmount||0),retained:sum.retained+(row.retainedCount||0)}),{booking:0,refund:0,retained:0})
 if(query.isPending)return <Card><p>正在读取权益概览…</p></Card>
 if(query.isError)return <Card><p role="alert">{query.error.message}</p></Card>
 return <>
  <Card>
   <div className="section-heading"><div><h2>{activeMonth} 办理批次概览</h2><p>按所选办理月份看各产品办理量与次月留存；留存量与留存率取自次月观测，未上传次月留存的批次显示「—」。</p></div>
    <div className="filters">
     <label>办理月份<select aria-label="办理月份" value={activeMonth} onChange={event=>setMonth(event.target.value)}>{months.map(item=><option key={item} value={item}>{item}</option>)}</select></label>
     <label>产品<select aria-label="产品" value={product} onChange={event=>setProduct(event.target.value)}><option value="">全部产品</option>{products.map(name=><option key={name} value={name}>{name}</option>)}</select></label>
    </div></div>
   <div className="finance-kpis" aria-label="权益概览汇总">
    <div className="finance-kpi"><span>办理量合计</span><strong>{num(totals.booking,true)}</strong></div>
    <div className="finance-kpi"><span>次月留存量合计</span><strong>{num(totals.retained,true)}</strong></div>
    <div className="finance-kpi"><span>退费金额合计</span><strong>{money(totals.refund)}</strong></div>
   </div>
   {visible.length===0?<p className="empty-row">所选范围暂无批次数据</p>:
    <div className="table-scroll"><table><thead><tr><th>产品</th><th>办理批次</th><th className="numeric">办理量</th><th className="numeric">次月留存量</th><th className="numeric">次月留存率</th></tr></thead>
    <tbody>{visible.map(row=><tr key={row.product+row.cohortMonth}>
     <td>{row.product}</td><td>{row.cohortMonth}</td>
     <td className="numeric">{num(row.bookingCount,true)}</td>
     <td className="numeric">{num(row.retainedCount,true)}</td>
     <td className="numeric">{percent(row.retentionRate)}</td>
    </tr>)}</tbody></table></div>}
  </Card>
 </>
}
