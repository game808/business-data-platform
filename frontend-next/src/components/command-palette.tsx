import {useEffect,useMemo,useRef,useState} from 'react'
import {useNavigate,useRouterState} from '@tanstack/react-router'
import {Search,CornerDownLeft} from 'lucide-react'
import {navigation} from '../navigation'
import {dashboardRoutes,usePeriod} from '../period'
import {canOpen,type Account} from '../accounts'

type Entry={label:string,path:string,hint:string,search?:Record<string,string|undefined>}

const sectionLabels:{[path:string]:{label:string,tab:string}[]} = {
 '/rights':[
  {label:'退费核对',tab:'refund'},{label:'留存分析',tab:'retention'},{label:'月度明细',tab:'month'},
  {label:'年度趋势',tab:'year'},{label:'利润预估',tab:'profit'},
 ],
 '/configuration':[
  {label:'权益产品价格',tab:'rights'},{label:'下游结算价与调价记录',tab:'downstream'},
  {label:'权益与渠道扣罚记录',tab:'penalties'},{label:'小额话费规则',tab:'micro'},
  {label:'青海话费规则',tab:'qinghai'},{label:'客户经理话费规则',tab:'manager'},
  {label:'渠道分配规则',tab:'allocation'},{label:'配置修改记录',tab:'history'},
 ],
 '/finance':[
  {label:'上游应收',tab:'upstream'},{label:'下游应付',tab:'downstream'},
  {label:'对账单',tab:'statements'},{label:'结算预览',tab:'preview'},
 ],
}

export function CommandPalette({account}:{account:Account}){
 const [open,setOpen]=useState(false),[query,setQuery]=useState(''),[cursor,setCursor]=useState(0)
 const navigate=useNavigate(),path=useRouterState({select:s=>s.location.pathname}),period=usePeriod()
 const inputRef=useRef<HTMLInputElement>(null)

 const entries=useMemo<Entry[]>(()=>{
  const base:Entry[]=navigation.filter(item=>canOpen(account,item.path)).map(item=>({label:item.label,path:item.path,hint:'页面'}))
  for(const [route,sections] of Object.entries(sectionLabels)){
   if(!canOpen(account,route))continue
   for(const section of sections)base.push({label:section.label,path:route,hint:`${navigation.find(item=>item.path===route)?.label??route} › 分区`,search:{tab:section.tab}})
  }
  return base
 },[account])

 const filtered=useMemo(()=>{
  const text=query.trim().toLowerCase()
  if(!text)return entries.slice(0,8)
  return entries.filter(entry=>entry.label.toLowerCase().includes(text)||entry.hint.toLowerCase().includes(text)).slice(0,8)
 },[entries,query])

 useEffect(()=>{
  function onKey(event:KeyboardEvent){
   if((event.metaKey||event.ctrlKey)&&event.key.toLowerCase()==='k'){event.preventDefault();setOpen(value=>!value);return}
   if(!open)return
   if(event.key==='Escape'){setOpen(false);return}
   if(event.key==='ArrowDown'){event.preventDefault();setCursor(value=>Math.min(value+1,filtered.length-1))}
   if(event.key==='ArrowUp'){event.preventDefault();setCursor(value=>Math.max(value-1,0))}
   if(event.key==='Enter'){event.preventDefault();const target=filtered[cursor];if(target)go(target)}
  }
  window.addEventListener('keydown',onKey)
  return ()=>window.removeEventListener('keydown',onKey)
 })

 useEffect(()=>{if(open){setQuery('');setCursor(0);requestAnimationFrame(()=>inputRef.current?.focus())}},[open])
 useEffect(()=>{setCursor(0)},[query])

 function go(target:Entry){
  setOpen(false)
  void navigate({to:target.path,search:{...period,...(target.search||{})} as never})
 }

 if(!open)return <button type="button" className="command-trigger" onClick={()=>setOpen(true)} aria-label="打开搜索（快捷键 Command 或 Control 加 K）"><Search size={15} aria-hidden="true"/><span>搜索</span><kbd>⌘K</kbd></button>

 return <div className="command-overlay" role="dialog" aria-modal="true" aria-label="搜索页面与分区" onClick={event=>{if(event.target===event.currentTarget)setOpen(false)}}>
  <div className="command-panel">
   <div className="command-field"><Search size={16} aria-hidden="true"/><input ref={inputRef} value={query} onChange={event=>setQuery(event.target.value)} placeholder="搜索页面、分区、配置项…" aria-label="搜索页面与分区" role="combobox" aria-expanded="true" aria-controls="command-results" aria-activedescendant={filtered[cursor]?`command-option-${cursor}`:undefined}/><kbd>Esc</kbd></div>
   <ul id="command-results" className="command-results" role="listbox" aria-label="搜索结果">
    {filtered.length===0&&<li className="command-empty" role="status">没有匹配的页面或分区</li>}
    {filtered.map((entry,index)=>(
     <li key={`${entry.path}-${entry.label}`} id={`command-option-${index}`} role="option" aria-selected={index===cursor}
      className={`command-option${index===cursor?' is-active':''}`}
      onMouseEnter={()=>setCursor(index)} onClick={()=>go(entry)}>
      <span className="command-label">{entry.label}</span>
      <span className="command-hint">{entry.hint}</span>
      {index===cursor&&<CornerDownLeft size={14} aria-hidden="true"/>}
     </li>
    ))}
   </ul>
   <p className="command-footnote">↑↓ 选择 · Enter 打开 · Esc 关闭{path&&dashboardRoutes[path]?' · 当前期间沿用顶部选择':''}</p>
  </div>
 </div>
}
