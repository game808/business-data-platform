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
export function isReactConfiguration(tab: ConfigurationTab) {
 return tab === 'forecast' || tab === 'downstream' || tab === 'history' || tab === 'penalties' || tab === 'allocation' || tab === 'rights' || tab === 'micro' || tab === 'qinghai'
}
