export const configurationTabs = [
 {value:'rights',label:'权益产品'},
 {value:'micro',label:'小额话费'},
 {value:'qinghai',label:'青海话费'},
 {value:'manager',label:'客户经理'},
 {value:'downstream',label:'下游结算价'},
 {value:'penalties',label:'扣罚记录'},
 {value:'allocation',label:'渠道归属'},
 {value:'forecast',label:'权益产品预测'},
 {value:'history',label:'配置历史'},
] as const

export type ConfigurationTab = typeof configurationTabs[number]['value']

export function configurationTab(tab: string | undefined): ConfigurationTab {
 return configurationTabs.find(item => item.value === tab)?.value || 'rights'
}

/** 已迁到 React 的配置页签；其余仍由旧配置页（iframe）承载。 */
export function isReactConfiguration(_tab: ConfigurationTab) {
 // 暂未启用：首次进入 /configuration 时 query 会被丢弃，导致页签判断失效；
 // 待修复路由后再逐个打开 migrated 页签。
 return false
}
