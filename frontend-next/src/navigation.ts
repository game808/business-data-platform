import {LayoutDashboard,Mountain,ShieldCheck,Smartphone,Users,Settings2,Upload,History,WalletCards,UserRoundCog} from 'lucide-react'

export type NavItem={label:string,short:string,icon:typeof LayoutDashboard,path:string,group:'business'|'utility'}

export const navigation:NavItem[]=[
 {label:'首页',short:'首页',icon:LayoutDashboard,path:'/',group:'business'},
 {label:'权益产品',short:'权益',icon:ShieldCheck,path:'/rights',group:'business'},
 {label:'青海话费',short:'青海',icon:Mountain,path:'/qinghai',group:'business'},
 {label:'小额话费',short:'小额',icon:Smartphone,path:'/micro',group:'business'},
 {label:'客户经理话费',short:'经理',icon:Users,path:'/manager',group:'business'},
 {label:'结算中心',short:'结算',icon:WalletCards,path:'/finance',group:'utility'},
 {label:'配置中心',short:'配置',icon:Settings2,path:'/configuration',group:'utility'},
 {label:'上传数据',short:'上传',icon:Upload,path:'/upload',group:'utility'},
 {label:'历史数据',short:'历史',icon:History,path:'/history',group:'utility'},
 {label:'账号设置',short:'账号',icon:UserRoundCog,path:'/account',group:'utility'},
] as const
export const businessIcons={rights_product:ShieldCheck,qinghai_topup:Mountain,micro_topup:Smartphone,manager_topup:Users}
export function pageTitle(path:string){return navigation.find(item=>item.path===path)?.label||(path==='/business'?'首页':'业务工作台')}
