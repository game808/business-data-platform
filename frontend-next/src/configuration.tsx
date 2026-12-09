import {useEffect,useState} from 'react'
import {useQuery,useQueryClient} from '@tanstack/react-query'
import {useRouterState} from '@tanstack/react-router'
import {request} from './api'
import {configurationTab,isReactConfiguration,type ConfigurationTab} from './configuration-routes'
import {ConfigurationNavigation} from './components/configuration-navigation'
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


type PriceRow={id:string,channel:string,product:string,effective:string,amount:string,note:string,created_at:string}
type PricesPayload={prices:PriceRow[],deletedPrices:PriceRow[],pairs?:[string,string][]}

/** 下游结算价与调价记录：按渠道/产品/北京时间维护生效价格，历史不覆盖。 */
function DownstreamPanel(){
 const client=useQueryClient()
 const [year,setYear]=useState(()=>String(new Date().getFullYear()))
 const [channel,setChannel]=useState('')
 const [product,setProduct]=useState('')
 const [effective,setEffective]=useState('')
 const [amount,setAmount]=useState('')
 const [note,setNote]=useState('')
 const [search,setSearch]=useState('')
 const [notice,setNotice]=useState('')
 const [busy,setBusy]=useState(false)
 const query=useQuery({queryKey:['settlement-prices',year],queryFn:({signal})=>request<PricesPayload>('/api/settlement/prices?year='+year+'&pairs=0',signal)})
 const data=query.data
 // 渠道与产品选项只来自已有价格记录，避免为了拉 pairs 而重算整个看板
 const channels=[...new Set((data?.prices||[]).map(row=>row.channel))].sort((a,b)=>a.localeCompare(b,'zh-CN'))
 const products=[...new Set((data?.prices||[]).filter(row=>row.channel===channel).map(row=>row.product))].sort((a,b)=>a.localeCompare(b,'zh-CN'))
 const visible=(data?.prices||[]).filter(row=>!search.trim()||(row.channel+row.product).includes(search.trim()))
 async function savePrice(){
  if(!channel||!product||!effective||!amount){setNotice('请填写渠道、产品、生效时间与单价');return}
  setBusy(true);setNotice('')
  try{
   const saved=await request<PricesPayload>('/api/settlement/prices?pairs=0',undefined,{year,channel,product,effective,amount,note})
   client.setQueryData(['settlement-prices',year],saved);setNotice('已保存新的生效价格');setAmount('');setNote('')
  }catch(error){setNotice((error as Error).message)}finally{setBusy(false)}
 }
 async function removePrice(row:PriceRow){
  setBusy(true);setNotice('')
  try{
   const saved=await request<PricesPayload>('/api/settlement/prices/delete',undefined,{id:row.id,createdAt:row.created_at})
   client.setQueryData(['settlement-prices',year],saved);setNotice('已删除该条调价记录，可在已删除列表恢复')
  }catch(error){setNotice((error as Error).message)}finally{setBusy(false)}
 }
 async function restorePrice(row:PriceRow){
  setBusy(true);setNotice('')
  try{
   const saved=await request<PricesPayload>('/api/settlement/prices/restore',undefined,{id:row.id})
   client.setQueryData(['settlement-prices',year],saved);setNotice('已恢复该条价格')
  }catch(error){setNotice((error as Error).message)}finally{setBusy(false)}
 }
 if(query.isPending)return <p>正在读取下游结算价…</p>
 if(query.isError)return <p role="alert">{query.error.message}</p>
 return <Card>
  <div className="section-heading"><div><h2>下游结算价与调价记录</h2><p>按渠道、产品与北京时间设置生效时刻；新价格从该时刻起计算，历史规则不覆盖。已保存账本需要重新核算后保存。</p></div></div>
  <div className="filters">
   <label>数据年度<input aria-label="数据年度" type="number" min="2000" max="2100" value={year} onChange={event=>setYear(event.target.value)}/></label>
   <label>渠道<input aria-label="渠道" list="price-channels" value={channel} onChange={event=>{setChannel(event.target.value);setProduct('')}} placeholder="输入或选择渠道"/><datalist id="price-channels">{channels.map(name=><option key={name} value={name}/>)}</datalist></label>
   <label>产品<input aria-label="产品" list="price-products" value={product} onChange={event=>setProduct(event.target.value)} placeholder="输入或选择产品"/><datalist id="price-products">{products.map(name=><option key={name} value={name}/>)}</datalist></label>
   <label>生效时间<input aria-label="生效时间" type="datetime-local" value={effective} onChange={event=>setEffective(event.target.value)}/></label>
   <label>单价（元）<input aria-label="单价" type="number" min="0" step="0.01" value={amount} onChange={event=>setAmount(event.target.value)}/></label>
   <label>备注<input aria-label="备注" value={note} onChange={event=>setNote(event.target.value)}/></label>
   <Button disabled={busy} onClick={()=>void savePrice()}>保存价格</Button>
  </div>
  {notice&&<p className="operation-notice" role="status">{notice}</p>}
  <div className="filters"><label>搜索渠道或产品<input aria-label="搜索渠道或产品" value={search} onChange={event=>setSearch(event.target.value)} placeholder="输入渠道或产品名称"/></label></div>
  <div className="table-scroll"><table><thead><tr><th>渠道</th><th>产品</th><th>生效时间</th><th className="numeric">单价（元）</th><th>备注</th><th>操作</th></tr></thead>
   <tbody>{visible.length===0?<tr><td colSpan={6}>没有匹配的价格记录</td></tr>:visible.map(row=><tr key={row.id}><td>{row.channel}</td><td>{row.product}</td><td>{row.effective}</td><td className="numeric">{row.amount}</td><td>{row.note||'—'}</td><td><Button variant="ghost" disabled={busy} onClick={()=>void removePrice(row)}>删除</Button></td></tr>)}</tbody></table></div>
  {(data?.deletedPrices||[]).length>0&&<details className="report-section"><summary>已删除的调价记录（{(data?.deletedPrices||[]).length} 条）</summary>
   <div className="table-scroll"><table><thead><tr><th>渠道</th><th>产品</th><th>生效时间</th><th className="numeric">单价（元）</th><th>操作</th></tr></thead>
    <tbody>{(data?.deletedPrices||[]).map(row=><tr key={row.id}><td>{row.channel}</td><td>{row.product}</td><td>{row.effective}</td><td className="numeric">{row.amount}</td><td><Button variant="ghost" disabled={busy} onClick={()=>void restorePrice(row)}>恢复</Button></td></tr>)}</tbody></table></div>
  </details>}
 </Card>
}


