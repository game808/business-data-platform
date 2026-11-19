export function normalizeSearch(s:Record<string,unknown>):{year?:string,month?:string,tab?:string,entity?:string,owner?:string}{
 const month=typeof s.month==='string'&&/^\d{4}-(0[1-9]|1[0-2])$/.test(s.month)?s.month:undefined;
 const rawYear=typeof s.year==='number'&&Number.isInteger(s.year)?String(s.year):s.year;
 return {owner:typeof s.owner==='string'&&['邱桂','曾园','张旭东','张旭腾','陈哲','unassigned'].includes(s.owner)?s.owner:undefined,entity:typeof s.entity==='string'?s.entity.slice(0,200):undefined,month,year:month?.slice(0,4)||(typeof rawYear==='string'&&/^\d{4}$/.test(rawYear)?rawYear:undefined),tab:typeof s.tab==='string'&&['overview','month','year','rights','downstream','penalties','micro','qinghai','manager','allocation','history','settlement','refund','retention','todo','upstream','documents','statements','versions','profit'].includes(s.tab)?s.tab:undefined}
}
