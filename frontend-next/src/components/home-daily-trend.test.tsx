import {it,expect} from 'vitest'
import {renderToStaticMarkup} from 'react-dom/server'
import HomeDailyTrend,{homeMonthDays} from './home-daily-trend'
import type {Dashboard} from '../api'

const data={
 businessType:'micro_topup',
 daily:{latestPeriod:'2026-11-04'},
 monthly:{latestPeriod:'2026-11'},
 currentMonthDailyRows:[
  {period:'2026-10-31',amount:99,count:1},
  {period:'2026-11-01',amount:500,count:10,profit:20},
  {period:'2026-11-02',amount:0,count:0,profit:0},
  {period:'2026-11-04',amount:800,count:20,profit:40},
  {period:'2026-11-05',amount:100,count:1},
 ],
} as Dashboard

it('shows daily values for the displayed month through its latest available day',()=>{
 expect(homeMonthDays(data).map(day=>day.row?.amount??null)).toEqual([500,0,null,800])
 const html=renderToStaticMarkup(<HomeDailyTrend data={data}/>)
 expect(html).toContain('2026-11-01：500.00 元')
 expect(html).toContain('2026-11-03：暂无数据')
 expect(html).toContain('4日')
 expect(html).not.toContain('2026-11-05')
})

it('aggregates rights channels for one product while preserving dates without data',()=>{
 const rights={...data,businessType:'rights_product',rightsDailyFilterRows:[
  {period:'2026-11-01',product:'产品甲',count:3},
  {period:'2026-11-01',product:'产品甲',count:5},
  {period:'2026-11-01',product:'产品乙',count:2},
 ]} as Dashboard
 expect(homeMonthDays(rights,'产品甲').map(day=>day.row?.count??null)).toEqual([8,0,null,0])
 const html=renderToStaticMarkup(<HomeDailyTrend data={rights}/>)
 expect(html).toContain('每日趋势产品')
 expect(html).toContain('2026-11-01：10 笔')
 expect(html.match(/class="home-year-line"/g)).toHaveLength(1)
})

it('shows a clear empty state without plotting invented values',()=>{
 expect(renderToStaticMarkup(<HomeDailyTrend data={{...data,currentMonthDailyRows:[]}}/>)).toContain('暂无每日趋势数据')
})

it('gives each daily chart a single keyboard stop with arrow navigation',()=>{
 const html=renderToStaticMarkup(<HomeDailyTrend data={data}/>)
 expect(html.match(/tabindex="0"/g)||[]).toHaveLength(1)
 expect(html.match(/tabindex="-1"/g)||[]).toHaveLength(3)
 expect(html).toContain('可用左右方向键逐日查看')
})
