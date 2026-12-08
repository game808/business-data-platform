import type {WorksheetRow} from '../rights-profit-model'

const money=(value:number)=>Math.round(value).toLocaleString('zh-CN')

type Item={label:string,value:number}

/** 利润归因瀑布图：收入 → 逐项成本 → 利润，用 SVG 手绘，无额外依赖。 */
export default function ProfitWaterfall({row,items}:{row:WorksheetRow,items:Item[]}){
  const income=row.income
  if(income==null||row.profit==null)return <p>该月费用或收入待补齐，无法展开归因。</p>
  const steps:Item[]=[{label:'收入',value:income},...items.filter(item=>item.value!==0).map(item=>({label:item.label,value:-Math.abs(item.value)})),{label:'利润',value:row.profit}]
  const width=760,height=260,padding={top:24,right:16,bottom:44,left:56}
  const plotWidth=width-padding.left-padding.right,plotHeight=height-padding.top-padding.bottom
  let running=0
  const bars=steps.map((step,index)=>{
    const isTotal=index===0||index===steps.length-1
    const start=running
    const end=isTotal?step.value:running+step.value
    running=isTotal?step.value:end
    return {label:step.label,value:step.value,start:Math.min(start,end),end:Math.max(start,end),isTotal,at:running}
  })
  const max=Math.max(...bars.map(bar=>Math.max(Math.abs(bar.start),Math.abs(bar.end))),1)
  const scale=(value:number)=>plotHeight-(Math.abs(value)/max)*plotHeight
  const slot=plotWidth/bars.length,barWidth=Math.min(64,slot*0.6)
  const zeroY=padding.top+plotHeight
  return (
    <div className="profit-waterfall" role="img" aria-label={`${row.month} 利润归因：收入 ${money(income)} 元，经 ${items.length} 项成本后利润 ${money(row.profit)} 元`}>
      <svg viewBox={`0 0 ${width} ${height}`} width="100%" height="100%" preserveAspectRatio="xMidYMid meet">
        <line x1={padding.left} y1={zeroY} x2={width-padding.right} y2={zeroY} stroke="var(--line)" />
        {bars.map((bar,index)=>{
          const x=padding.left+index*slot+(slot-barWidth)/2
          const top=scale(bar.end)
          const bottom=scale(bar.start)
          const tone=bar.isTotal?(bar.value>=0?'profit-positive':'profit-negative'):bar.value>=0?'waterfall-up':'waterfall-down'
          return (
            <g key={bar.label+index}>
              <rect x={x} y={top} width={barWidth} height={Math.max(1,bottom-top)} rx={3} className={tone} />
              {index>0&&!bar.isTotal&&<line x1={padding.left+(index-1)*slot+(slot+barWidth)/2} y1={scale(bars[index-1].at)} x2={x} y2={scale(bars[index-1].at)} stroke="var(--line)" strokeDasharray="3 3" />}
              <text x={x+barWidth/2} y={top-6} textAnchor="middle" className="waterfall-value">{money(bar.value)}</text>
              <text x={x+barWidth/2} y={height-14} textAnchor="middle" className="waterfall-label">{bar.label}</text>
            </g>
          )
        })}
      </svg>
    </div>
  )
}
