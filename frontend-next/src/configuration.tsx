import {useEffect,useState} from 'react'
import {useQuery,useQueryClient} from '@tanstack/react-query'
import {useRouterState} from '@tanstack/react-router'
import {request} from './api'
import {configurationTab,isReactConfiguration} from './configuration-routes'
import {Button,Card} from './components/ui'

type Series={retention:(number|null)[],refund:(number|null)[],sharedFrom?:string}
type Forecast={version:number,products:Record<string,Series>,updatedAt:string|null}
type ProductOption={product:string}

const months=['M1','M2','M3','M4','M5','M6','M7','M8','M9','M10','M11','M12']
const empty=()=>Array.from({length:12},()=>null) as (number|null)[]

/** 权益产品预测：每个产品 12 个月的累计留存率与退费率，可选复用其它产品的预测。 */
function ForecastPanel(){
 const client=useQueryClient()
 const [product,setProduct]=useState('')
 const [custom,setCustom]=useState('')
 const [retention,setRetention]=useState<(number|null)[]>(empty)
 const [refund,setRefund]=useState<(number|null)[]>(empty)
 const [sharedFrom,setSharedFrom]=useState('')
 const [notice,setNotice]=useState('')
 const [busy,setBusy]=useState(false)
 const forecast=useQuery({queryKey:['rights-forecast'],queryFn:({signal})=>request<Forecast>('/api/rights-forecast',signal)})
 const products=useQuery({queryKey:['rights-products'],queryFn:({signal})=>request<ProductOption>('/api/rights-profit',signal).then((data:unknown)=>({product:Object.keys((data as {products?:Record<string,unknown>}).products||{}).sort().join('\u0000')}))})
 const names=(products.data?.product?products.data.product.split('\u0000'):[]).filter(Boolean)
 const selected=forecast.data?.products[product]
 useEffect(()=>{
  const item=forecast.data?.products[product]
  if(!item){setRetention(empty());setRefund(empty());setSharedFrom('');return}
  setRetention(item.retention?.length?item.retention:empty())
  setRefund(item.refund?.length?item.refund:empty())
  setSharedFrom(item.sharedFrom||'')
 },[product,forecast.data])
 const target=custom.trim()||product
 async function save(){
  if(!forecast.data)return
  if(!target){setNotice('请先选择或填写产品名称');return}
  setBusy(true);setNotice('')
  try{
   const next={...forecast.data.products,[target]:sharedFrom?{sharedFrom}:{retention,refund}}
   const saved=await request<Forecast>('/api/rights-forecast',undefined,{version:forecast.data.version,products:next})
   client.setQueryData(['rights-forecast'],saved)
   setProduct(target);setCustom('');setNotice(`已保存 ${target}（V${saved.version}）`)
  }catch(error){setNotice((error as Error).message)}finally{setBusy(false)}
 }
 async function clear(){
  if(!forecast.data||!target)return
  setBusy(true);setNotice('')
  try{
   const next={...forecast.data.products}
   delete next[target]
   const saved=await request<Forecast>('/api/rights-forecast',undefined,{version:forecast.data.version,products:next})
   client.setQueryData(['rights-forecast'],saved)
   setNotice(`已清除 ${target} 的预测（V${saved.version}）`)
  }catch(error){setNotice((error as Error).message)}finally{setBusy(false)}
 }
 function cell(list:(number|null)[],index:number,label:string){
  return <td key={index}><input aria-label={`${label} ${months[index]}`} type="number" min="0" max="100" step="0.01"
    value={list[index]??''} onChange={event=>{
     const value=event.target.value===''?null:Number(event.target.value)
     const setter=label==='留存率'?setRetention:setRefund
     setter(old=>old.map((item,position)=>position===index?value:item) as (number|null)[])
    }} size={5}/></td>
 }
 return <Card>
  <div className="section-heading"><div><h2>权益产品预测</h2><p>累计留存率与退费率按办理月龄填写（M1＝办理当月）；可选择一个产品复用另一个产品的预测</p></div></div>
  <div className="filters">
   <label>产品<select aria-label="产品" value={product} onChange={event=>setProduct(event.target.value)}><option value="">选择产品</option>{names.map(name=><option key={name} value={name}>{name}</option>)}</select></label>
   <label>或新增产品名<input aria-label="新增产品名" value={custom} onChange={event=>setCustom(event.target.value)} placeholder="例如：上海移动"/></label>
   <label>复用其他产品预测<select aria-label="复用其他产品预测" value={sharedFrom} onChange={event=>setSharedFrom(event.target.value)}><option value="">不使用（单独配置）</option>{Object.keys(forecast.data?.products||{}).filter(name=>!forecast.data?.products[name].sharedFrom).map(name=><option key={name} value={name}>{name}</option>)}</select></label>
  </div>
  {notice&&<p className="operation-notice" role="status">{notice}</p>}
  {sharedFrom?<p className="muted">当前复用「{sharedFrom}」的 12 个月预测，对方修改后一起生效。</p>:<>
   <div className="table-scroll"><table><thead><tr><th>月龄</th>{months.map(month=><th key={month}>{month}</th>)}</tr></thead><tbody>
    <tr><th scope="row">留存率（%）</th>{retention.map((_,index)=>cell(retention,index,'留存率'))}</tr>
    <tr><th scope="row">退费率（%）</th>{refund.map((_,index)=>cell(refund,index,'退费率'))}</tr>
   </tbody></table></div>
  </>}
  <div className="filters" style={{marginTop:12}}>
   <Button disabled={busy} onClick={()=>void save()}>保存预测</Button>
   <Button variant="outline" disabled={busy||!selected&&!custom.trim()} onClick={()=>void clear()}>清除该产品预测</Button>
   <span className="muted">当前版本 V{forecast.data?.version??0}{forecast.data?.updatedAt?` · 保存于 ${forecast.data.updatedAt}`:''}</span>
  </div>
 </Card>
}

export default function ConfigurationPage(){
 const search=useRouterState({select:state=>state.location.search}) as {tab?:string}
 const tab=configurationTab(search.tab)
 if(!isReactConfiguration(tab))return null
 return <ForecastPanel/>
}
