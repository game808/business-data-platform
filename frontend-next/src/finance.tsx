import {useState} from 'react'
import {Link} from '@tanstack/react-router'
import {useQuery,useQueryClient} from '@tanstack/react-query'
import {money,request} from './api'
import {Button,Card,Modal} from './components/ui'
import {ErrorState,Loading} from './components/dashboard-feedback'
import {financeTab,isReactFinance,type FinanceTab} from './finance-routes'
import {useFinanceMonth,usePeriod} from './period'

type LedgerRow={month:string,status:string,version:number,pendingCosts:number,receivable:string|null,payable:string,estimatedIncome:boolean}
type Voucher={id:string,name:string,created_at:string,links:string[]}
type Overview={months:LedgerRow[],vouchers:Voucher[],attention:Record<string,number>}
type SavedVersion={version:number,status:string,savedAt:string}
type Snapshot={savedAt:string,data:{workflowStatus?:string,products:{product:string,bookingCount?:number,unitPrice:string,actualIncome?:string}[],costs:{channel?:string,product?:string,label?:string,mode:string,amount?:string,quantity?:number,sourceQuantity?:number}[]}}
const statusName:Record<string,string>={draft:'草稿',confirmed:'已确认',saved:'历史已保存'}
const status=(value?:string)=>statusName[value||'']||statusName.saved
const amount=(value:string|null)=>value===null?'待核对':money(Number(value))

export default function FinancePage({readOnly}:{readOnly:boolean}){
 const search=usePeriod(),tab=financeTab(search.tab),month=useFinanceMonth()
 if(!isReactFinance(tab))return null
 if(tab==='versions')return <Versions month={month}/>
 return <OverviewPage tab={tab} month={month} readOnly={readOnly}/>
}

function OverviewPage({tab,month,readOnly}:{tab:'todo'|'documents',month:string,readOnly:boolean}){
 const query=useQuery({queryKey:['finance-overview'],queryFn:({signal})=>request<Overview>('/api/finance/overview',signal)})
 if(query.isPending)return <Loading/>
 if(query.isError)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>
 return tab==='documents'?<Documents vouchers={query.data.vouchers} month={month} readOnly={readOnly}/>:<Tasks data={query.data} month={month}/>
}

function FinanceLink({tab,month,children}:{tab:FinanceTab,month:string,children:React.ReactNode}){
 return <Link to="/finance" search={{tab,year:month.slice(0,4),month}} className="button button-outline">{children}</Link>
}
const counters=[
 ['pendingCosts','待完善费用','downstream'],['draftMonths','未确认月份','downstream'],
 ['receivableMonths','有未回款月份','upstream'],['payableMonths','有未付款月份','downstream'],
 ['unlinkedVouchers','未关联凭证','documents'],
] as const
function Tasks({data,month}:{data:Overview,month:string}){
 return <Card><div className="section-heading"><div><h2>待处理事项</h2><p>待办按所有已保存月份汇总，点击月份对应的操作进入核算。</p></div><FinanceLink tab="downstream" month={month}>核对 {month} 应付</FinanceLink></div>
 <div className="finance-counts">{counters.map(([key,label,tab])=><FinanceLink key={key} tab={tab} month={month}>{label}<strong>{data.attention[key]||0}</strong></FinanceLink>)}</div>
 {data.months.length?<div className="table-scroll"><table><thead><tr><th>月份</th><th>核算状态</th><th className="numeric">待完善费用</th><th className="numeric">应收未回款（元）</th><th className="numeric">已知应付未付（元）</th><th>下一步</th></tr></thead><tbody>{data.months.map(row=>{
  const needsCosts=row.pendingCosts>0||row.status==='draft',receivable=Number(row.receivable)>0
  return <tr key={row.month} aria-current={row.month===month?'date':undefined}><td>{row.month}</td><td>{status(row.status)} V{row.version}</td><td className="numeric">{row.pendingCosts}</td><td className="numeric">{amount(row.receivable)}{row.estimatedIncome&&<><br/><small>含预估收入</small></>}</td><td className="numeric">{amount(row.payable)}{row.pendingCosts>0&&<><br/><small>待补齐费用</small></>}</td><td><FinanceLink tab={!needsCosts&&receivable?'upstream':'downstream'} month={row.month}>{row.pendingCosts?'完善费用':needsCosts?'核对并确认':receivable?'登记回款':'查看结算'}</FinanceLink></td></tr>
 })}</tbody></table></div>:<p className="empty-row">尚未保存月度核算。进入对应月份核对并保存草稿后，待办会显示在这里。</p>}</Card>
}

