export function normalizeSearch(s:Record<string,unknown>):{year?:string,month?:string,tab?:string,entity?:string,owner?:string}{
 const month=typeof s.month==='string'&&/^\d{4}-(0[1-9]|1[0-2])$/.test(s.month)?s.month:undefined;
 const rawYear=typeof s.year==='number'&&Number.isInteger(s.year)?String(s.year):s.year;
 return {owner:typeof s.owner==='string'&&s.owner.trim().length>0&&s.owner.length<=50?s.owner:undefined,entity:typeof s.entity==='string'?s.entity.slice(0,200):undefined,month,year:month?.slice(0,4)||(typeof rawYear==='string'&&/^\d{4}$/.test(rawYear)?rawYear:undefined),tab:typeof s.tab==='string'&&['overview','overview2','refund2','month','year','rights','downstream','penalties','micro','qinghai','manager','allocation','history','settlement','refund','retention','upstream','statements','preview','profit'].includes(s.tab)?s.tab:undefined}
}
