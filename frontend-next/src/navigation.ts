import {LayoutDashboard,Mountain,ShieldCheck,Smartphone,Users,Settings2,Upload,History,WalletCards} from 'lucide-react'

// One registry owns labels, destinations and icons across the shell and overview.
export const navigation=[
 {label:'首页',icon:LayoutDashboard,path:'/',group:'business'},
 {label:'权益产品',icon:ShieldCheck,path:'/rights',group:'business'},
 {label:'青海话费',icon:Mountain,path:'/qinghai',group:'business'},
 {label:'小额话费',icon:Smartphone,path:'/micro',group:'business'},
 {label:'客户经理话费',icon:Users,path:'/manager',group:'business'},
 {label:'结算中心',icon:WalletCards,path:'/finance',group:'utility'},
 {label:'配置中心',icon:Settings2,path:'/configuration',group:'utility'},
 {label:'上传数据',icon:Upload,path:'/upload',group:'utility'},
 {label:'历史数据',icon:History,path:'/history',group:'utility'},
] as const
export const businessIcons={rights_product:ShieldCheck,qinghai_topup:Mountain,micro_topup:Smartphone,manager_topup:Users}
export function pageTitle(path:string){return navigation.find(item=>item.path===path)?.label||(path==='/business'?'首页':'业务工作台')}
