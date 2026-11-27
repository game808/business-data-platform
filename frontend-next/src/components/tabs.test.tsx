import {describe,it,expect} from 'vitest'
import {renderToStaticMarkup} from 'react-dom/server'
import {Tabs} from './ui'

const items=[{value:'month',label:'月度明细'},{value:'year',label:'年度趋势'}]

describe('视图切换',()=>{
 it('用 aria-pressed 分段按钮，不产生悬空的 tabpanel 引用',()=>{
  const html=renderToStaticMarkup(<Tabs value="month" onValueChange={()=>{}} items={items}/>)
  expect(html).toContain('role="group"')
  expect(html).toContain('aria-label="业务视图"')
  expect(html).toContain('aria-pressed="true"')
  expect(html).toContain('aria-pressed="false"')
  expect(html).toContain('data-state="active"')
  expect(html).not.toContain('aria-controls')
  expect(html).not.toContain('role="tab')
 })
})
