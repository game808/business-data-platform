export const financeTabs = [
 {value:'upstream',label:'上游应收'},
 {value:'downstream',label:'下游应付'},
 {value:'statements',label:'对账单'},
 {value:'preview',label:'结算预览'},
] as const
export type FinanceTab=typeof financeTabs[number]['value']
export function financeTab(tab:string|undefined):FinanceTab {
 return financeTabs.find(item=>item.value===tab)?.value||'upstream'
}
export function isReactFinance(tab:FinanceTab) {
 // 已迁到 React 的页签；其余仍由旧结算页（iframe）承载
 return tab==='upstream'||tab==='statements'
}
