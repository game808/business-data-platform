import {Fragment,useState} from 'react'
import {useQuery,useQueryClient} from '@tanstack/react-query'
import {FileDown} from 'lucide-react'
import {useRouterState} from '@tanstack/react-router'
import {request,money} from './api'
import {useFinanceMonth} from './period'
import {financeTab,isReactFinance} from './finance-routes'
import {Card,Button} from './components/ui'

type UpstreamDetail={product:string,quantity:number|null,price:string|null,income:string|null,refundDeduction:string,penaltyDeduction:string,net:string|null,received:string,outstanding:string|null}
type UpstreamStatement={month:string,end:string,issuer:string,details:UpstreamDetail[],totalNet:string,totalReceived:string,totalOutstanding:string}
type StatementRow={month:string,channel:string,company:string,automatic:boolean,total:string,pending:number,items:number}
type StatementList={months:string[],rows:StatementRow[]}

const amount=(value:string|null|undefined)=>value==null?'—':money(Number(value))

function exportHref(path:string,params:Record<string,string>){
 return path+'?'+new URLSearchParams(params).toString()
}

/** 上游应收：按产品列净应收、退费扣款、扣罚与已回款。 */
function UpstreamPanel({month}:{month:string}){
 const query=useQuery({queryKey:['finance-upstream',month],queryFn:({signal})=>request<UpstreamStatement>('/api/settlement/upstream-statement?month='+month,signal)})
 if(query.isPending)return <p>正在读取上游对账单…</p>
 if(query.isError)return <p role="alert">{query.error.message}</p>
 const data=query.data
 return <>
  <div className="finance-kpis" aria-label="上游应收汇总">{[['应收合计',amount(data.totalNet)],['已回款',amount(data.totalReceived)],['未回款',amount(data.totalOutstanding)]].map(([label,value])=><div key={label} className="finance-kpi"><span>{label}</span><strong>{value}</strong></div>)}</div>
  <Card>
   <div className="section-heading"><div><h2>{data.month} 上游应收对账单</h2><p>{data.issuer} · 结算截止 {data.end}</p></div>
    <Button variant="outline" onClick={()=>{window.location.href=exportHref('/api/settlement/upstream-statement-export',{month})}}><FileDown size={15}/>导出对账单</Button></div>
   <div className="table-scroll"><table><thead><tr><th>产品</th><th className="numeric">计费量</th><th className="numeric">单价（元）</th><th className="numeric">应收（元）</th><th className="numeric">退费扣款</th><th className="numeric">扣罚</th><th className="numeric">净应收</th><th className="numeric">已回款</th><th className="numeric">未回款</th></tr></thead>
    <tbody>{data.details.map((row,index)=><tr key={row.product+index}><td>{row.product}</td><td className="numeric">{row.quantity??'—'}</td><td className="numeric">{row.price??'—'}</td><td className="numeric">{amount(row.income)}</td><td className="numeric">{amount(row.refundDeduction)}</td><td className="numeric">{amount(row.penaltyDeduction)}</td><td className="numeric">{amount(row.net)}</td><td className="numeric">{amount(row.received)}</td><td className="numeric">{amount(row.outstanding)}</td></tr>)}</tbody></table></div>
  </Card>
 </>
}

/** 对账单：按渠道列出本月应付、公司全称与待定价项。 */
function StatementsPanel({month}:{month:string}){
 const query=useQuery({queryKey:['finance-statements',month],queryFn:({signal})=>request<StatementList>('/api/settlement/statements?month='+month,signal)})
 if(query.isPending)return <p>正在读取对账单…</p>
 if(query.isError)return <p role="alert">{query.error.message}</p>
 const rows=query.data.rows.filter(row=>row.month===month||!row.month)
 const total=rows.reduce((sum,row)=>sum+Number(row.total||0),0)
 return <Card>
  <div className="section-heading"><div><h2>{month} 下游对账单</h2><p>共 {rows.length} 个渠道 · 合计 {money(total)} 元；未填公司全称的渠道无法出单</p></div></div>
  {rows.length===0?<p className="empty-row">本月还没有渠道费用，先在「下游应付」里录入或按价格重算。</p>:
   <div className="table-scroll"><table><thead><tr><th>渠道</th><th>公司全称</th><th className="numeric">应付（元）</th><th className="numeric">明细项</th><th>状态</th><th>操作</th></tr></thead>
    <tbody>{rows.map(row=><tr key={row.month+row.channel}><td>{row.channel}</td><td>{row.company||<span className="muted">未填写</span>}</td><td className="numeric">{amount(row.total)}</td><td className="numeric">{row.items}</td><td>{row.pending?<span className="warning">待定价</span>:row.company?'可出单':'缺公司全称'}</td><td><Button variant="ghost" disabled={!row.company||row.pending>0} onClick={()=>{window.location.href=exportHref('/api/settlement/statement-export',{month,channel:row.channel})}}>导出</Button></td></tr>)}</tbody></table></div>}
 </Card>
}