type HistoryRow={version:number,note:string,created_at:string,effective_from:string|null}

/** 配置修改记录：每次保存的完整快照版本、生效月份与修改说明。 */
function HistoryPanel(){
 const [search,setSearch]=useState('')
 const query=useQuery({queryKey:['configuration-history'],queryFn:({signal})=>request<{version:number,history:HistoryRow[]}>('/api/configuration',signal).then(payload=>({version:payload.version,history:(payload as unknown as {history:HistoryRow[]}).history||[]}))})
 if(query.isPending)return <p>正在读取配置修改记录…</p>
 if(query.isError)return <p role="alert">{query.error.message}</p>
 const rows=query.data.history.filter(row=>!search.trim()||`${row.version} ${row.note}`.includes(search.trim()))
 return <Card>
  <div className="section-heading"><div><h2>配置修改记录</h2><p>每次保存都会保留完整配置快照与修改说明，共 {query.data.history.length} 个版本；当前 V{query.data.version}</p></div>
   <label>搜索版本或说明<input aria-label="搜索版本或说明" value={search} onChange={event=>setSearch(event.target.value)} placeholder="输入版本号或说明关键字"/></label></div>
  <div className="table-scroll"><table><thead><tr><th>版本</th><th>生效月份</th><th>保存时间</th><th>修改说明</th></tr></thead>
   <tbody>{rows.length===0?<tr><td colSpan={4}>没有匹配的记录</td></tr>:rows.map(row=><tr key={row.version}><td>v{row.version}</td><td>{row.effective_from?row.effective_from.slice(0,7):'历史基线'}</td><td>{row.created_at}</td><td>{row.note||'—'}</td></tr>)}</tbody></table></div>
 </Card>
}


type PenaltyRow={id:string,version:number,month:string,date:string,product:string,channel:string,kind:'upstream'|'channel',amount:string,reason:string,deleted:boolean,updatedAt:string}
type PenaltiesPayload={records:PenaltyRow[],products:string[],channels:string[]}

