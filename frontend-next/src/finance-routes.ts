export const financeTabs = [
 {value:'todo',label:'财务待办'},
 {value:'upstream',label:'上游应收'},
 {value:'downstream',label:'下游应付'},
 {value:'statements',label:'对账单'},
 {value:'documents',label:'凭证中心'},
 {value:'versions',label:'版本记录'},
] as const
export type FinanceTab=typeof financeTabs[number]['value']
export function financeTab(tab:string|undefined):FinanceTab {
 return financeTabs.find(item=>item.value===tab)?.value||'todo'
}
export function isReactFinance(tab:FinanceTab) {
 return tab==='todo'||tab==='documents'||tab==='versions'
}
