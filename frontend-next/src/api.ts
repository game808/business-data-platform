import {z} from 'zod'
export const businessTypes=['rights_product','qinghai_topup','micro_topup','manager_topup'] as const
export type BusinessType=typeof businessTypes[number]
export const labels:Record<BusinessType,string>={rights_product:'权益产品',qinghai_topup:'青海话费',micro_topup:'小额话费',manager_topup:'客户经理话费'}
export const summarySchema=z.object({latestPeriod:z.string(),count:z.number().nullable().optional(),amount:z.number().nullable().optional(),profit:z.number().nullable().optional(),countPeriodRate:z.number().nullable().optional(),amountPeriodRate:z.number().nullable().optional(),profitPeriodRate:z.number().nullable().optional(),countYoyRate:z.number().nullable().optional(),amountYoyRate:z.number().nullable().optional()}).passthrough()
export type Summary=z.infer<typeof summarySchema>
export type PeriodRow={period:string,count?:number|null,amount?:number|null,profit?:number|null,countPeriodRate?:number|null,amountPeriodRate?:number|null,amountYoyRate?:number|null}
export type FaceGroup={period:string,distributor:string,count:number,amount:number,faces:{label:string,faceValue:number|null,count:number,amount:number,amountShare:number|null}[]}
export type EntityRow={entity:string,city?:string,manager?:string,period:string,primary:number,count:number,previousPrimary?:number|null,yoyPrimary?:number|null,periodRate?:number|null,yoyRate?:number|null}
export type Movements={date:string,previousDate:string,unit:string,minimumChange:number,minimumRate:number,selectionMode?:string,status:string,rows:{entity:string,context:string,current:number,previous:number,delta:number,rate:number|null,significant?:boolean,count:number,previousCount:number}[]}
export type DistributorPeriod={distributor:string,period:string,amount:number,count:number,previousAmount?:number|null,yoyAmount?:number|null,amountPeriodRate?:number|null,amountYoyRate?:number|null}
export type PurchaseChannelTotal={name:string,count:number,amount:number|null,profit:number|null}
export type Dashboard={purchaseChannelBreakdown?:{monthly:PurchaseChannelTotal[],yearly:PurchaseChannelTotal[]},rightsDailyFilterRows?:{period:string,product:string,count:number}[],distributorMonthlyRows?:DistributorPeriod[],channelMovements?:Movements,businessType:BusinessType,daily:Summary,monthly:Summary,yearly:Summary,displayYear?:string,availableYears?:string[],availableMonths?:string[],monthlyComparisonScope?:string,annualAsOfDate?:string,yearlyComparisonScope?:string,comparisonDetails?:{month:string,previousMonth:string,yoyMonth:string,sameProgress:boolean,throughDay:string},completenessNote?:string,syncUpdatedAt?:string,uploadFileCount?:number,currentMonthDailyRows?:PeriodRow[],monthlyRows?:PeriodRow[],distributorMonthlyFaces?:FaceGroup[],entityMonthlyRows?:EntityRow[],cityMonthlyRows?:EntityRow[],entityYearlyRows?:EntityRow[],managerCities?:string[],attention?:{refundReviewGroups:number,overRefundGroups:number},quality?:Record<string,unknown>}
const dashboardSchema=z.object({businessType:z.enum(businessTypes),daily:summarySchema,monthly:summarySchema,yearly:summarySchema}).passthrough()
export async function request<T>(url:string,signal?:AbortSignal,body?:unknown):Promise<T>{const response=await fetch(url,{signal,...(body!==undefined?{method:'POST',headers:{'Content-Type':'application/json','X-Dashboard-Request':'1'},body:JSON.stringify(body)}:{})});let result;try{result=await response.json()}catch{throw Error('服务返回内容无效，请检查本地服务是否正常运行')}if(response.status===401&&typeof window!=='undefined')window.dispatchEvent(new Event('next:session-check'));if(!response.ok)throw Error(result.error||`请求失败（${response.status}）`);if(body!==undefined&&url!=='/api/profile'&&typeof window!=='undefined')window.dispatchEvent(new Event('next:data-changed'));return result as T}
export function parseDashboards(value:unknown){const raw=z.object({dashboards:z.record(z.string(),dashboardSchema)}).parse(value);return raw.dashboards as Partial<Record<BusinessType,Dashboard>>}
export async function getOverview(signal?:AbortSignal,type?:BusinessType){return parseDashboards(await request('/api/business-analysis'+(type?'?businessType='+type:''),signal))}
export async function getDailyTrend(type:BusinessType,month:string,signal?:AbortSignal){
 const params=new URLSearchParams({businessType:type,year:month.slice(0,4),month})
 const dashboards=parseDashboards(await request('/api/fixed-dashboards?'+params,signal))
 const dashboard=dashboards[type]
 if(!Array.isArray(dashboard?.currentMonthDailyRows))throw Error('服务未返回每日趋势')
 return dashboard
}
export type TopupType='qinghai_topup'|'micro_topup'|'manager_topup'
export async function getDashboard(type:BusinessType,year:string,signal?:AbortSignal,month='',owner=''){return parseDashboards(await request('/api/fixed-dashboards?businessType='+type+(year?'&year='+encodeURIComponent(year):'')+(month?'&month='+encodeURIComponent(month):'')+(owner?'&owner='+encodeURIComponent(owner):''),signal))[type]??null}
export async function exportSummary(type:'micro_topup'|'qinghai_topup'|'manager_topup',year:string,month='',owner=''){const response=await fetch('/api/export-summary?businessType='+type+'&year='+encodeURIComponent(year)+(month?'&month='+encodeURIComponent(month):'')+(owner?'&owner='+encodeURIComponent(owner):''),{headers:{'X-Dashboard-Request':'1'}});if(!response.ok){let message='导出失败，请重试';try{message=(await response.json()).error||message}catch{}throw Error(message)}const blob=await response.blob();if(!blob.size)throw Error('导出文件为空');const url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download=labels[type]+'_'+(owner==='unassigned'?'未分配':owner||'全部')+'_'+(month||year)+'_月度摘要.xlsx';document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),60000)}
const numbers=new Intl.NumberFormat('zh-CN',{maximumFractionDigits:2}),counts=new Intl.NumberFormat('zh-CN',{maximumFractionDigits:0}),percent=new Intl.NumberFormat('zh-CN',{style:'percent',maximumFractionDigits:2})
const currency=new Intl.NumberFormat('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2})
export const money=(value:number|null|undefined)=>value==null?'—':currency.format(value)
export const num=(value:number|null|undefined,count=false)=>value==null?'—':(count?counts:numbers).format(value)
export const pct=(value:number|null|undefined)=>value==null?'暂无数据':percent.format(Math.abs(value))
export const directedPct=(value:number|null|undefined)=>value==null?'暂无数据':`${value>0?'↑ ':value<0?'↓ ':''}${pct(value)}`
export function compare(summary:Summary,type:BusinessType,yoy=false){return type==='rights_product'?(yoy?summary.countYoyRate:summary.countPeriodRate):(yoy?summary.amountYoyRate:summary.amountPeriodRate)}
export function niceMax(values:(number|null|undefined)[]){const maximum=Math.max(0,...values.filter((x):x is number=>typeof x==='number'&&Number.isFinite(x)));if(!maximum)return 1;const target=maximum*1.15,power=10**Math.floor(Math.log10(target));return Math.ceil(target/power)*power}



export function distributorComparisons(data:Dashboard|undefined){return new Map((data?.distributorMonthlyRows||[]).filter(row=>row.period===data?.monthly.latestPeriod).map(row=>[row.distributor,row]))}