/** 权益与渠道扣罚记录：按业务月份登记，删除后可恢复，版本号做并发校验。 */
function PenaltiesPanel(){
 const client=useQueryClient()
 const [year,setYear]=useState(()=>String(new Date().getFullYear()))
 const [month,setMonth]=useState('')
 const [date,setDate]=useState('')
 const [product,setProduct]=useState('')
 const [channel,setChannel]=useState('')
 const [kind,setKind]=useState<'upstream'|'channel'>('upstream')
 const [amount,setAmount]=useState('')
 const [reason,setReason]=useState('')
 const [notice,setNotice]=useState('')
 const [busy,setBusy]=useState(false)
 const query=useQuery({queryKey:['penalties',year],queryFn:({signal})=>request<PenaltiesPayload>('/api/settlement/penalties?year='+year+'&lists=0',signal)})
 const data=query.data
 const active=(data?.records||[]).filter(row=>!row.deleted)
 const removed=(data?.records||[]).filter(row=>row.deleted)
 async function submit(body:Record<string,unknown>){
  setBusy(true);setNotice('')
  try{
   const saved=await request<PenaltiesPayload>('/api/settlement/penalties',undefined,body)
   client.setQueryData(['penalties',year],saved);return true
  }catch(error){setNotice((error as Error).message);return false}finally{setBusy(false)}
 }
 async function add(){
  if(!month||!product||!date||!amount){setNotice('请填写业务月份、产品、日期与金额');return}
  const ok=await submit({action:'save',month,date,product,channel:kind==='channel'?channel:'',kind,amount,reason,version:0})
  if(ok){setNotice('扣罚记录已保存');setAmount('');setReason('')}
 }
 async function remove(row:PenaltyRow){
  const ok=await submit({action:'delete',id:row.id,version:row.version})
  if(ok)setNotice('已删除，可在下方恢复')
 }
 async function restore(row:PenaltyRow){
  const ok=await submit({action:'restore',id:row.id,version:row.version})
  if(ok)setNotice('已恢复该记录')
 }
 if(query.isPending)return <p>正在读取扣罚记录…</p>
 if(query.isError)return <p role="alert">{query.error.message}</p>
 return <Card>
  <div className="section-heading"><div><h2>权益与渠道扣罚记录</h2><p>按业务月份登记产品及渠道扣罚，此处单独保存；已保存账本需在结算页「同步扣罚记录」后保存。</p></div></div>
  <div className="filters">
   <label>数据年度<input aria-label="数据年度" type="number" min="2000" max="2100" value={year} onChange={event=>setYear(event.target.value)}/></label>
   <label>业务月份<input aria-label="业务月份" type="month" value={month} onChange={event=>setMonth(event.target.value)}/></label>
   <label>发生日期<input aria-label="发生日期" type="date" value={date} onChange={event=>setDate(event.target.value)}/></label>
   <label>扣罚类型<select aria-label="扣罚类型" value={kind} onChange={event=>setKind(event.target.value as 'upstream'|'channel')}><option value="upstream">上游扣罚</option><option value="channel">渠道扣罚</option></select></label>
   <label>产品<input aria-label="产品" list="penalty-products" value={product} onChange={event=>setProduct(event.target.value)} placeholder="输入或选择产品"/><datalist id="penalty-products">{(data?.products||[]).map(name=><option key={name} value={name}/>)}</datalist></label>
   {kind==='channel'&&<label>渠道<input aria-label="渠道" list="penalty-channels" value={channel} onChange={event=>setChannel(event.target.value)} placeholder="输入或选择渠道"/><datalist id="penalty-channels">{(data?.channels||[]).map(name=><option key={name} value={name}/>)}</datalist></label>}
   <label>金额（元）<input aria-label="金额" type="number" min="0" step="0.01" value={amount} onChange={event=>setAmount(event.target.value)}/></label>
   <label>原因<input aria-label="原因" value={reason} onChange={event=>setReason(event.target.value)}/></label>
   <Button disabled={busy} onClick={()=>void add()}>新增扣罚</Button>
  </div>
  {notice&&<p className="operation-notice" role="status">{notice}</p>}
  <div className="table-scroll"><table><thead><tr><th>业务月份</th><th>发生日期</th><th>产品</th><th>渠道</th><th>类型</th><th className="numeric">金额（元）</th><th>原因</th><th>操作</th></tr></thead>
   <tbody>{active.length===0?<tr><td colSpan={8}>该年度还没有扣罚记录</td></tr>:active.map(row=><tr key={row.id}><td>{row.month}</td><td>{row.date}</td><td>{row.product}</td><td>{row.channel||'—'}</td><td>{row.kind==='channel'?'渠道扣罚':'上游扣罚'}</td><td className="numeric">{row.amount}</td><td>{row.reason||'—'}</td><td><Button variant="ghost" disabled={busy} onClick={()=>void remove(row)}>删除</Button></td></tr>)}</tbody></table></div>
  {removed.length>0&&<details className="report-section"><summary>已删除的扣罚记录（{removed.length} 条）</summary>
   <div className="table-scroll"><table><thead><tr><th>业务月份</th><th>产品</th><th className="numeric">金额（元）</th><th>原因</th><th>操作</th></tr></thead>
    <tbody>{removed.map(row=><tr key={row.id}><td>{row.month}</td><td>{row.product}</td><td className="numeric">{row.amount}</td><td>{row.reason||'—'}</td><td><Button variant="ghost" disabled={busy} onClick={()=>void restore(row)}>恢复</Button></td></tr>)}</tbody></table></div>
  </details>}
 </Card>
}


type Changchuan={distributor:string,directChannels:string[],phoneChannels:string[],managerChannel:string,leafManager:string,leafChannel:string,matchToleranceSeconds:number}
type Settings={rules:Record<string,unknown>&{changchuan?:Changchuan},ownerAssignments?:Record<string,unknown>,whitelist?:Record<string,unknown>}
type ConfigurationView={version:number,settings:Settings,editingMonth?:string,effectiveFrom?:string}

const list=(value:string)=>value.split(/[\n、,]+/).map(item=>item.trim()).filter(Boolean)

