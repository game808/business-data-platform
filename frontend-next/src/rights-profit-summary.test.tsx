import {describe,it,expect,vi} from 'vitest'
import {renderToStaticMarkup} from 'react-dom/server'

const state=vi.hoisted(()=>({current:{} as Record<string,unknown>}))
vi.mock('@tanstack/react-query',()=>({useQuery:()=>state.current}))
import RightsProfitSummary from './rights-profit-summary'

describe('首页权益卡',()=>{
 it('读取失败时给出重新加载入口',()=>{
  state.current={isPending:false,isError:true,error:Error('统计读取失败'),refetch:()=>{}}
  const html=renderToStaticMarkup(<RightsProfitSummary year="2026"/>)
  expect(html).toContain('role="alert"')
  expect(html).toContain('读取失败')
  expect(html).toContain('重新加载')
 })
})
