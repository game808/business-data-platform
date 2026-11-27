import {useEffect,useId,useRef,useState,type CSSProperties,type KeyboardEvent} from 'react'
import {createPortal} from 'react-dom'
import {money,num,type Dashboard,type PeriodRow} from '../api'

export function homeMonthDays(data:Dashboard,product=''){
 const month=data.monthly.latestPeriod
 const field=data.businessType==='rights_product'?'count':'amount'
 const totals=new Map((data.currentMonthDailyRows||[])
  .filter(row=>row.period.startsWith(month+'-')&&row.period<=data.daily.latestPeriod&&Number.isFinite(row[field]))
  .map(row=>[row.period,row]))
 const productCounts=new Map<string,number>()
 if(product){
  for(const row of data.rightsDailyFilterRows||[]){
   if(row.product===product&&totals.has(row.period)){
    productCounts.set(row.period,(productCounts.get(row.period)??0)+row.count)
   }
  }
 }
 const lastDate=[...totals.keys()].sort().at(-1)
 if(!lastDate)return []
 return Array.from({length:Number(lastDate.slice(-2))},(_,i)=>{
  const period=month+'-'+String(i+1).padStart(2,'0')
  const total=totals.get(period)
  return {period,row:total?(product?{period,count:productCounts.get(period)??0}:total):null}
 })
}

