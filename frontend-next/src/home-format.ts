import {money} from './api'
const tenThousands=new Intl.NumberFormat('zh-CN',{minimumFractionDigits:1,maximumFractionDigits:1})
export function homeMoney(value:number|null|undefined,unit?:'元'|'万元'){if(value===0)return {value:money(0),unit:'元',exact:'0 元'};return value!=null&&(unit?unit==='万元':Math.abs(value)>=100_000)?{value:tenThousands.format(value/10_000),unit:'万元',exact:money(value)+' 元'}:{value:money(value),unit:'元',exact:value==null?'暂无金额数据':money(value)+' 元'}}
export function isDataBehind(date:string,latest:string|undefined){if(!latest)return false;const day=(s:string)=>/^\d{4}-\d{2}-\d{2}$/.test(s)?Date.parse(s+'T00:00:00Z'):NaN;const difference=day(latest)-day(date);return Number.isFinite(difference)&&difference>=3*86_400_000}

export function moneyGroupUnit(values:(number|null|undefined)[]):'元'|'万元'{const amounts=values.filter((v):v is number=>v!=null&&Number.isFinite(v)).map(Math.abs);return amounts.some(v=>v>=100_000)&&amounts.every(v=>v===0||v>=1000)?'万元':'元'}
