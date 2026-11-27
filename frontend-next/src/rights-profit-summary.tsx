import {useQuery} from '@tanstack/react-query'
import {Button} from './components/ui'
import {request,money} from './api'
import {worksheet,actualProfitSummary,type Cohort,type RefundCohort,type ActualRefund,type ProductInputs,type DownstreamCost,type DevelopmentCost} from './rights-profit-model'

type ProfitData={year:string,latestMonth:string,cohorts:Cohort[],products:ProductInputs,refundCohorts?:RefundCohort[],refundAsOfMonth?:string|null,actualRefunds?:Record<string,Record<string,ActualRefund>>,settlementPrices?:Record<string,Record<string,{price:number|null,source:string}>>,downstreamCosts?:Record<string,Record<string,DownstreamCost>>,shanxiDevelopmentCosts?:Record<string,Record<string,DevelopmentCost>>}

type ProductSummary={label:string,cost:number|null,income:number|null,profit:number|null,throughMonth:string}

const PRODUCT_ORDER=[['上海','上海'],['广西','广西'],['山西锦江','山西锦江'],['山西龙腾','山西龙腾']] as const

function productLabel(product:string):string|null{
 if(product.includes('上海'))return '上海'
 if(product.includes('广西'))return '广西'
 if(product.includes('山西')&&product.includes('锦江'))return '山西锦江'
 if(product.includes('山西')&&product.includes('龙腾'))return '山西龙腾'
 return null
}

export function productSummaries(data:ProfitData):ProductSummary[]{
 const byLabel=new Map<string,{cost:number|null,income:number|null,throughMonth:string}>()
 for(const product of Array.from(new Set(data.cohorts.map(c=>c.product)))){
  const label=productLabel(product)
  if(!label)continue
  const prices=data.settlementPrices?.[product]||{}
  const downstream=data.downstreamCosts?.[product]||{}
  const rows=worksheet(data.cohorts,product,data.year,data.latestMonth,data.products[product]||{},data.refundCohorts||[],data.refundAsOfMonth||null,prices,downstream,data.shanxiDevelopmentCosts?.[product]||{},data.actualRefunds?data.actualRefunds[product]||{}:undefined)
  const summary=actualProfitSummary(rows)
  byLabel.set(label,{income:summary.income,cost:summary.cost,throughMonth:summary.throughMonth})
 }
 return PRODUCT_ORDER.map(([label])=>{const s=byLabel.get(label);return{label,cost:s?.cost??null,income:s?.income??null,profit:s?.income==null||s?.cost==null?null:Math.round((s.income-s.cost+Number.EPSILON)*100)/100,throughMonth:s?.throughMonth||''}})
}

const amount=(value:number|null)=>value==null?'待补充':money(value/10_000)+' 万'
const profitClass=(value:number|null)=>value==null?'':value>0?'positive':value<0?'negative':''

export default function RightsProfitSummary({year}:{year?:string}){
 const query=useQuery({queryKey:['rights-profit',year],queryFn:({signal})=>request<ProfitData>('/api/rights-profit'+(year?'?year='+year:''),signal)})
 if(query.isPending)return <div className="rights-product-list" role="status">{PRODUCT_ORDER.map(([label])=><div className="rights-product-row" key={label}><span className="rights-product-name">{label}</span><span className="rights-product-metric">收入 —</span><span className="rights-product-metric">成本 —</span><span className="rights-product-metric">利润 —</span></div>)}</div>
 if(query.isError)return <div className="rights-product-list" role="alert"><div className="rights-product-row"><span className="rights-product-name">成本盈利</span><span className="rights-product-metric">读取失败</span><Button variant="outline" onClick={()=>void query.refetch()}>重新加载</Button></div></div>
 if(!query.data||query.data.cohorts.length===0)return <div className="rights-product-list" role="status">{PRODUCT_ORDER.map(([label])=><div className="rights-product-row" key={label}><span className="rights-product-name">{label}</span><span className="rights-product-metric">收入 —</span><span className="rights-product-metric">成本 —</span><span className="rights-product-metric">利润 —</span></div>)}</div>
 const summaries=productSummaries(query.data)
 return <div className="rights-product-list" role="status">
  {summaries.map(s=><div className="rights-product-row" key={s.label} title={s.throughMonth?`统计截至 ${s.throughMonth}`:undefined}>
   <span className="rights-product-name">{s.label}</span>
   <span className="rights-product-metric" title={s.income==null?'待补充':`实际收入：${money(s.income)} 元`}><em>收入</em>{amount(s.income)}</span>
   <span className="rights-product-metric" title={s.cost==null?'待补充':`实际成本：${money(s.cost)} 元`}><em>成本</em>{amount(s.cost)}</span>
   <span className="rights-product-metric is-profit" title={s.profit==null?'待补充':`实际累计盈利：${money(s.profit)} 元`}><em>利润</em><b className={profitClass(s.profit)}>{amount(s.profit)}</b></span>
  </div>)}
 </div>
}
