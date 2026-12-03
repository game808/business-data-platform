import {Link} from '@tanstack/react-router'
import {Fragment,useEffect,useState,type Ref} from 'react'
import {ChartNoAxesCombined,PanelLeftClose,PanelLeftOpen} from 'lucide-react'
import {navigation} from '../navigation'
import {canOpen,type Account} from '../accounts'
import {usePeriod} from '../period'
import {IconButton,Tooltip} from './ui'

type Props={sidebarRef?:Ref<HTMLElement>,account:Account,path:string,open:boolean,inert:boolean,name?:string,avatar?:string,onProfile:()=>void}
export function Sidebar({path,open,inert,name,avatar,account,onProfile,sidebarRef}:Props){
 const {year,month}=usePeriod(),period={year,month}
 const [collapsed,setCollapsed]=useState(()=>{
  try{const saved=localStorage.getItem('sidebar-collapsed');return saved===null?false:saved==='1'}catch{return false}
 })
 useEffect(()=>{
  try{localStorage.setItem('sidebar-collapsed',collapsed?'1':'0')}catch{}
 },[collapsed])
 const toggleLabel=collapsed?'展开侧栏':'收起侧栏'
 return <aside ref={sidebarRef} className={`sidebar ${open?'is-open':''} ${collapsed?'is-collapsed':''}`} aria-label="业务导航" inert={inert}>
  <div className="sidebar-heading"><Link to={canOpen(account,'/')?'/':'/account'} search={period} className="sidebar-brand" aria-label="经营分析平台"><span className="wordmark"><ChartNoAxesCombined size={23}/></span><strong className="sidebar-label">经营分析平台</strong></Link>
  <IconButton className="sidebar-toggle" variant="ghost" aria-label={toggleLabel} aria-expanded={!collapsed} aria-controls="sidebar-groups" title={toggleLabel} onClick={()=>setCollapsed(value=>!value)}>{collapsed?<PanelLeftOpen size={18}/>:<PanelLeftClose size={18}/>}</IconButton></div>
  <div className="sidebar-groups" id="sidebar-groups">{([['business','业务看板'],['utility','业务管理']] as const).map(([kind,label])=><nav key={kind} aria-label={label}><h2>{label}</h2>{navigation.filter(item=>item.group===kind&&canOpen(account,item.path)).map(item=>{
   const active=item.path===path||(item.path==='/'&&path==='/business')
    const link=<Link to={item.path} search={period} className={`nav-item ${active?'active':''}`} aria-label={item.label} aria-current={active?'page':undefined}><item.icon size={18} aria-hidden="true"/><span className="sidebar-label">{item.label}</span></Link>
    const short=item.short??item.label
    return <Fragment key={item.path}>{collapsed?<Tooltip label={item.label}><span className="nav-item-wrap">{link}<span className="nav-short" aria-hidden="true">{short}</span></span></Tooltip>:link}</Fragment>
  })}</nav>)}</div>
  {account.role==='admin'&&<button className="sidebar-profile" aria-label="个人外观设置" onClick={onProfile}><span className="avatar">{avatar?<img src={avatar} alt=""/>:name?.slice(0,1)||'本'}</span><span className="sidebar-label">{name||'个人设置'}</span></button>}
 </aside>
}
