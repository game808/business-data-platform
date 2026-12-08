import {Link} from '@tanstack/react-router'
import {Fragment,useEffect,useState,type Ref} from 'react'
import {ChartNoAxesCombined,PanelLeftClose,PanelLeftOpen} from 'lucide-react'
import {navigation} from '../navigation'
import {canOpen,type Account} from '../accounts'
import {periodForPath,usePeriod} from '../period'
import {IconButton,Tooltip} from './ui'
import AccountMenu from './account-menu'

type Props={sidebarRef?:Ref<HTMLElement>,account:Account,path:string,open:boolean,inert:boolean,name?:string,avatar?:string,onProfile:()=>void,onLogout:()=>void,loggingOut?:boolean,logoutError?:string}
export function Sidebar({path,open,inert,name,avatar,account,onProfile,onLogout,loggingOut,logoutError,sidebarRef}:Props){
 const {year,month}=usePeriod(),period={year,month}
 const periodFor=(target:string)=>periodForPath(target,{year,month},path)
 const [collapsed,setCollapsed]=useState(()=>{
  try{const saved=localStorage.getItem('sidebar-collapsed');return saved===null?false:saved==='1'}catch{return false}
 })
 useEffect(()=>{
  try{localStorage.setItem('sidebar-collapsed',collapsed?'1':'0')}catch{}
 },[collapsed])
 const toggleLabel=collapsed?'展开侧栏':'收起侧栏'
 return <aside ref={sidebarRef} className={`sidebar ${open?'is-open':''} ${collapsed?'is-collapsed':''}`} aria-label="业务导航" inert={inert}>
  <div className="sidebar-heading"><Link to={canOpen(account,'/')?'/':'/account'} search={periodFor(canOpen(account,'/')?'/':'/account')} className="sidebar-brand" aria-label="经营分析平台"><span className="wordmark"><ChartNoAxesCombined size={23}/></span><strong className="sidebar-label">经营分析平台</strong></Link>
  <IconButton className="sidebar-toggle" variant="ghost" aria-label={toggleLabel} aria-expanded={!collapsed} aria-controls="sidebar-groups" title={toggleLabel} onClick={()=>setCollapsed(value=>!value)}>{collapsed?<PanelLeftOpen size={18}/>:<PanelLeftClose size={18}/>}</IconButton></div>
  <div className="sidebar-groups" id="sidebar-groups">{([['business','业务看板'],['utility','业务管理']] as const).map(([kind,label])=><nav key={kind} aria-label={label}><h2>{label}</h2>{navigation.filter(item=>item.group===kind&&canOpen(account,item.path)).map(item=>{
   const active=item.path===path||(item.path==='/'&&path==='/business')
    const link=<Link to={item.path} search={periodFor(item.path)} className={`nav-item ${active?'active':''}`} aria-label={item.label} aria-current={active?'page':undefined}><item.icon size={18} aria-hidden="true"/><span className="sidebar-label">{item.label}</span></Link>
    const short=item.short??item.label
    return <Fragment key={item.path}>{collapsed?<Tooltip label={item.label}><span className="nav-item-wrap">{link}<span className="nav-short" aria-hidden="true">{short}</span></span></Tooltip>:link}</Fragment>
  })}</nav>)}</div>
  <AccountMenu account={account} name={name} avatar={avatar} onProfile={onProfile} onLogout={onLogout} loggingOut={loggingOut} logoutError={logoutError}/>
 </aside>
}
