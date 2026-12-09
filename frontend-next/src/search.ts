import {configurationTabs} from './configuration-routes'
import {financeTabs} from './finance-routes'

/** 权益产品页签（与 rights 页面内部 tab 保持一致）。 */
const rightsTabs=['overview','refund','retention','profit']
/** 迁移期间的新版页面：与旧看板并排对比用 */
const rightsPreviewTabs=['overview2','refund2']
/** 话费类页面页签。 */
const topupTabs=['month','year']

/** 允许出现在 URL 里的页签：各处页面定义合并而来，新增页签不必再改这里。 */
export const allowedTabs=new Set<string>([
 ...rightsTabs,...rightsPreviewTabs,...topupTabs,
 ...financeTabs.map(tab=>tab.value),
 ...configurationTabs.map(tab=>tab.value),
])

export function normalizeSearch(s:Record<string,unknown>):{year?:string,month?:string,tab?:string,entity?:string,owner?:string}{
 const month=typeof s.month==='string'&&/^\d{4}-(0[1-9]|1[0-2])$/.test(s.month)?s.month:undefined;
 const rawYear=typeof s.year==='number'&&Number.isInteger(s.year)?String(s.year):s.year;
 return {owner:typeof s.owner==='string'&&s.owner.trim().length>0&&s.owner.length<=50?s.owner:undefined,entity:typeof s.entity==='string'?s.entity.slice(0,200):undefined,month,year:month?.slice(0,4)||(typeof rawYear==='string'&&/^\d{4}$/.test(rawYear)?rawYear:undefined),tab:typeof s.tab==='string'&&allowedTabs.has(s.tab)?s.tab:undefined}
}
