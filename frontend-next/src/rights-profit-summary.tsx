import {useQuery} from '@tanstack/react-query'
import {Button} from './components/ui'
import {request,money} from './api'
import {worksheet,actualProfitSummary,type Cohort,type RefundCohort,type ActualRefund,type ProductInputs,type DownstreamCost,type DevelopmentCost} from './rights-profit-model'

type ProfitData={year:string,latestMonth:string,cohorts:Cohort[],products:ProductInputs,refundCohorts?:RefundCohort[],refundAsOfMonth?:string|null,actualRefunds?:Record<string,Record<string,ActualRefund>>,settlementPrices?:Record<string,Record<string,{price:number|null,source:string}>>,downstreamCosts?:Record<string,Record<string,DownstreamCost>>,shanxiDevelopmentCosts?:Record<string,Record<string,DevelopmentCost>>}

type ProductSummary={label:string,cost:number|null,income:number|null,profit:number|null,throughMonth:string}

/** 产品简称：地区（去掉运营商后缀）+ 产品名首两字，避免在代码里写死具体产品。 */
export function productLabel(product:string):string|null{
 const [regionPart,productPart]=product.split('-')
 if(!regionPart)return null
 // 没有「地区-产品」结构时，去掉通用后缀后最多取 8 个字
 if(!productPart){
  const base=regionPart.replace(/(移动|电信|联通)$/,'').replace(/(产品|成品|套餐|会员)$/,'').trim()
  return Array.from(base).slice(0,8).join('')
 }
 const region=regionPart.replace(/(移动|电信|联通)$/,'').trim()||regionPart.trim()
 const token=Array.from(productPart.trim()).slice(0,2).join('')
 return region+'·'+token
}

/** 首页卡片挑选规则：河北固定折叠，其余按实际收入从高到低取前几个。 */
export function topProducts<T extends {label:string,income:number|null}>(items:T[],limit:number):T[]{
 const folded=(label:string)=>label.includes('河北')
 return items.filter(item=>!folded(item.label))
  .sort((a,b)=>(b.income??-1)-(a.income??-1))
  .slice(0,limit)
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
 return [...byLabel.entries()].map(([label,s])=>({label,cost:s.cost??null,income:s.income??null,profit:s.income==null||s.cost==null?null:Math.round((s.income-s.cost+Number.EPSILON)*100)/100,throughMonth:s.throughMonth||''}))
}

const amount=(value:number|null)=>value==null?'待补充':money(value/10_000)+' 万'
const profitClass=(value:number|null)=>value==null?'':value>0?'positive':value<0?'negative':''

const SKELETON_ROWS=['产品一','产品二','产品三','产品四']

export default function RightsProfitSummary({year}:{year?:string}){
 const query=useQuery({queryKey:['rights-profit',year],queryFn:({signal})=>request<ProfitData>('/api/rights-profit'+(year?'?year='+year:''),signal)})
 if(query.isPending)return <div className="rights-product-list" role="status">{SKELETON_ROWS.map(label=><div className="rights-product-row" key={label}><span className="rights-product-name">{label}</span><span className="rights-product-metric">收入 —</span><span className="rights-product-metric">成本 —</span><span className="rights-product-metric">利润 —</span></div>)}</div>
 if(query.isError)return <div className="rights-product-list" role="alert"><div className="rights-product-row"><span className="rights-product-name">成本盈利</span><span className="rights-product-metric">读取失败</span><Button variant="outline" onClick={()=>void query.refetch()}>重新加载</Button></div></div>
 if(!query.data||query.data.cohorts.length===0)return <div className="rights-product-list" role="status">{SKELETON_ROWS.map(label=><div className="rights-product-row" key={label}><span className="rights-product-name">{label}</span><span className="rights-product-metric">收入 —</span><span className="rights-product-metric">成本 —</span><span className="rights-product-metric">利润 —</span></div>)}</div>
 const all=productSummaries(query.data)
 // 首页卡片：河北固定折叠，其余按收入取前 4 个，避免拉高整行栅格
 const limit=4
 const summaries=topProducts(all,limit)
 const hidden=all.length-summaries.length
 const hiddenNames=all.filter(item=>!summaries.includes(item)).map(item=>item.label).slice(0,3).join('、')
 return <div className="rights-product-list" role="status">
  {summaries.map(s=><div className="rights-product-row" key={s.label} title={s.throughMonth?`统计截至 ${s.throughMonth}`:undefined}>
   <span className="rights-product-name">{s.label}</span>
   <span className="rights-product-metric" title={s.income==null?'待补充':`实际收入：${money(s.income)} 元`}><em>收入</em>{amount(s.income)}</span>
   <span className="rights-product-metric" title={s.cost==null?'待补充':`实际成本：${money(s.cost)} 元`}><em>成本</em>{amount(s.cost)}</span>
   <span className="rights-product-metric is-profit" title={s.profit==null?'待补充':`实际累计盈利：${money(s.profit)} 元`}><em>利润</em><b className={profitClass(s.profit)}>{amount(s.profit)}</b></span>
  </div>)}
  {hidden>0&&<div className="rights-product-more" title={hiddenNames}>另有 {hidden} 个产品，点右上角「查看详情」</div>}
 </div>
}
