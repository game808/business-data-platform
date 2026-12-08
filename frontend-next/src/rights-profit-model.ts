export type Cohort={product:string,cohortMonth:string,baseCount:number|null,stages:Record<string,{retainedCount:number|null,retentionMonth:string}>}
export const expenses=[['accountCost','工号成本'],['penalty','扣罚'],['unlockCost','破解成本'],['trafficCost','流量包成本'],['refundCost','退费成本'],['advertisingCost','投流成本'],['seatCost','坐席成本']] as const
export function productFinance(product:string){
 const sh=product.includes('上海'),sx=product.includes('山西'),gx=product.includes('广西'),hb=product.includes('河北')
 return {settlementMonths:sh?6:12,reward:sh||sx||gx,expenses:expenses.filter(([key])=>key==='accountCost'?sx||gx:key==='unlockCost'?sh||sx:key==='trafficCost'?sx:key==='seatCost'?sx||hb:true)}
}
export type Parameter='price'|'reward'|'newUsers'|'billable'|'retentionRate'|typeof expenses[number][0]
export type Inputs=Partial<Record<Parameter|`manual_${Parameter}`,number>>
export type ProductInputs=Record<string,Record<string,Inputs>>
export function shift(month:string,n:number){const [y,m]=month.split('-').map(Number),date=new Date(Date.UTC(y,m-1+n,1));return date.toISOString().slice(0,7)}
const round=(n:number)=>Math.round((n+Number.EPSILON)*100)/100
/** 预测退费口径：单用户每月退款额度（元）与可退月份上限 */
export const REFUND_MONTHLY_QUOTA=30
const REFUND_FORECAST_MONTHS=12
export type DownstreamCost={amount:number|null,source:string,knownAmount?:number,pendingItems?:{channel:string,label:string,quantity:number|null,missingPrice:boolean,missingQuantity:boolean}[]}
export type ActualRefund={amount:number|null,invalidAmountCount?:number}
export type DevelopmentCost={accountCost:number|null,unlockCost:number|null,eligibleCount:number|null,excludedCount:number}
export type RefundCohort={product:string,cohortMonth:string,stages:Record<string,{refundAmount:number,refundPhoneCount?:number,invalidAmountCount?:number}>}
export function worksheet(cohorts:Cohort[],product:string,year:string,latestMonth:string,inputs:Record<string,Inputs>,refunds:RefundCohort[]=[],refundAsOf:string|null=null,settlementPrices?:Record<string,{price:number|null,source:string}>,downstreamCosts?:Record<string,DownstreamCost>,developmentCosts?:Record<string,DevelopmentCost>,actualRefunds?:Record<string,ActualRefund>,forecastOptions?:{series?:ForecastSeries,firstMonth?:string}){
 const profile=productFinance(product),activeExpenses=profile.expenses,settlementMonths=profile.settlementMonths
 const selected=cohorts.filter(c=>c.product===product&&c.cohortMonth<=year+'-12'),months=selected.map(c=>c.cohortMonth).sort(),first=months[0]||year+'-01',last=shift(months.at(-1)||first,settlementMonths-1)
 const distance=(a:string,b:string)=>{const [y,m]=a.split('-').map(Number),[by,bm]=b.split('-').map(Number);return (by-y)*12+bm-m}
 const countAt=(c:Cohort,age:number)=>age===0?c.baseCount:Object.values(c.stages).find(s=>s.retentionMonth===shift(c.cohortMonth,age))?.retainedCount
 const cohortCounts=selected.map(c=>{const counts:(number|null)[]=[],actual:boolean[]=[];for(let age=0;age<settlementMonths;age++){
  const value=countAt(c,age);actual.push(value!=null)
  if(value!=null){counts.push(value);continue}
  const previous=counts[age-1],month=shift(c.cohortMonth,age),manual=inputs[month]?.manual_retentionRate??inputs[month]?.retentionRate
  // 预测填的是“占办理量的累计留存率”（M2=50% 表示第 2 个月还剩一半人），不是每月乘数，
  // 所以直接用办理量 × 该月留存率；没有再回溯到 65% 环比递减。
  const forecastRate=forecastOptions?.series?.retention?.[age]
  const forecastCount=forecastRate!=null&&c.baseCount!=null?Math.floor(c.baseCount*forecastRate/100):null
  const fallbackCount=previous!=null?Math.floor(previous*(manual!=null?manual/100:0.65)):null
  counts.push(manual!=null?fallbackCount:(forecastCount??fallbackCount))
 }return {cohort:c,counts,actual}})
 const refundDecay=0.5
 const refundCostFactor=1.1
 const refundCutoff=[refundAsOf||'',...Object.keys(actualRefunds||{})].sort().at(-1)||''
 const registeredRefundFor=(month:string):number|null=>{
  if(actualRefunds?.[month]){const amount=actualRefunds[month].amount;return amount==null?null:round(amount*refundCostFactor)}
  if(!refundCutoff||month>refundCutoff)return null
  if(actualRefunds)return 0
  let amount=0
  for(const cohort of refunds.filter(row=>row.product===product))for(const [key,stage] of Object.entries(cohort.stages)){
   if(shift(cohort.cohortMonth,Number(key.slice(1))-1)!==month)continue
    amount+=stage.refundAmount
  }
  return round(amount*refundCostFactor)
 }
 const forecastRefundBase=refundCutoff?registeredRefundFor(refundCutoff):null
 const observedMonths=selected.flatMap(c=>[...(c.baseCount!=null?[c.cohortMonth]:[]),...Object.values(c.stages).filter(stage=>stage.retainedCount!=null&&distance(c.cohortMonth,stage.retentionMonth)>=0&&distance(c.cohortMonth,stage.retentionMonth)<settlementMonths).map(stage=>stage.retentionMonth)])
 for(const c of refunds.filter(c=>c.product===product))for(const [key,stage] of Object.entries(c.stages)){const month=shift(c.cohortMonth,Number(key.slice(1))-1);if(!stage.invalidAmountCount&&month<=String(refundAsOf||''))observedMonths.push(month)}
 if(actualRefunds)observedMonths.push(...Object.keys(actualRefunds))
 const actualThroughMonth=observedMonths.filter(month=>month>=first&&month<=last).sort().at(-1)||''
 let cumulativeIncome:number|null=0,cumulativeProfit:number|null=0
 return Array.from({length:distance(first,last)+1},(_,index)=>{
  const month=shift(first,index),p=inputs[month]||{},sourceNewUsers=selected.filter(c=>c.cohortMonth===month).reduce((sum,c)=>sum+(c.baseCount||0),0),newUsers=p.manual_newUsers??sourceNewUsers
  let billable:number|null=0,actualUsers=0,estimatedUsers=0,actualBillingComplete=true,hasBillingObservation=false
  for(const item of cohortCounts){const age=distance(item.cohort.cohortMonth,month);if(age<0||age>=settlementMonths)continue
   if(!item.actual[age])actualBillingComplete=false
   else hasBillingObservation=true
   const value=item.counts[age];if(value==null)billable=null;else{if(billable!=null)billable+=value;if(item.actual[age])actualUsers+=value;else estimatedUsers+=value}

  }
  if(p.manual_newUsers!=null&&billable!=null)billable=Math.max(0,billable+newUsers-sourceNewUsers)
  if(p.manual_billable!=null)billable=p.manual_billable
  const refundForecast=!refundCutoff||month>refundCutoff
  const registeredRefund=registeredRefundFor(month)
  let refundCost=refundForecast?(forecastRefundBase!=null?round(forecastRefundBase*Math.pow(refundDecay,distance(refundCutoff,month))):null):registeredRefund
  if(refundForecast&&p.manual_refundCost!=null)refundCost=p.manual_refundCost
  if(refundForecast&&refundCost==null&&p.refundCost!=null)refundCost=p.refundCost
  const forecast=cohortCounts.some(item=>{const age=distance(item.cohort.cohortMonth,month);return age>=0&&age<settlementMonths&&!item.actual[age]})||refundForecast
  const historical=Object.entries(inputs).filter(([m])=>m<=month).sort(([a],[b])=>a.localeCompare(b)),latestValue=(key:keyof Inputs)=>historical.map(([,v])=>v[key]).filter((v):v is number=>v!=null).at(-1)
  const price=p.manual_price??(settlementPrices?(settlementPrices[month]?.price??undefined):(p.price??latestValue('price'))),reward=profile.reward?(p.manual_reward??p.reward??(month>latestMonth?0:undefined)):0
  const serviceIncome=billable==null||price==null?null:round(billable*price),income=serviceIncome==null||reward==null?null:round(serviceIncome+reward)
  let refundSourceNote:null|'forecast'=null
  if(refundForecast&&forecastOptions?.series?.refund){
   // 预测退费：对该月仍可能退订的各办理批次求和
   // 单用户退款 = 30 元/月 × 需退月数（办理月到退订月含两端，即办理后第 n 个月退订退 n 个月）
   let amount=0,used=false
   for(const item of selected){
    const age=distance(item.cohortMonth,month)+1
    if(age<1||age>REFUND_FORECAST_MONTHS)continue
    const rate=forecastOptions.series.refund[age-1]
    if(rate==null||!item.baseCount)continue
    amount+=item.baseCount*(rate/100)*REFUND_MONTHLY_QUOTA*age
    used=true
   }
   if(used){refundCost=round(amount);refundSourceNote='forecast'}
  }
  const refundSource=!refundForecast?'上传的实际退费登记金额×1.1':p.manual_refundCost!=null&&refundSourceNote!=='forecast'?'手动修改':refundSourceNote==='forecast'?'按预测退费率×办理量×30元×需退月数':refundCost!=null?'按实际退费逐月减半预估':'缺少实际退费基数'
  const effectiveCosts:Partial<Record<typeof expenses[number][0],number>>={...p,refundCost:refundCost??undefined}
  const downstream=downstreamCosts?.[month]
  if(downstreamCosts)effectiveCosts.advertisingCost=downstream?.amount??undefined
  const development=product.includes('山西')?developmentCosts?.[month]:undefined
  if(product.includes('山西')&&developmentCosts){effectiveCosts.accountCost=development?.accountCost??undefined;effectiveCosts.unlockCost=development?.unlockCost??undefined}
  for(const [key] of expenses)if(!activeExpenses.some(([active])=>active===key))effectiveCosts[key]=0
  // 真实月份若某项费用缺失、但参考月的该项明确为 0（结构性为零），按 0 补齐并在
  // missingNote 里说明；参考月非零的缺失仍保留为「待补」，不凭空外推真实月份。
  if(month<=latestMonth)for(const [key] of activeExpenses){
   if((product.includes('山西')&&developmentCosts&&(key==='accountCost'||key==='unlockCost'))||key==='refundCost'||(key==='advertisingCost'&&downstreamCosts)||effectiveCosts[key]!=null)continue
   const reference=historical.filter(([m,v])=>m<=latestMonth&&v[key]!=null).at(-1)
   if(reference&&reference[1][key]===0)effectiveCosts[key]=0
  }
  if(month>latestMonth)for(const [key] of activeExpenses){
   if((product.includes('山西')&&developmentCosts&&(key==='accountCost'||key==='unlockCost'))||key==='refundCost'||(key==='advertisingCost'&&downstreamCosts)||effectiveCosts[key]!=null)continue
   const reference=historical.filter(([m,v])=>m<=latestMonth&&v[key]!=null).at(-1)
   if(!reference)continue
   const [referenceMonth,values]=reference,amount=values[key]!
   if(key==='seatCost'||amount===0){effectiveCosts[key]=amount;continue}
   const acquisition=['accountCost','unlockCost','advertisingCost'].includes(key)
   let basis:number|null=0
   if(acquisition)basis=selected.filter(c=>c.cohortMonth===referenceMonth).reduce((sum,c)=>sum+(c.baseCount||0),0)
   else for(const item of cohortCounts){const age=distance(item.cohort.cohortMonth,referenceMonth);if(age<0||age>=settlementMonths)continue;const count=countAt(item.cohort,age);if(count==null){basis=null;break}basis!+=count}
   const target=acquisition?newUsers:billable
   if(basis&&target!=null)effectiveCosts[key]=round(amount/basis*target)
  }
  for(const [key] of activeExpenses)if(p[`manual_${key}`]!=null&&(key!=='refundCost'||refundForecast))effectiveCosts[key]=p[`manual_${key}`]
  const missing=activeExpenses.filter(([key])=>effectiveCosts[key]==null).map(([,label])=>label)
  const cost=missing.length?null:round(activeExpenses.reduce((sum,[key])=>sum+(effectiveCosts[key]||0),0))
  const actualPeriod=month<=actualThroughMonth
  const actualRefundCost=actualPeriod&&registeredRefund!=null?round(registeredRefund):null
  const actualReward=profile.reward?(p.manual_reward??p.reward):0
  const actualIncome=actualPeriod&&actualBillingComplete&&price!=null&&actualReward!=null?round(actualUsers*price+actualReward):null
  const actualExpenses=activeExpenses.map(([key])=>{
   if(key==='refundCost')return actualRefundCost
   const manual=p[`manual_${key}`];if(manual!=null)return manual
   if(key==='advertisingCost'&&downstreamCosts)return downstream?.amount
   if(product.includes('山西')&&developmentCosts&&(key==='accountCost'||key==='unlockCost'))return development?.[key]
   return p[key]
  })
  const actualCost=actualPeriod&&actualExpenses.every(value=>value!=null)?round(actualExpenses.reduce<number>((sum,value)=>sum+value!,0)):null
  const profit=income==null||cost==null?null:round(income-cost)
  cumulativeIncome=cumulativeIncome==null||income==null?null:round(cumulativeIncome+income)
  cumulativeProfit=cumulativeProfit==null||profit==null?null:round(cumulativeProfit+profit)
  return {month,forecast,refundDecay,actualPeriod,actualBillingComplete:actualBillingComplete&&hasBillingObservation,actualIncome,actualCost,actualRefundCost,newUsers,billable,actualUsers,estimatedUsers,refundCost,refundForecast,refundSource,development,downstreamSource:downstream?.source,effectiveCosts,price,reward,serviceIncome,income,cost,profit,cumulativeIncome,cumulativeProfit,margin:cumulativeIncome&&cumulativeProfit!=null?cumulativeProfit/cumulativeIncome:null,missing}
 })
}
export type WorksheetRow=ReturnType<typeof worksheet>[number]
export function profitSummary(rows:WorksheetRow[]){
 const total=(key:'income'|'cost')=>rows.length&&rows.every(row=>row[key]!=null)?round(rows.reduce((sum,row)=>sum+row[key]!,0)):null
 const income=total('income'),cost=total('cost'),last=rows.at(-1),profit=last?.cumulativeProfit??null
 let sawLoss=false,breakEven:string|null=null
 for(const row of rows){if(row.cumulativeProfit==null)break;if(row.cumulativeProfit<0)sawLoss=true;else if(sawLoss){breakEven=row.month;break}}
 return {income,cost,profit,margin:last?.margin??null,breakEven,initiallyProfitable:!!rows.length&&rows[0].cumulativeProfit!=null&&rows[0].cumulativeProfit>=0}
}
export function visibleProfitRows(rows:WorksheetRow[],hideTrailingZero:boolean){
 if(!hideTrailingZero)return rows
 let end=rows.length
 while(end>0){const row=rows[end-1];if(row.newUsers!==0||row.billable!==0||row.income!==0||row.cost!==0||row.profit!==0)break;end--}
 return rows.slice(0,end)
}

