import {Link} from '@tanstack/react-router'
import {ChevronRight} from 'lucide-react'
import {navigation,pageTitle} from '../navigation'
import {usePeriod} from '../period'
import {financeTabs} from '../finance-routes'

const sections:Record<string,Record<string,string>>={
 '/rights':{month:'月度明细',year:'年度趋势',refund:'退费核对',retention:'留存分析'},
 '/qinghai':{month:'月度明细',year:'年度趋势'},
 '/micro':{month:'月度明细',year:'年度趋势',profit:'年度趋势'},
 '/manager':{month:'月度明细',year:'年度趋势'},
 '/finance':Object.fromEntries(financeTabs.filter(tab=>tab.value!=='todo').map(tab=>[tab.value,tab.label])),
 '/configuration':{downstream:'下游结算价',penalties:'扣罚记录',micro:'小额话费',qinghai:'青海话费',manager:'客户经理话费',allocation:'业务归属',history:'变更记录'},
}

export function Breadcrumbs({path}:{path:string}){
 const {year,month,tab}=usePeriod()
 const period={year,month},home=path==='/'||path==='/business'
 const section=sections[path]?.[tab||'']
 const hasHeaderTitle=navigation.some(item=>item.path===path)
 const title=section?<Link to={path} search={period}>{pageTitle(path)}</Link>:<span aria-current="page">{pageTitle(path)}</span>
 return <nav aria-label="面包屑" className="breadcrumbs"><ol>
  <li>{home?<span aria-current="page">首页</span>:<Link to="/" search={period}>首页</Link>}</li>
  {!home&&<li><ChevronRight size={14} aria-hidden="true"/>{hasHeaderTitle?<h1 className="header-page-title">{title}</h1>:title}</li>}
  {section&&<li><ChevronRight size={14} aria-hidden="true"/><span aria-current="page">{section}</span></li>}
 </ol></nav>
}
