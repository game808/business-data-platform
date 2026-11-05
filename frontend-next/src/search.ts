export function normalizeSearch(s:Record<string,unknown>):{year?:string,month?:string,tab?:string,entity?:string}{
 const month=typeof s.month==='string'&&/^\d{4}-(0[1-9]|1[0-2])$/.test(s.month)?s.month:undefined;
 const rawYear=typeof s.year==='number'&&Number.isInteger(s.year)?String(s.year):s.year;
 return {entity:typeof s.entity==='string'?s.entity.slice(0,200):undefined,month,year:typeof rawYear==='string'&&/^\d{4}$/.test(rawYear)?rawYear:month?.slice(0,4),tab:typeof s.tab==='string'&&['month','rights','downstream','penalties','micro','qinghai','manager','allocation','history','settlement','refund','retention','todo','upstream','documents','statements','versions','profit'].includes(s.tab)?s.tab:undefined}
}