export function actualProfitSummary(rows:WorksheetRow[]){
 const registered=rows.filter(row=>row.actualPeriod),actual=registered.filter(row=>row.actualBillingComplete)
 const sum=(items:WorksheetRow[],key:'actualIncome'|'actualCost'|'actualRefundCost')=>items.length&&items.every(row=>row[key]!=null)?round(items.reduce((total,row)=>total+row[key]!,0)):null
 const income=sum(actual,'actualIncome'),cost=sum(actual,'actualCost'),refund=sum(registered,'actualRefundCost'),profit=income!=null&&cost!=null?round(income-cost):null
 const throughMonth=actual.at(-1)?.month||'',refundThroughMonth=registered.at(-1)?.month||''
 const pendingBillingMonths=registered.filter(row=>row.month<=throughMonth&&!row.actualBillingComplete).map(row=>row.month)
 return {income,cost,refund,profit,margin:income&&profit!=null?profit/income:null,throughMonth,refundThroughMonth,pendingBillingMonths}
}

export type ForecastSeries={retention:(number|null)[],refund:(number|null)[]}

/** 预测曲线平移：留存率/退费率各加 delta（百分点），结果裁剪到 0–100。 */
export function shiftForecast(series:ForecastSeries|undefined,retentionDelta:number,refundDelta:number):ForecastSeries|undefined{
 if(!series)return undefined
 const clamp=(value:number,delta:number)=>Math.max(0,Math.min(100,round(value+delta)))
 return {
  retention:(series.retention||[]).map(value=>value==null?null:clamp(value,retentionDelta)),
  refund:(series.refund||[]).map(value=>value==null?null:clamp(value,refundDelta)),
 }
}
export type BreakevenScenario={label:string,retentionDelta:number,refundDelta:number}
export const breakevenScenarios:BreakevenScenario[]=[
 {label:'基准（当前预测）',retentionDelta:0,refundDelta:0},
 {label:'留存 -5 pts',retentionDelta:-5,refundDelta:0},
 {label:'留存 +5 pts',retentionDelta:5,refundDelta:0},
 {label:'退费 -3 pts',retentionDelta:0,refundDelta:-3},
 {label:'退费 +3 pts',retentionDelta:0,refundDelta:3},
 {label:'最坏组合',retentionDelta:-5,refundDelta:3},
 {label:'最好组合',retentionDelta:5,refundDelta:-3},
]
/** 把多产品的月份利润合并，返回首次累计转正的月份与末年累计利润。 */
export function combinedBreakeven(rowsByProduct:WorksheetRow[][],months?:string[]){
 const all=[...new Set(rowsByProduct.flat().map(row=>row.month))].sort()
 const scope=months&&months.length?months:all
 let cumulative=0,sawAny=false,breakEven:string|null=null
 for(const month of scope){
  const parts=rowsByProduct.map(rows=>rows.find(row=>row.month===month))
  if(parts.every(part=>!part||part.profit==null))continue
  const profit=parts.reduce((sum,part)=>sum+(part&&part.profit!=null?part.profit:0),0)
  const previous=cumulative
  cumulative+=profit
  sawAny=true
  if(breakEven==null&&previous<0&&cumulative>=0)breakEven=month
 }
 return {breakEven,finalProfit:sawAny?round(cumulative):null}
}