export default function HomeDailyTrend({data,pickerTarget}:{data:Dashboard;pickerTarget?:HTMLElement|null}){
 const revealId=useId()
 const host=useRef<HTMLDivElement>(null)
 const [visible,setVisible]=useState(false)
 const [active,setActive]=useState<number|null>(null)
 const [cursor,setCursor]=useState(0)
 const pointRefs=useRef<(SVGRectElement|null)[]>([])
 const [product,setProduct]=useState('')
 const month=data.monthly.latestPeriod
 const count=data.businessType==='rights_product'
 const field=count?'count':'amount'
 const metric=count?'办理量':'充值金额'
 const products=count?[...new Set((data.rightsDailyFilterRows||[])
  .filter(row=>row.period.startsWith(month+'-')&&row.period<=data.daily.latestPeriod)
  .map(row=>row.product))].sort():[]
 const chosen=products.includes(product)?product:''
 const days=homeMonthDays(data,chosen)
 const values=days.map(day=>day.row?.[field]??null)
 const signature=JSON.stringify([month,chosen,values])
 const initial=useRef(signature)
 const duration=signature===initial.current?2200:1600
 useEffect(()=>{
  const node=host.current
  if(!node)return
  if(typeof IntersectionObserver==='undefined'){setVisible(true);return}
  const observer=new IntersectionObserver(entries=>{
   if(entries.some(entry=>entry.isIntersecting)){setVisible(true);observer.disconnect()}
  },{threshold:.05})
  observer.observe(node)
  return()=>observer.disconnect()
 },[])

 const numericValues=values.filter((value):value is number=>value!==null)
 const min=Math.min(0,...numericValues),max=Math.max(1,...numericValues)
 const slot=520/Math.max(days.length,1)
 const x=(i:number)=>(i+.5)*slot
 const y=(row:PeriodRow)=>102-((row[field]??0)-min)/(max-min)*78
 const segments: {x:number;y:number}[][]=[]
 let segment: {x:number;y:number}[]|undefined
 days.forEach(({row},i)=>{
  if(!row){segment=undefined;return}
  if(!segment){segment=[];segments.push(segment)}
  segment.push({x:x(i),y:y(row)})
 })
 const linePath=(points: {x:number;y:number}[])=>points.map((point,i)=>(i?'L':'M')+point.x+' '+point.y).join(' ')
 const path=segments.map(linePath).join(' ')
 const areaPath=segments.filter(points=>points.length>1).map(points=>
  linePath(points)+' L'+points[points.length-1].x+' 102 H'+points[0].x+' Z'
 ).join(' ')
 const tickCount=Math.min(5,days.length)
 const tickIndices=new Set(Array.from({length:tickCount},(_,i)=>tickCount===1?0:Math.round(i*(days.length-1)/(tickCount-1))))
 const selected=active===null?null:days[active]
 const valueText=(row:PeriodRow)=>count?num(row.count,true)+' 笔':money(row.amount)+' 元'
 const firstWithData=Math.max(0,days.findIndex(day=>day.row))
 useEffect(()=>{setCursor(firstWithData)},[signature])
 function moveTo(index:number){
  const next=Math.min(Math.max(index,0),Math.max(days.length-1,0))
  setCursor(next);setActive(next)
  pointRefs.current[next]?.focus()
 }
 function onDayKeyDown(event:KeyboardEvent<SVGRectElement>,index:number){
  const target=event.key==='ArrowRight'?index+1:event.key==='ArrowLeft'?index-1:event.key==='Home'?0:event.key==='End'?days.length-1:null
  if(target===null)return
  event.preventDefault()
  moveTo(target)
 }

 const picker=products.length>0?<div className="home-product-picker">
   <select aria-label="每日趋势产品" value={chosen} onChange={event=>{setProduct(event.target.value);setActive(null)}}>
    <option value="">全部产品 · 总办理量</option>
    {products.map(name=><option key={name} value={name}>{name}</option>)}
   </select>
  </div>:null

 return <div ref={host} className="home-year-trend" role="group" aria-label={month+' 每日'+metric+'趋势，可用左右方向键逐日查看'}>
  {pickerTarget?createPortal(picker,pickerTarget):pickerTarget===undefined?picker:null}
  {days.length===0?<p className="muted">暂无每日趋势数据</p>:<>
   <svg key={signature} viewBox="0 0 520 112" preserveAspectRatio="none" className={visible?'home-year-svg playing':'home-year-svg'} style={{'--chart-duration':duration+'ms'} as CSSProperties} onPointerLeave={()=>setActive(null)}>
    <title>{month+' 每日'+metric+'，缺少数据的日期留空'}</title>
    {[50,76].map(lineY=><line key={lineY} x1="8" x2="512" y1={lineY} y2={lineY} className="home-year-grid" vectorEffect="non-scaling-stroke"/>)}
    <defs>
     <clipPath id={revealId}><rect className="home-trend-reveal" width="520" height="112"/></clipPath>
     <linearGradient id={revealId+'-area'} gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="24" y2="102">
      <stop offset="0%" className="home-year-area-stop" stopOpacity={0.1}/>
      <stop offset="100%" className="home-year-area-stop" stopOpacity={0}/>
     </linearGradient>
    </defs>
    <g clipPath={`url(#${revealId})`}>
     {areaPath&&<path d={areaPath} fill={`url(#${revealId}-area)`} />}
     <path d={path} className="home-year-line" vectorEffect="non-scaling-stroke"/>
     {days.map(({period,row},i)=>row&&<g key={period} className="home-year-point">
      <path d={'M'+x(i)+' '+y(row)+'h0'} vectorEffect="non-scaling-stroke"/>
      <path d={'M'+x(i)+' '+y(row)+'h0'} vectorEffect="non-scaling-stroke"/>
     </g>)}
    </g>
    {days.map(({period,row},i)=><g key={period}>
     <rect ref={node=>{pointRefs.current[i]=node}} x={i*slot} y="10" width={slot} height="102" fill="transparent" tabIndex={i===cursor?0:-1} role="img" aria-label={period+'：'+(row?valueText(row):'暂无数据')} onPointerEnter={()=>setActive(i)} onFocus={()=>{setActive(i);setCursor(i)}} onBlur={()=>setActive(null)} onKeyDown={event=>onDayKeyDown(event,i)}/>
    </g>)}
   </svg>
   <div className="home-year-months" aria-hidden="true" style={{gridTemplateColumns:'repeat('+days.length+',minmax(0,1fr))'}}>
    {days.map(({period},i)=><span key={period}>{tickIndices.has(i)?i+1+'日':''}</span>)}
   </div>
   {selected&&<div className="home-year-tooltip" role="status" style={{left:'50%'}}>
    <strong>{selected.period}</strong>
    {chosen&&<span>{chosen}</span>}
    {selected.row?<>
     <span>{metric}：{valueText(selected.row)}</span>
     {!count&&<span>充值笔数：{num(selected.row.count,true)} 笔</span>}
     {data.businessType==='micro_topup'&&<span>当日利润：{money(selected.row.profit)} 元</span>}
    </>:<span>暂无数据</span>}
   </div>}
  </>}
 </div>
}