/** 青海畅传渠道分配：维护渠道拆分口径，按生效月份保存为新配置版本。 */
function AllocationPanel(){
 const client=useQueryClient()
 const query=useQuery({queryKey:['configuration'],queryFn:({signal})=>request<ConfigurationView>('/api/configuration',signal)})
 const [draft,setDraft]=useState<Changchuan|null>(null)
 const [note,setNote]=useState('')
 const [effectiveFrom,setEffectiveFrom]=useState('')
 const [notice,setNotice]=useState('')
 const [busy,setBusy]=useState(false)
 const current=query.data?.settings.rules.changchuan
 useEffect(()=>{
  if(current)setDraft(current)
  if(query.data?.effectiveFrom)setEffectiveFrom(query.data.effectiveFrom)
 },[current,query.data?.effectiveFrom])
 if(query.isPending)return <p>正在读取渠道分配配置…</p>
 if(query.isError)return <p role="alert">{query.error.message}</p>
 if(!draft||!current)return <p>当前配置里没有渠道分配规则。</p>
 function patch(part:Partial<Changchuan>){setDraft(value=>value?{...value,...part}:value)}
 async function save(){
  if(!query.data)return
  if(!note.trim()){setNotice('请填写修改说明，便于在配置历史里追溯');return}
  setBusy(true);setNotice('')
  try{
   const saved=await request<ConfigurationView>('/api/configuration',undefined,{version:query.data.version,note,effectiveFrom,settings:{...query.data.settings,rules:{...query.data.settings.rules,changchuan:draft}}})
   client.setQueryData(['configuration'],saved);setNotice(`已保存为新版本 V${saved.version}`);setNote('')
  }catch(error){setNotice((error as Error).message)}finally{setBusy(false)}
 }
 const rows:[keyof Changchuan,string,string][]=[
  ['distributor','归集分销商','属于青海畅传口径的分销商名称'],
  ['directChannels','直充渠道（每行一个）','直接计入畅传的渠道'],
  ['phoneChannels','话费渠道（每行一个）','按号码匹配的渠道，须包含直充渠道'],
  ['managerChannel','客户经理渠道','在该渠道下按客户经理归集'],
  ['leafManager','叶子客户经理','归属到叶子节点的客户经理'],
  ['leafChannel','叶子渠道','归属到叶子节点的渠道，须在话费渠道内'],
 ]
 return <Card>
  <div className="section-heading"><div><h2>青海畅传渠道分配</h2><p>维护现有渠道拆分口径；修改前请核对业务含义，按生效月份保存后之前月份保留原口径。</p></div></div>
  <div className="table-scroll"><table><tbody>{rows.map(([key,label,hint])=><tr key={key}>
   <th scope="row" title={hint}>{label}</th>
   <td>{key.endsWith('Channels')?<textarea aria-label={label} rows={2} value={(draft[key] as string[]).join('\n')} onChange={event=>patch({[key]:list(event.target.value)} as Partial<Changchuan>)}/>:<input aria-label={label} value={String(draft[key])} onChange={event=>patch({[key]:key==='matchToleranceSeconds'?Number(event.target.value):event.target.value} as Partial<Changchuan>)}/>}
    <small className="muted"> {hint}</small></td></tr>)}
   <tr><th scope="row">匹配容差（秒）</th><td><input aria-label="匹配容差" type="number" min="0" max="60" value={draft.matchToleranceSeconds} onChange={event=>patch({matchToleranceSeconds:Number(event.target.value)})}/></td></tr>
  </tbody></table></div>
  <div className="filters" style={{marginTop:12}}>
   <label>生效月份<input aria-label="生效月份" type="month" value={effectiveFrom} onChange={event=>setEffectiveFrom(event.target.value)}/></label>
   <label>修改说明<input aria-label="修改说明" value={note} onChange={event=>setNote(event.target.value)} placeholder="例如：新增渠道到畅传口径"/></label>
   <Button disabled={busy} onClick={()=>void save()}>保存配置</Button>
   <span className="muted">当前版本 V{query.data.version}</span>
  </div>
  {notice&&<p className="operation-notice" role="status">{notice}</p>}
 </Card>
}


type RightsSettings={rules:Record<string,unknown>&{upstreamPrices?:Record<string,string>,rightsProducts?:Record<string,unknown>},whitelist?:Record<string,unknown>&{excludedChannels?:string[],rights_product?:string[]}}

