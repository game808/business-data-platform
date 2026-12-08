import {it,expect,vi} from 'vitest'
import {renderToStaticMarkup} from 'react-dom/server'
vi.mock('@tanstack/react-router',()=>({useNavigate:()=>()=>{},useBlocker:()=>{}}))
vi.mock('./period',()=>({usePeriod:()=>({year:'2026'})}))
vi.mock('@tanstack/react-query',()=>({useQueryClient:()=>({setQueryData:()=>{}}),useQuery:()=>({data:{year:'2026',latestMonth:'2026-08',version:0,products:{},cohorts:[{product:'山西产品',cohortMonth:'2026-08',baseCount:100,stages:{}}],settlementPrices:{山西产品:{'2026-08':{price:20.25,source:'结算中心'}}},downstreamCosts:{山西产品:{'2026-08':{amount:null,knownAmount:12345.67,source:'结算中心',pendingItems:[{channel:'待定价渠道',label:'推广费',quantity:10,missingPrice:true,missingQuantity:false}]}}},shanxiDevelopmentCosts:{}},isPending:false,isError:false})}))
import {marginBand,marginClass} from './profit-thresholds'
import RightsProfit from './rights-profit'
it('shows numbers without input boxes before entering parameter editing',()=>{
 const html=renderToStaticMarkup(<RightsProfit readOnly={false}/>);
 expect(html).toContain('修改参数');expect(html).not.toContain('>保存参数</button>');expect(html).toContain('20.25');expect(html).not.toContain('type="number"');expect(html).not.toContain('>取消</button>')
})
it('keeps the parameter edit button disabled for read-only accounts',()=>{
 const html=renderToStaticMarkup(<RightsProfit readOnly/>);
 expect(html).toMatch(/<button[^>]*disabled=""[^>]*>修改参数/);expect(html).not.toContain('type="number"')
})

it('shows the cycle summary, a compact rules entry and the zero-month toggle',()=>{
 const html=renderToStaticMarkup(<RightsProfit readOnly={false}/>);
 for(const label of ['首次回本','实际收入','实际成本','实际累计盈利','实际利润率','实际退费','口径说明','隐藏尾随全零月份','单位：元'])expect(html).toContain(label)
 expect(html).not.toContain('每批真实新增从办理当月M1结算至M12')
 expect(html).not.toContain('盈亏趋势图')
 expect(html).not.toContain('利润归因瀑布图')
})

it('shows known downstream expenses with a pending-details control instead of hiding the whole amount',()=>{
 const html=renderToStaticMarkup(<RightsProfit readOnly={false}/>);
 expect(html).toContain('12,346');expect(html).toContain('待补 1 项');expect(html).toContain('profit-pending-cost')
})

it('labels KPI cards as actual figures rather than the full forecast cycle',()=>{const html=renderToStaticMarkup(<RightsProfit readOnly={false}/>);expect(html).toContain('实际经营数据汇总');expect(html).not.toContain('预估总收入');expect(html).not.toContain('预估总成本');expect(html).toContain('实际退费')})

it('classifies margin by fixed thresholds so colors mean the same across months',()=>{
  expect(marginBand(0.2)!.key).toBe('strong')
  expect(marginBand(0.05)!.key).toBe('healthy')
  expect(marginBand(-0.05)!.key).toBe('thin')
  expect(marginBand(-0.2)!.key).toBe('loss')
  expect(marginBand(-0.35)!.key).toBe('deep-loss')
  expect(marginBand(null)).toBeNull()
  expect(marginClass(0.2)).toContain('profit-margin-strong')
  expect(marginClass(-0.35)).toContain('profit-margin-deep-loss')
  expect(marginClass(null)).toContain('profit-margin-neutral')
})