function Documents({vouchers,month,readOnly}:{vouchers:Voucher[],month:string,readOnly:boolean}){
 const [search,setSearch]=useState(''),[unlinked,setUnlinked]=useState(false),[busy,setBusy]=useState(false),[message,setMessage]=useState('')
 const client=useQueryClient()
 const rows=vouchers.filter(v=>(!unlinked||!v.links.length)&&[v.name,...v.links].some(value=>value.toLowerCase().includes(search.trim().toLowerCase())))
 async function upload(files:File[]){
  if(readOnly||busy||!files.length)return
  setBusy(true)
  let count=0
  try{
   for(const file of files){
    if(file.size>20*1024*1024)throw Error(file.name+' 超过 20 MB')
    setMessage('正在上传 '+file.name+'…')
    const response=await fetch('/api/settlement/voucher',{method:'POST',headers:{'X-Dashboard-Request':'1','X-Filename':encodeURIComponent(file.name),'Content-Type':'application/octet-stream'},body:file})
    if(!response.ok)throw Error((await response.json()).error||'上传失败')
    count++
   }
   setMessage(count+' 份凭证已上传。请进入对应收付款窗口关联凭证并保存记录。')
  }catch(error){setMessage('已上传 '+count+' 份。'+(error as Error).message)}
  finally{
   if(count){window.dispatchEvent(new Event('next:data-changed'));await client.invalidateQueries({queryKey:['finance-overview']})}
   setBusy(false)
  }
 }
 return <Card><div className="section-heading"><div><h2>凭证中心</h2><p>凭证上传后可关联至发票或收付款记录。</p></div><label>上传凭证<input type="file" multiple accept="application/pdf,image/png,image/jpeg" disabled={readOnly||busy} onChange={e=>{const files=Array.from(e.currentTarget.files||[]);e.currentTarget.value='';void upload(files)}}/></label></div>
 <div className="section-heading"><input aria-label="搜索凭证" placeholder="搜索文件名或关联单位" value={search} onChange={e=>setSearch(e.target.value)}/><label><input type="checkbox" checked={unlinked} onChange={e=>setUnlinked(e.target.checked)}/>仅未关联凭证</label></div>
 {message&&<p className="operation-notice" role="status">{message}</p>}
 <div className="table-scroll"><table><thead><tr><th>凭证名称</th><th>上传日期</th><th>关联单据</th><th>查看</th></tr></thead><tbody>{rows.length?rows.map(row=><tr key={row.id}><td>{row.name}</td><td>{row.created_at}</td><td>{row.links.join('；')||'未关联，待登记'}</td><td><a href={'/api/settlement/voucher?id='+encodeURIComponent(row.id)} target="_blank" rel="noopener">查看凭证</a></td></tr>):<tr><td colSpan={4}>没有符合条件的凭证。</td></tr>}</tbody></table></div>
 <div className="section-heading"><FinanceLink tab="upstream" month={month}>关联上游发票 / 回款</FinanceLink><FinanceLink tab="downstream" month={month}>关联渠道来票 / 付款</FinanceLink></div></Card>
}

function Versions({month}:{month:string}){
 const [selection,setSelection]=useState<{month:string,version:number}>()
 const query=useQuery({queryKey:['finance-history',month],queryFn:({signal})=>request<{rows:SavedVersion[]}>('/api/finance/history?month='+encodeURIComponent(month),signal)})
 return <Card><div className="section-heading"><div><h2>{month} 核算版本记录</h2><p>每次保存均保留版本。已确认的记录再修改会另存草稿，历史版本仅供查看。</p></div></div>
 {query.isPending?<Loading/>:query.isError?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data.rows.length?<div className="table-scroll"><table><thead><tr><th>版本</th><th>状态</th><th>保存时间</th><th>操作</th></tr></thead><tbody>{query.data.rows.map(row=><tr key={row.version}><td>V{row.version}</td><td>{status(row.status)}</td><td>{row.savedAt}</td><td><Button variant="outline" onClick={()=>setSelection({month,version:row.version})}>查看快照</Button></td></tr>)}</tbody></table></div>:<p className="empty-row">该月暂无保存版本。</p>}
 {selection&&<VersionModal {...selection} close={()=>setSelection(undefined)}/>}</Card>
}
function VersionModal({month,version,close}:{month:string,version:number,close:()=>void}){
 const params=new URLSearchParams({month,version:String(version)})
 const query=useQuery({queryKey:['finance-version',month,version],queryFn:({signal})=>request<Snapshot>('/api/finance/version?'+params,signal)})
 const snapshot=query.data
 return <Modal open onOpenChange={open=>{if(!open)close()}} className="trace-modal" title={month+' · V'+version} description={snapshot?status(snapshot.data.workflowStatus)+' · '+snapshot.savedAt:'只读核算快照'}>
 {query.isPending?<Loading/>:query.isError?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:snapshot&&<><h3>上游产品</h3><div className="table-scroll"><table><thead><tr><th>产品</th><th>办理量</th><th>单价</th><th>确认收入</th></tr></thead><tbody>{snapshot.data.products.map((p,i)=><tr key={i}><td>{p.product}</td><td>{p.bookingCount??'未填写'}</td><td>{p.unitPrice}</td><td>{p.actualIncome??'未确认'}</td></tr>)}</tbody></table></div><h3>下游费用</h3><div className="table-scroll"><table><thead><tr><th>渠道 / 产品</th><th>计费方式</th><th>价格 / 固定额</th><th>计费笔数</th></tr></thead><tbody>{snapshot.data.costs.map((cost,i)=><tr key={i}><td>{cost.channel||'公共'} / {cost.product||cost.label}</td><td>{cost.mode==='unit'?'按单计费':'固定费用'}</td><td>{cost.amount??'待定价'}</td><td>{cost.quantity??cost.sourceQuantity??'未填写'}</td></tr>)}</tbody></table></div></>}
 </Modal>
}
