import {useMemo,useState} from 'react'
import {Link} from '@tanstack/react-router'
import {useQuery} from '@tanstack/react-query'
import {request,num,money} from './api'
import {Card} from './components/ui'
import {usePeriod} from './period'

type Stage={stage:string,refundMonth?:string|null,refundCount?:number|null,refundRate?:number|null,refundAmount?:number|null,cumulativeRefundRate?:number|null,status?:string,refundPhoneCount?:number|null,supplementRegistrationCount?:number|null,issues?:string[]}
type Channel={channel?:string,bookingCount?:number|null,refundCount?:number|null,refundRate?:number|null,refundAmount?:number|null,issues?:string[]}
type Row={product:string,cohortMonth:string,bookingCount:number|null,refundCount:number|null,refundAmount:number|null,refundRate:number|null,refundForecastAmount?:number|null,refundStages?:Stage[]|null,refundChannels?:Channel[]|null,refundAsOf?:string|null}
type Payload={cohortOverview?:{rows?:Row[]},refunds?:{asOfMonth?:string}}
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
 const stageSeqs=useMemo(()=>Array.from(new Set(shanxi.flatMap(row=>(row.refundStages||[]).map(stage=>seq(stage.stage))))).filter(v=>v>0).sort((a,b)=>a-b),[shanxi])
 if(query.isPending)return <Card><p>正在读取退费核对…</p></Card>
 if(query.isError)return <Card><p role="alert">{query.error.message}</p></Card>
 if(shanxi.length===0)return <Card><p role="alert">暂无山西产品原办理数据，请先导入山西产品办理明细。</p></Card>
 return <div className="rights-overview">
  <div className="rights-navigation"><nav className="tabs" aria-label="权益产品视图">
   {tabs.map(item=><Link key={item.value} to="/rights" search={{...search,tab:item.value}} aria-current={item.value==='refund2'?'page':undefined}>{item.label}</Link>)}
  </nav></div>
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
 </div>
}