/** 权益产品上游结算价、排除统计渠道与产品名覆盖。 */
function RightsPanel(){
 const client=useQueryClient()
 const query=useQuery({queryKey:['configuration'],queryFn:({signal})=>request<{version:number,settings:RightsSettings,effectiveFrom?:string}>('/api/configuration',signal)})
 const [prices,setPrices]=useState<[string,string][]>([])
 const [excluded,setExcluded]=useState('')
 const [allow,setAllow]=useState('')
 const [note,setNote]=useState('')
 const [effectiveFrom,setEffectiveFrom]=useState('')
 const [notice,setNotice]=useState('')
 const [busy,setBusy]=useState(false)
 const loaded=query.data
 useEffect(()=>{
  if(!loaded)return
  setPrices(Object.entries(loaded.settings.rules.upstreamPrices||{}))
  setExcluded((loaded.settings.whitelist?.excludedChannels||[]).join('\n'))
  setAllow((loaded.settings.whitelist?.rights_product||[]).join('\n'))
  if(loaded.effectiveFrom)setEffectiveFrom(loaded.effectiveFrom)
 },[loaded])
 if(query.isPending)return <p>正在读取权益产品配置…</p>
 if(query.isError)return <p role="alert">{query.error.message}</p>
 if(!loaded)return null
 function patchPrice(index:number,key:'product'|'price',value:string){
  setPrices(rows=>rows.map((row,position)=>position===index?(key==='product'?[value,row[1]]:[row[0],value]):row))
 }
 async function save(current:NonNullable<typeof loaded>){
  if(!note.trim()){setNotice('请填写修改说明，便于在配置历史里追溯');return}
  const duplicates=prices.map(([product])=>product.trim()).filter(Boolean)
  if(new Set(duplicates).size!==duplicates.length){setNotice('同一个产品出现了多次上游结算价，请合并后再保存');return}
  setBusy(true);setNotice('')
  try{
   const upstreamPrices=Object.fromEntries(prices.map(([product,price])=>[product.trim(),price.trim()]).filter(([product,price])=>product&&price))
   const whitelist={...current.settings.whitelist,
    excludedChannels:excluded.split(/[\n、,]+/).map(item=>item.trim()).filter(Boolean),
    rights_product:allow.split(/[\n、,]+/).map(item=>item.trim()).filter(Boolean)}
   const saved=await request<{version:number,settings:RightsSettings,effectiveFrom?:string}>('/api/configuration',undefined,{
    version:current.version,note,effectiveFrom,
    settings:{...current.settings,rules:{...current.settings.rules,upstreamPrices},whitelist}})
   client.setQueryData(['configuration'],saved);setNotice(`已保存为新版本 V${saved.version}`);setNote('')
  }catch(error){setNotice((error as Error).message)}finally{setBusy(false)}
 }
 return <Card>
  <div className="section-heading"><div><h2>权益产品上游结算价</h2><p>按产品填写上游结算单价（元/单）；排除渠道与允许渠道用于统计口径，已保存账本不会自动重算。</p></div></div>
  <div className="table-scroll"><table><thead><tr><th>产品</th><th className="numeric">上游结算价（元）</th><th>操作</th></tr></thead>
   <tbody>{prices.map(([product,price],index)=><tr key={index}>
    <td><input aria-label="产品" value={product} onChange={event=>patchPrice(index,'product',event.target.value)} placeholder="产品完整名称"/></td>
    <td className="numeric"><input aria-label="上游结算价" type="number" min="0" step="0.01" value={price} onChange={event=>patchPrice(index,'price',event.target.value)}/></td>
    <td><Button variant="ghost" onClick={()=>setPrices(rows=>rows.filter((_,position)=>position!==index))}>移除</Button></td></tr>)}</tbody></table></div>
  <div className="filters" style={{marginTop:8}}><Button variant="outline" onClick={()=>setPrices(rows=>[...rows,['','']])}>新增产品价格</Button></div>
  <div className="filters" style={{marginTop:12}}>
   <label>排除统计渠道（每行一个）<textarea aria-label="排除统计渠道" rows={3} value={excluded} onChange={event=>setExcluded(event.target.value)}/></label>
   <label>允许的权益渠道（每行一个）<textarea aria-label="允许的权益渠道" rows={3} value={allow} onChange={event=>setAllow(event.target.value)}/></label>
  </div>
  <div className="filters" style={{marginTop:12}}>
   <label>生效月份<input aria-label="生效月份" type="month" value={effectiveFrom} onChange={event=>setEffectiveFrom(event.target.value)}/></label>
   <label>修改说明<input aria-label="修改说明" value={note} onChange={event=>setNote(event.target.value)} placeholder="例如：调整锦江荟上游结算价"/></label>
   <Button disabled={busy} onClick={()=>void save(loaded)}>保存配置</Button>
   <span className="muted">当前版本 V{loaded.version}</span>
  </div>
  {notice&&<p className="operation-notice" role="status">{notice}</p>}
 </Card>
}


type MicroSettings={rules:Record<string,unknown>&{profitRules?:Record<string,unknown>},whitelist?:Record<string,unknown>&{aliases?:Record<string,Record<string,string>>,microExcludedDistributors?:string[]},ownerAssignments?:Record<string,Record<string,string>>}

const lines=(text:string)=>text.split(/[\n、,]+/).map(item=>item.trim()).filter(Boolean)
const pairs=(text:string)=>lines(text).map(line=>line.split(/=|:|=>/).map(item=>item.trim())).filter(parts=>parts.length>=2&&parts[0]).map(parts=>[parts[0],parts.slice(1).join('=')] as [string,string])

