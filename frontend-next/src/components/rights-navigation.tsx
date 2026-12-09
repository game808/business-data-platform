import {Link} from '@tanstack/react-router'
import {usePeriod} from '../period'

const rightsTabs=[
 {value:'overview',label:'概览'},
 {value:'refund',label:'退费核对'},
 {value:'retention',label:'留存分析'},
 {value:'profit',label:'利润预估'},
] as const

/** 权益产品的四个页签；迁移到 React 后由这里提供切换入口。 */
export function RightsNavigation({tab}:{tab?:string}){
 const search=usePeriod()
 const current=tab||'overview'
 return <div className="rights-navigation">
  <nav className="tabs" aria-label="权益产品视图">
   {rightsTabs.map(item=><Link key={item.value} to="/rights" search={{...search,tab:item.value}} aria-current={current===item.value?'page':undefined}>{item.label}</Link>)}
  </nav>
 </div>
}
