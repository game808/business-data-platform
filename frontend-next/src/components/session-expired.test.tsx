import {describe,it,expect} from 'vitest'
import {renderToStaticMarkup} from 'react-dom/server'
import {SessionExpired} from './session-expired'

describe('会话失效提示',()=>{
 it('说明未保存内容不会保留，并给出继续入口',()=>{
  const html=renderToStaticMarkup(<SessionExpired onContinue={()=>{}}/>)
  expect(html).toContain('登录已失效')
  expect(html).toContain('不会保留')
  expect(html).toContain('重新登录')
 })
})
