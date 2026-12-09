// 结算中心的上游应收 / 下游应付 / 对账单均通过 iframe（finance-center.html）加载，
// 本组件仅作路由占位，不再承载 React 端页面（待办 / 凭证 / 版本等核对流程已移除）。
export default function FinancePage(_props:{readOnly?:boolean}){
 return null
}