/** 小额话费：名称映射、排除分销商、负责人归属与利润规则。 */
function MicroPanel(){
 const client=useQueryClient()
 const query=useQuery({queryKey:['configuration'],queryFn:({signal})=>request<{version:number,settings:MicroSettings,effectiveFrom?:string}>('/api/configuration',signal)})
 const [aliasText,setAliasText]=useState('')
 const [excludedText,setExcludedText]=useState('')
 const [ownerText,setOwnerText]=useState('')
 const [deduction,setDeduction]=useState('')
 const [profitExcluded,setProfitExcluded]=useState('')
 const [directDistributors,setDirectDistributors]=useState('')
 const [directKeywords,setDirectKeywords]=useState('')
 const [qinghaiExempt,setQinghaiExempt]=useState(false)
 const [note,setNote]=useState('')
 const [effectiveFrom,setEffectiveFrom]=useState('')
 const [notice,setNotice]=useState('')
 const [busy,setBusy]=useState(false)
 const loaded=query.data
 useEffect(()=>{
  if(!loaded)return
  const aliases=loaded.settings.whitelist?.aliases?.micro_topup||{}
  setAliasText(Object.entries(aliases).map(([from,to])=>`${from} = ${to}`).join('\n'))
  setExcludedText((loaded.settings.whitelist?.microExcludedDistributors||[]).join('\n'))
  setOwnerText(Object.entries(loaded.settings.ownerAssignments?.micro_topup||{}).map(([channel,owner])=>`${channel} = ${owner}`).join('\n'))
  setDeduction(String((loaded.settings.rules.profitRules?.deductionRate as string)||''))
  setProfitExcluded(((loaded.settings.rules.profitRules?.profitExcludedDistributors as string[])||[]).join('\n'))
  const profitRules=loaded.settings.rules.profitRules||{}
  setDirectDistributors(((profitRules.directDistributors as string[])||[]).join('\n'))
  setDirectKeywords(((profitRules.directChannelKeywords as string[])||[]).join('\n'))
  setQinghaiExempt(profitRules.qinghaiExempt === true)
  if(loaded.effectiveFrom)setEffectiveFrom(loaded.effectiveFrom)
 },[loaded])
 if(query.isPending)return <p>正在读取小额话费配置…</p>
 if(query.isError)return <p role="alert">{query.error.message}</p>
 if(!loaded)return null
 async function save(current:NonNullable<typeof loaded>){
  if(!note.trim()){setNotice('请填写修改说明，便于在配置历史里追溯');return}
  setBusy(true);setNotice('')
  try{
   const whitelist={...current.settings.whitelist,
    aliases:{...(current.settings.whitelist?.aliases||{}),micro_topup:Object.fromEntries(pairs(aliasText))},
    microExcludedDistributors:lines(excludedText)}
   const settings={...current.settings,whitelist,
    ownerAssignments:{...(current.settings.ownerAssignments||{}),micro_topup:Object.fromEntries(pairs(ownerText))},
    rules:{...current.settings.rules,profitRules:{...(current.settings.rules.profitRules||{}),deductionRate:deduction.trim(),profitExcludedDistributors:lines(profitExcluded),directDistributors:lines(directDistributors),directChannelKeywords:lines(directKeywords),qinghaiExempt}}}
   const saved=await request<{version:number,settings:MicroSettings,effectiveFrom?:string}>('/api/configuration',undefined,{version:current.version,note,effectiveFrom,settings})
   client.setQueryData(['configuration'],saved);setNotice(`已保存为新版本 V${saved.version}`);setNote('')
  }catch(error){setNotice((error as Error).message)}finally{setBusy(false)}
 }
 return <Card>
  <div className="section-heading"><div><h2>小额话费配置</h2><p>名称映射把上传文件里的不同写法归到同一个分销商；排除名单不参与统计；负责人归属用于看板筛选。</p></div></div>
  <div className="filters" style={{alignItems:'flex-start'}}>
   <label>名称映射（每行：原名称 = 标准名称）<textarea aria-label="名称映射" rows={6} value={aliasText} onChange={event=>setAliasText(event.target.value)}/></label>
   <label>排除分销商（每行一个）<textarea aria-label="排除分销商" rows={6} value={excludedText} onChange={event=>setExcludedText(event.target.value)}/></label>
   <label>负责人归属（每行：渠道 = 负责人）<textarea aria-label="负责人归属" rows={6} value={ownerText} onChange={event=>setOwnerText(event.target.value)}/></label>
  </div>
  <div className="filters" style={{alignItems:'flex-start',marginTop:12}}>
   <label>扣减比例（如 0.06）<input aria-label="扣减比例" value={deduction} onChange={event=>setDeduction(event.target.value)}/></label>
   <label>利润排除分销商（每行一个）<textarea aria-label="利润排除分销商" rows={3} value={profitExcluded} onChange={event=>setProfitExcluded(event.target.value)}/></label>
   <label>直营分销商（每行一个）<textarea aria-label="直营分销商" rows={3} value={directDistributors} onChange={event=>setDirectDistributors(event.target.value)}/></label>
   <label>直营渠道关键词（每行一个）<textarea aria-label="直营渠道关键词" rows={3} value={directKeywords} onChange={event=>setDirectKeywords(event.target.value)}/></label>
   <label className="config-checkbox"><input type="checkbox" checked={qinghaiExempt} onChange={event=>setQinghaiExempt(event.target.checked)}/>青海话费计入利润时豁免</label>
  </div>
  <div className="filters" style={{marginTop:12}}>
   <label>生效月份<input aria-label="生效月份" type="month" value={effectiveFrom} onChange={event=>setEffectiveFrom(event.target.value)}/></label>
   <label>修改说明<input aria-label="修改说明" value={note} onChange={event=>setNote(event.target.value)} placeholder="例如：新增分销商名称映射"/></label>
   <Button disabled={busy} onClick={()=>void save(loaded)}>保存配置</Button>
   <span className="muted">当前版本 V{loaded.version}</span>
  </div>
  {notice&&<p className="operation-notice" role="status">{notice}</p>}
 </Card>
}


type QinghaiSettings={rules:Record<string,unknown>&{qinghaiAmounts?:Record<string,unknown>,purchaseChannelKeywords?:Record<string,string[]>},whitelist?:Record<string,unknown>&{aliases?:Record<string,Record<string,string>>}}

