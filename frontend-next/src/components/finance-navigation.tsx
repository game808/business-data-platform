import {Link} from '@tanstack/react-router'
import {financeTab,financeTabs} from '../finance-routes'
import {usePeriod} from '../period'

export function FinanceNavigation(){
 const search=usePeriod(),tab=financeTab(search.tab)
 return <div className="finance-navigation">
 <nav className="tabs" aria-label="财务操作">{financeTabs.map(item=><Link key={item.value} to="/finance" search={{year:search.year,month:search.month,tab:item.value}} className="tab" data-state={tab===item.value?'active':undefined} aria-current={tab===item.value?'page':undefined}>{item.label}</Link>)}</nav></div>
}

