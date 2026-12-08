import {Link} from '@tanstack/react-router'
import {Fragment,useEffect,useRef,useState,type Ref} from 'react'
import {ChartNoAxesCombined,PanelLeftClose,PanelLeftOpen} from 'lucide-react'
import {navigation} from '../navigation'
import {canOpen,type Account} from '../accounts'
import {usePeriod} from '../period'
import {IconButton,Tooltip} from './ui'

type Props={sidebarRef?:Ref<HTMLElement>,account:Account,path:string,open:boolean,inert:boolean,name?:string,avatar?:string,onProfile:()=>void,onLogout:()=>void,loggingOut?:boolean,logoutError?:string}
export function Sidebar({path,open,inert,name,avatar,account,onProfile,onLogout,loggingOut,logoutError,sidebarRef}:Props){
 const {year,month}=usePeriod(),period={year,month}
 const [collapsed,setCollapsed]=useState(()=>{
  try{const saved=localStorage.getItem('sidebar-collapsed');return saved===null?false:saved==='1'}catch{return false}
 })
 useEffect(()=>{
  try{localStorage.setItem('sidebar-collapsed',collapsed?'1':'0')}catch{}
 },[collapsed])
 const [menuOpen,setMenuOpen]=useState(false)
 const menuRef=useRef<HTMLDivElement>(null)
 const closeMenu=()=>setMenuOpen(false)
 useEffect(()=>{
  if(!menuOpen)return
  const onPointer=(event:MouseEvent)=>{if(menuRef.current&&!menuRef.current.parentElement?.contains(event.target as Node))setMenuOpen(false)}
  const onKey=(event:KeyboardEvent)=>{if(event.key==='Escape')setMenuOpen(false)}
  document.addEventListener('mousedown',onPointer)
  document.addEventListener('keydown',onKey)
  return()=>{document.removeEventListener('mousedown',onPointer);document.removeEventListener('keydown',onKey)}
 },[menuOpen])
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
  <div className="sidebar-account">
   {menuOpen&&<div className="sidebar-account-menu" role="menu" aria-label="账号菜单" ref={menuRef}>
    <p className="sidebar-account-name">{name||account.username}<small>{account.role==='admin'?'管理员':account.role==='viewer'?'只读':'编辑'}</small></p>
    {account.role==='admin'&&<button type="button" role="menuitem" className="sidebar-account-item" onClick={()=>{closeMenu();onProfile()}}>个人资料与外观</button>}
    <Link role="menuitem" className="sidebar-account-item" to="/account" search={period} onClick={closeMenu}>账号设置</Link>
    <button type="button" role="menuitem" className="sidebar-account-item sidebar-account-logout" disabled={loggingOut} onClick={onLogout}>{loggingOut?'正在退出…':'退出登录'}</button>
    {logoutError&&<p className="sidebar-account-error" role="alert">{logoutError}</p>}
   </div>}
   <button type="button" className="sidebar-profile" aria-label="账号与退出登录" aria-haspopup="menu" aria-expanded={menuOpen} onClick={()=>setMenuOpen(open=>!open)}><span className="avatar">{avatar?<img src={avatar} alt=""/>:name?.slice(0,1)||'本'}</span><span className="sidebar-label">{name||'账号'}</span></button>
  </div>
 </aside>
}