/** 青海话费：名称映射、金额规则、进货渠道关键词与统计豁免。 */
function QinghaiPanel(){
 const client=useQueryClient()
 const query=useQuery({queryKey:['configuration'],queryFn:({signal})=>request<{version:number,settings:QinghaiSettings,effectiveFrom?:string}>('/api/configuration',signal)})
 const [aliasText,setAliasText]=useState('')
 const [keywords,setKeywords]=useState('')
 const [defaultSource,setDefaultSource]=useState('')
 const [distributorRules,setDistributorRules]=useState('')
 const [note,setNote]=useState('')
 const [effectiveFrom,setEffectiveFrom]=useState('')
 const [notice,setNotice]=useState('')
 const [busy,setBusy]=useState(false)
 const loaded=query.data
 useEffect(()=>{
  if(!loaded)return
  const aliases=loaded.settings.whitelist?.aliases?.qinghai_topup||{}
  setAliasText(Object.entries(aliases).map(([from,to])=>`${from} = ${to}`).join('\n'))
  setKeywords((loaded.settings.rules.purchaseChannelKeywords?.qinghai_topup||[]).join('\n'))
  setDefaultSource(String((loaded.settings.rules.qinghaiAmounts?.defaultSource as string)||''))
  const overrides=(loaded.settings.rules.qinghaiAmounts?.distributors as {name?:string,source?:string}[])||[]
  setDistributorRules(overrides.map(item=>`${item.name||''} = ${item.source||''}`).join('\n'))
  if(loaded.effectiveFrom)setEffectiveFrom(loaded.effectiveFrom)
 },[loaded])
 if(query.isPending)return <p>正在读取青海话费配置…</p>
 if(query.isError)return <p role="alert">{query.error.message}</p>
 if(!loaded)return null
 async function save(current:NonNullable<typeof loaded>){
  if(!note.trim()){setNotice('请填写修改说明，便于在配置历史里追溯');return}
  setBusy(true);setNotice('')
  try{
   const whitelist={...current.settings.whitelist,aliases:{...(current.settings.whitelist?.aliases||{}),qinghai_topup:Object.fromEntries(pairs(aliasText))}}
   const settings={...current.settings,whitelist,rules:{...current.settings.rules,
    qinghaiAmounts:{...(current.settings.rules.qinghaiAmounts||{}),defaultSource:defaultSource.trim(),distributors:pairs(distributorRules).map(([name,source])=>({name,source}))},
    purchaseChannelKeywords:{...(current.settings.rules.purchaseChannelKeywords||{}),qinghai_topup:lines(keywords)}}}
   const saved=await request<{version:number,settings:QinghaiSettings,effectiveFrom?:string}>('/api/configuration',undefined,{version:current.version,note,effectiveFrom,settings})
   client.setQueryData(['configuration'],saved);setNotice(`已保存为新版本 V${saved.version}`);setNote('')
  }catch(error){setNotice((error as Error).message)}finally{setBusy(false)}
 }
 return <Card>
  <div className="section-heading"><div><h2>青海话费配置</h2><p>青海话费纳入全部分销商；金额规则按映射后的名称匹配，未单独设置的采用默认取数列。</p></div></div>
  <div className="filters" style={{alignItems:'flex-start'}}>
   <label>名称映射（每行：原名称 = 标准名称）<textarea aria-label="名称映射" rows={8} value={aliasText} onChange={event=>setAliasText(event.target.value)}/></label>
   <label>进货渠道关键词（每行一个，命中即视为青海进货）<textarea aria-label="进货渠道关键词" rows={8} value={keywords} onChange={event=>setKeywords(event.target.value)}/></label>
   <label>默认取数列<input aria-label="默认取数列" value={defaultSource} onChange={event=>setDefaultSource(event.target.value)} placeholder="例如 face_value"/></label>
   <label>分销商单独口径（每行：分销商 = 取数列）<textarea aria-label="分销商单独口径" rows={5} value={distributorRules} onChange={event=>setDistributorRules(event.target.value)}/></label>
  </div>
  <div className="filters" style={{marginTop:12}}>
   <label>生效月份<input aria-label="生效月份" type="month" value={effectiveFrom} onChange={event=>setEffectiveFrom(event.target.value)}/></label>
   <label>修改说明<input aria-label="修改说明" value={note} onChange={event=>setNote(event.target.value)} placeholder="例如：新增分销商名称映射"/></label>
   <Button disabled={busy} onClick={()=>void save(loaded)}>保存配置</Button>
   <span className="muted">当前版本 V{loaded.version}</span>
  </div>
  {notice&&<p className="operation-notice" role="status">{notice}</p>}
 </Card>
}


type ManagerSettings={rules:Record<string,unknown>&{managerStoreKeywords?:string[],managerExclusions?:{name:string,effective:string}[]},whitelist?:Record<string,unknown>&{aliases?:Record<string,Record<string,string>>},ownerAssignments?:Record<string,Record<string,string>>}