type PreviewMonth={month:string,income:string|null,cost:string,refund:string|null,penalty:string|null,promotion:string|null,crack:string|null,otherCost:string|null,accountCost:string|null,unlockCost:string|null,seatCost:string|null,trafficCost:string|null,profit:string|null,margin:string|null}
type PreviewProduct={product:string,income:string|null,cost:string,profit:string|null,margin:string|null,months:PreviewMonth[]}
type PreviewData={months:string[],products:PreviewProduct[],totals:{income:string,cost:string,profit:string,margin:string|null}}

const PREVIEW_COSTS:[keyof PreviewMonth,string][]=[['promotion','推广费'],['crack','破解费'],['refund','退费'],['penalty','扣罚'],['accountCost','工号成本'],['unlockCost','破解成本'],['seatCost','坐席成本'],['trafficCost','流量包成本']]
const percent=(value:string|null|undefined)=>value==null?'—':(Number(value)*100).toFixed(1)+'%'

/** 结算预览：按产品汇总已保存月份的收入、成本结构、利润与利润率。 */
function PreviewPanel(){
 const query=useQuery({queryKey:['finance-preview'],queryFn:({signal})=>request<PreviewData>('/api/settlement/preview',signal)})
 const [expanded,setExpanded]=useState<Record<string,boolean>>({})
 if(query.isPending)return <p>正在读取结算预览…</p>
 if(query.isError)return <p role="alert">{query.error.message}</p>
 const data=query.data
 if(!data.products.length)return <p className="empty-row">暂无已保存的结算数据，请先在「下游应付」里保存各月核算。</p>
 const activeCosts=PREVIEW_COSTS.filter(([key])=>data.products.some(product=>product.months.some(month=>Number(month[key]||0)!==0)))
 return <>
  <div className="finance-kpis" aria-label="结算预览汇总">{[['总收入',amount(data.totals.income)],['总成本',amount(data.totals.cost)],['总利润',amount(data.totals.profit)],['总利润率',percent(data.totals.margin)]].map(([label,value])=><div key={label} className="finance-kpi"><span>{label}</span><strong>{value}</strong></div>)}</div>
  <Card>
   <div className="section-heading"><div><h2>各产品结算预览</h2><p>共 {data.products.length} 个产品 · 覆盖 {data.months.length} 个月；点开可看每月成本结构</p></div></div>
   <div className="table-scroll"><table><thead><tr><th>产品</th><th className="numeric">总收入（元）</th><th className="numeric">总成本</th><th className="numeric">总利润</th><th className="numeric">利润率</th><th className="numeric">月份数</th><th>明细</th></tr></thead>
    <tbody>{data.products.map(product=><Fragment key={product.product}>
     <tr><td>{product.product}</td><td className="numeric">{amount(product.income)}</td><td className="numeric">{amount(product.cost)}</td><td className={'numeric '+(Number(product.profit)<0?'profit-negative':'')}>{amount(product.profit)}</td><td className="numeric">{percent(product.margin)}</td><td className="numeric">{product.months.length}</td>
      <td><Button variant="ghost" aria-expanded={!!expanded[product.product]} onClick={()=>setExpanded(old=>({...old,[product.product]:!old[product.product]}))}>{expanded[product.product]?'收起':'展开'}</Button></td></tr>
     {expanded[product.product]&&<tr><td colSpan={7}><div className="table-scroll"><table><thead><tr><th>月份</th><th className="numeric">收入</th>{activeCosts.map(([,label])=><th key={label} className="numeric">{label}</th>)}<th className="numeric">成本</th><th className="numeric">利润</th><th className="numeric">利润率</th></tr></thead>
      <tbody>{product.months.map(month=><tr key={month.month}><td>{month.month}</td><td className="numeric">{amount(month.income)}</td>{activeCosts.map(([key])=><td key={key} className="numeric">{amount(month[key])}</td>)}<td className="numeric">{amount(month.cost)}</td><td className={'numeric '+(Number(month.profit)<0?'profit-negative':'')}>{amount(month.profit)}</td><td className="numeric">{percent(month.margin)}</td></tr>)}</tbody></table></div></td></tr>}
    </Fragment>)}</tbody></table></div>
  </Card>
 </>
}


