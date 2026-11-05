import {ChartNoAxesCombined} from 'lucide-react'
import {navigation} from '../navigation'
import {Tooltip} from './ui'
type Destination=typeof navigation[number]['path']
type Props={path:string,open:boolean,inert:boolean,name?:string,avatar?:string,onNavigate:(path:Destination)=>void,onProfile:()=>void}
export function Sidebar({path,open,inert,name,avatar,onNavigate,onProfile}:Props){
 function group(kind:'business'|'utility'){
  return navigation.filter(item=>item.group===kind).map(item=><Tooltip key={item.path} label={item.label}><a href={'#'+item.path} className={`nav-item ${item.path===path?'active':''}`} aria-label={item.label} aria-current={item.path===path?'page':undefined} onClick={event=>{
   // Preserve browser open-in-new-tab shortcuts as well as ordinary in-app navigation.
   if(event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return
   event.preventDefault();onNavigate(item.path)
  }}><item.icon size={20}/></a></Tooltip>)
 }
 return <aside className={`sidebar ${open?'is-open':''}`} aria-label="业务导航" inert={inert}>
  <a className="wordmark" href="#/" aria-label="业务数据平台首页"><ChartNoAxesCombined size={23}/></a>
  <nav aria-label="业务入口">{group('business')}</nav>
  <nav className="utility-nav" aria-label="数据管理">{group('utility')}</nav>
  <Tooltip label={name?'个人外观设置 · '+name:'个人外观设置'}><button className="avatar" aria-label="个人外观设置" onClick={onProfile}>{avatar?<img src={avatar} alt=""/>:name?.slice(0,1)||'本'}</button></Tooltip>
 </aside>
}