/** 客户经理话费：地市映射、门店排除关键词、负责人归属与带生效日期的排除名单。 */
function ManagerPanel(){
 const client=useQueryClient()
 const query=useQuery({queryKey:['configuration'],queryFn:({signal})=>request<{version:number,settings:ManagerSettings,effectiveFrom?:string}>('/api/configuration',signal)})
 const [aliasText,setAliasText]=useState('')
 const [storeText,setStoreText]=useState('')
 const [ownerText,setOwnerText]=useState('')
 const [exclusionText,setExclusionText]=useState('')
 const [note,setNote]=useState('')
 const [effectiveFrom,setEffectiveFrom]=useState('')
 const [notice,setNotice]=useState('')
 const [busy,setBusy]=useState(false)
 const loaded=query.data
 useEffect(()=>{
  if(!loaded)return
  const aliases=loaded.settings.whitelist?.aliases?.manager_topup||{}
  setAliasText(Object.entries(aliases).map(([from,to])=>`${from} = ${to}`).join('\n'))
  setStoreText((loaded.settings.rules.managerStoreKeywords||[]).join('\n'))
  setOwnerText(Object.entries(loaded.settings.ownerAssignments?.manager_topup||{}).map(([city,owner])=>`${city} = ${owner}`).join('\n'))
  setExclusionText((loaded.settings.rules.managerExclusions||[]).map(item=>`${item.name} = ${item.effective}`).join('\n'))
  if(loaded.effectiveFrom)setEffectiveFrom(loaded.effectiveFrom)
 },[loaded])
 if(query.isPending)return <p>正在读取客户经理配置…</p>
 if(query.isError)return <p role="alert">{query.error.message}</p>
 if(!loaded)return null
 async function save(current:NonNullable<typeof loaded>){
  if(!note.trim()){setNotice('请填写修改说明，便于在配置历史里追溯');return}
  setBusy(true);setNotice('')
  try{
   const exclusions=pairs(exclusionText).map(([name,effective])=>({name,effective}))
   const whitelist={...current.settings.whitelist,aliases:{...(current.settings.whitelist?.aliases||{}),manager_topup:Object.fromEntries(pairs(aliasText))}}
   const settings={...current.settings,whitelist,
    ownerAssignments:{...(current.settings.ownerAssignments||{}),manager_topup:Object.fromEntries(pairs(ownerText))},
    rules:{...current.settings.rules,managerStoreKeywords:lines(storeText),managerExclusions:exclusions}}
   const saved=await request<{version:number,settings:ManagerSettings,effectiveFrom?:string}>('/api/configuration',undefined,{version:current.version,note,effectiveFrom,settings})
   client.setQueryData(['configuration'],saved);setNotice(`已保存为新版本 V${saved.version}`);setNote('')
  }catch(error){setNotice((error as Error).message)}finally{setBusy(false)}
 }
 return <Card>
  <div className="section-heading"><div><h2>客户经理话费配置</h2><p>地市名称使用映射后的完整名称；门店/商家关键词命中即排除；排除名单按生效日期生效。</p></div></div>
  <div className="filters" style={{alignItems:'flex-start'}}>
   <label>地市名称映射（每行：原名称 = 标准名称）<textarea aria-label="地市名称映射" rows={6} value={aliasText} onChange={event=>setAliasText(event.target.value)}/></label>
   <label>门店/商家排除关键词（每行一个）<textarea aria-label="门店排除关键词" rows={6} value={storeText} onChange={event=>setStoreText(event.target.value)}/></label>
   <label>负责人归属（每行：地市 = 负责人）<textarea aria-label="负责人归属" rows={6} value={ownerText} onChange={event=>setOwnerText(event.target.value)}/></label>
   <label>排除名单（每行：名称 = 生效日期 YYYY-MM-DD）<textarea aria-label="排除名单" rows={6} value={exclusionText} onChange={event=>setExclusionText(event.target.value)}/></label>
  </div>
  <div className="filters" style={{marginTop:12}}>
   <label>生效月份<input aria-label="生效月份" type="month" value={effectiveFrom} onChange={event=>setEffectiveFrom(event.target.value)}/></label>
   <label>修改说明<input aria-label="修改说明" value={note} onChange={event=>setNote(event.target.value)} placeholder="例如：新增门店排除关键词"/></label>
   <Button disabled={busy} onClick={()=>void save(loaded)}>保存配置</Button>
   <span className="muted">当前版本 V{loaded.version}</span>
  </div>
  {notice&&<p className="operation-notice" role="status">{notice}</p>}
 </Card>
}

export default function ConfigurationPage(){
 const search=useRouterState({select:state=>state.location.search}) as {tab?:string}
 const tab=configurationTab(search.tab)
 if(!isReactConfiguration(tab))return null
 return <div className="configuration-page">
  <ConfigurationNavigation/>
  {renderPanel(tab)}
 </div>
}

function renderPanel(tab: ConfigurationTab){
 if(tab==='forecast')return <ForecastPanel/>
 if(tab==='history')return <HistoryPanel/>
 if(tab==='penalties')return <PenaltiesPanel/>
 if(tab==='allocation')return <AllocationPanel/>
 if(tab==='rights')return <RightsPanel/>
 if(tab==='micro')return <MicroPanel/>
 if(tab==='qinghai')return <QinghaiPanel/>
 if(tab==='manager')return <ManagerPanel/>
 return <DownstreamPanel/>
}