type CostRow={id:string,autoGenerated:boolean,product:string,channel:string,label:string,mode:'unit'|'fixed'|'other',amount:string|null,quantity:number|null,sourceQuantity:number|null,priceSegments?:{start:string,end:string,price:string,quantity:number}[],note:string,penaltyDeduction?:string,staleChannel?:boolean}
type LedgerData={products:Record<string,unknown>[],costs:CostRow[],events:Record<string,unknown>[],penalties?:Record<string,unknown>[],workflowStatus?:string,confirmedAt?:string|null}
type Ledger={version:number,months:string[],updatedAt:string|null,data:LedgerData}

const costValue=(row:CostRow)=>{
 const amount=Number(row.amount||0),penalty=Number(row.penaltyDeduction||0)
 return row.mode==='unit'?(amount*(row.quantity??0))-penalty:amount-penalty
}
const quantityOf=(row:CostRow)=>row.quantity??row.sourceQuantity

/** 下游应付：按渠道分组的费用表，可改金额/笔数/备注、增删费用行并保存核算。 */
function DownstreamPanel({month}:{month:string}){
 const client=useQueryClient()
 const [draft,setDraft]=useState<CostRow[]|null>(null)
 const [busy,setBusy]=useState(false)
 const [notice,setNotice]=useState('')
 const ledger=useQuery({queryKey:['finance-ledger',month],queryFn:({signal})=>request<Ledger>('/api/settlement?month='+month,signal)})
 const costs=draft??ledger.data?.data.costs??[]
 const dirty=draft!==null
 const groups:Record<string,CostRow[]>={}
 for(const row of costs){const key=row.channel||'未指定渠道';(groups[key]??=[]).push(row)}
 const total=costs.reduce((sum,row)=>sum+Math.max(0,costValue(row)),0)
 function update(id:string,patch:Partial<CostRow>){setDraft(current=>(current??costs).map(row=>row.id===id?{...row,...patch}:row))}
 function remove(id:string){setDraft((draft??costs).filter(row=>row.id!==id))}
 function add(){setDraft([...(draft??costs),{id:'new-'+Date.now(),autoGenerated:false,product:'',channel:'',label:'推广费',mode:'fixed',amount:'0.00',quantity:null,sourceQuantity:null,priceSegments:[],note:''}])}
 async function save(action:'draft'|'confirm'){
  if(!ledger.data)return
  setBusy(true);setNotice('')
  try{
   const data={...ledger.data.data,costs:(draft??costs).map(row=>({...row,id:row.id.startsWith('new-')?undefined:row.id}))}
   const saved=await request<Ledger>('/api/settlement',undefined,{month,version:ledger.data.version,action,data})
   setDraft(null);setNotice(action==='confirm'?'已确认本月核算':'草稿已保存');client.setQueryData(['finance-ledger',month],saved)
  }catch(error){setNotice((error as Error).message)}finally{setBusy(false)}
 }
 async function reprice(){
  setBusy(true);setNotice('')
  try{
   const refreshed=await request<Ledger>('/api/settlement?month='+month+'&reprice=1')
   setDraft(null);setNotice('已按价格规则重新核算，请核对后保存');client.setQueryData(['finance-ledger',month],refreshed)
  }catch(error){setNotice((error as Error).message)}finally{setBusy(false)}
 }
 if(ledger.isPending)return <p>正在读取本月费用…</p>
 if(ledger.isError)return <p role="alert">{ledger.error.message}</p>
 const workflow=ledger.data?.data.workflowStatus==='confirmed'?'已确认核算':'草稿'
 return <>
  <div className="finance-kpis" aria-label="下游应付汇总">
   <div className="finance-kpi"><span>本月应付（元）</span><strong>{money(total)}</strong></div>
   <div className="finance-kpi"><span>费用行</span><strong>{costs.length}</strong></div>
   <div className="finance-kpi"><span>核算状态</span><strong>{workflow}</strong></div>
  </div>
  <Card>
   <div className="section-heading"><div><h2>{month} 下游应付</h2><p>按办理日期分段计费；改动后需要保存草稿或确认核算{dirty?'（当前有未保存修改）':''}</p></div>
    <div className="filters">
     <Button variant="outline" disabled={busy} onClick={()=>void reprice()}>按价格规则重新核算</Button>
     <Button variant="outline" disabled={busy||!dirty} onClick={()=>void save('draft')}>保存草稿</Button>
     <Button disabled={busy||!costs.length} onClick={()=>void save('confirm')}>确认本月核算</Button>
     <Button variant="ghost" disabled={busy} onClick={add}>新增费用行</Button>
    </div></div>
   {notice&&<p className={notice.includes('失败')||notice.includes('请')?'form-error':'operation-notice'} role="status">{notice}</p>}
   {Object.keys(groups).length===0?<p className="empty-row">本月还没有渠道费用；点「按价格规则重新核算」按办理数据生成，或手动新增。</p>:
    Object.entries(groups).sort(([a],[b])=>a.localeCompare(b,'zh-CN')).map(([channel,rows])=>
     <details className="face-group" key={channel} open>
      <summary><strong>{channel}</strong><span>{rows.length} 项费用 · 应付 {money(rows.reduce((sum,row)=>sum+Math.max(0,costValue(row)),0))} 元</span></summary>
      <div className="table-scroll"><table><thead><tr><th>费用名称</th><th>产品</th><th>计费方式</th><th className="numeric">单价 / 固定金额</th><th className="numeric">计费笔数</th><th className="numeric">费用总额</th><th>备注</th><th>操作</th></tr></thead>
       <tbody>{rows.map(row=><tr key={row.id} className={row.staleChannel?'is-stale':undefined}>
        <td><input aria-label="费用名称" value={row.label} onChange={event=>update(row.id,{label:event.target.value})} size={8}/></td>
        <td><input aria-label="产品" value={row.product} onChange={event=>update(row.id,{product:event.target.value})} size={12}/></td>
        <td><select aria-label="计费方式" value={row.mode} onChange={event=>update(row.id,{mode:event.target.value as CostRow['mode']})}><option value="unit">按单计费</option><option value="fixed">固定金额</option><option value="other">其他费用</option></select></td>
        <td className="numeric"><input aria-label="单价或固定金额" type="number" step="0.01" min="0" value={row.amount??''} onChange={event=>update(row.id,{amount:event.target.value||null})} size={6}/></td>
        <td className="numeric">{row.mode==='unit'?<input aria-label="计费笔数" type="number" min="0" step="1" value={row.quantity??quantityOf(row)??''} onChange={event=>update(row.id,{quantity:event.target.value===''?null:Number(event.target.value)})} size={5}/>:'—'}</td>
        <td className="numeric">{money(costValue(row))}</td>
        <td><input aria-label="备注" value={row.note??''} onChange={event=>update(row.id,{note:event.target.value})} size={14}/>{row.staleChannel&&<small className="muted"> 本月无该渠道办理数据</small>}{row.priceSegments&&row.priceSegments.length>1&&<small className="muted"> 分段计费 {row.priceSegments.length} 段</small>}</td>
        <td><Button variant="ghost" onClick={()=>remove(row.id)}>移除</Button></td>
       </tr>)}</tbody></table></div>
     </details>)}
  </Card>
 </>
}

export default function FinancePage(_props:{readOnly?:boolean}){
 const month=useFinanceMonth()
 const search=useRouterState({select:state=>state.location.search}) as {tab?:string}
 const tab=financeTab(search.tab)
 // 本月没有核算数据时，自动回退到最近一个可用的月份，避免整页空白
 const months=useQuery({queryKey:['finance-months',month],queryFn:({signal})=>request<StatementList>('/api/settlement/statements?month='+month,signal)})
 const available=months.data?.months||[]
 const effectiveMonth=available.includes(month)?month:(available[0]||month)
 if(!isReactFinance(tab))return null
 const fallback=effectiveMonth!==month
 return <>
  {fallback&&<p className="operation-notice" role="status">{month} 还没有结算数据，已显示最近月份 {effectiveMonth}。</p>}
  {tab==='downstream'?<DownstreamPanel month={effectiveMonth}/>:tab==='preview'?<PreviewPanel/>:tab==='upstream'?<UpstreamPanel month={effectiveMonth}/>:<StatementsPanel month={effectiveMonth}/>}
 </>
}
