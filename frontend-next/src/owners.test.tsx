import {describe,it,expect,vi} from 'vitest'
import {renderToStaticMarkup} from 'react-dom/server'

const state=vi.hoisted(()=>({current:{} as Record<string,unknown>}))
vi.mock('@tanstack/react-query',()=>({useQuery:()=>state.current}))
import {useOwnerOptions} from './owners'

function Probe(){const options=useOwnerOptions();return <span>{options.micro_topup?.join(',')||'—'}</span>}

describe('负责人名单',()=>{
 it('由后端下发，前端不再自带名单',()=>{
  state.current={data:{preview:false,ownerOptions:{manager_topup:['甲','乙'],micro_topup:['甲','乙','丙']}}}
  expect(renderToStaticMarkup(<Probe/>)).toContain('甲,乙,丙')
 })
 it('后端未返回名单时为空，不猜测',()=>{
  state.current={data:{preview:false}}
  expect(renderToStaticMarkup(<Probe/>)).toContain('—')
 })
})