/** 获取类成本：随新增办理量变化的费用，用于计算 CAC。 */
const ACQUISITION_KEYS = ['accountCost', 'advertisingCost', 'unlockCost', 'trafficCost']

export type UnitEconomics = {
  /** 单个新增办理的获取成本 */
  cac: number | null
  /** 单笔办理在结算期内带来的净收入（收入 − 退费成本） */
  ltv: number | null
  /** LTV ÷ CAC，≥3 通常认为健康 */
  ratio: number | null
  /** 从首个到期批次到累计转正相隔的月数 */
  paybackMonths: number | null
  totalNewUsers: number
  totalBookings: number
}

/**
 * 单位经济模型：CAC 用真实月份的新增与获取类成本计算；LTV 用整段结算期的
 * 收入减退费成本，再按办理量摊到单笔。数据不全时返回 null 而不是猜测。
 */
export function unitEconomics(rows: WorksheetRow[], breakEven: string | null): UnitEconomics {
  const actual = rows.filter(row => row.actualPeriod)
  const acquisition = actual.reduce((sum, row) => {
    let cost = 0
    let complete = true
    for (const key of ACQUISITION_KEYS) {
      const value = row.effectiveCosts[key as keyof typeof row.effectiveCosts]
      if (value == null) { complete = false; break }
      cost += value
    }
    return complete ? sum + cost : sum
  }, 0)
  const totalNewUsers = actual.reduce((sum, row) => sum + (row.newUsers ?? 0), 0)
  const completeAcquisition = actual.every(row =>
    ACQUISITION_KEYS.every(key => row.effectiveCosts[key as keyof typeof row.effectiveCosts] != null))
  const cac = completeAcquisition && totalNewUsers > 0 ? round(acquisition / totalNewUsers) : null

  const incomeRows = rows.filter(row => row.income != null && row.refundCost != null)
  const totalIncome = incomeRows.reduce((sum, row) => sum + (row.income ?? 0), 0)
  const totalRefund = incomeRows.reduce((sum, row) => sum + (row.refundCost ?? 0), 0)
  const totalBookings = totalNewUsers
  const ltv = totalBookings > 0 && incomeRows.length ? round((totalIncome - totalRefund) / totalBookings) : null

  const ratio = cac != null && ltv != null && cac > 0 ? round(ltv / cac) : null
  const firstMonth = rows[0]?.month
  const paybackMonths = breakEven && firstMonth
    ? monthIndex(breakEven) - monthIndex(firstMonth)
    : null
  return { cac, ltv, ratio, paybackMonths, totalNewUsers, totalBookings }
}

function monthIndex(month: string): number {
  const [year, value] = month.split('-').map(Number)
  return year * 12 + value
}
