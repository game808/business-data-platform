import {Link} from '@tanstack/react-router'
import {configurationTab,configurationTabs} from '../configuration-routes'
import {usePeriod} from '../period'

/** 配置中心的九个页签导航；迁移到 React 后由这里提供切换入口。 */
export function ConfigurationNavigation(){
 const search=usePeriod(),tab=configurationTab(search.tab)
 return <div className="configuration-navigation">
  <nav className="tabs" aria-label="配置模块">
   {configurationTabs.map(item=><Link key={item.value} to="/configuration" search={{...search,tab:item.value}} aria-current={tab===item.value?'page':undefined}>{item.label}</Link>)}
  </nav>
 </div>
}
