import {describe,it,expect,vi} from 'vitest'
import {renderToStaticMarkup} from 'react-dom/server'
import type {ReactNode} from 'react'

vi.mock('@tanstack/react-router',()=>({
 Link:({to,search:_search,children,...rest}:{to:string,search?:unknown,children?:ReactNode}&Record<string,any>)=><a href={to} {...rest}>{children}</a>,
}))
vi.mock('../period',()=>({usePeriod:()=>({year:'2026',month:'2026-11'}),periodForPath:()=>({year:'2026',month:'2026-11'})}))

import {Sidebar} from './sidebar'
import {TooltipProvider} from './ui'

const account={username:'admin',role:'admin' as const,enabled:true,sections:['/','/rights','/qinghai','/micro','/manager','/finance','/configuration','/upload','/history','/account']}

describe('侧栏收起状态',()=>{
 it('收起时用统一 Tooltip 承载菜单名，不再依赖原生 title',()=>{
  const store=new Map<string,string>([['sidebar-collapsed','1']])
  ;(globalThis as unknown as {localStorage:{getItem:(k:string)=>string|null,setItem:(k:string,v:string)=>void}}).localStorage={
    getItem:(key:string)=>store.get(key)??null,setItem:(key:string,value:string)=>{store.set(key,value)},
  }
  const html=renderToStaticMarkup(<TooltipProvider><Sidebar account={account} path="/" open={false} inert={false} name="管理员" onProfile={()=>{}} onLogout={()=>{}}/></TooltipProvider>)
  expect(html).toContain('is-collapsed')
  expect(html).toContain('aria-label="首页"')
  expect(html).not.toContain('title="首页"')
  expect(html).toContain('aria-label="业务看板"')
  expect(html).toContain('class="nav-item active"')
 })
})

it('keeps logout inside the avatar menu',()=>{
  const html=renderToStaticMarkup(<TooltipProvider><Sidebar account={{username:'admin',role:'admin',enabled:true,sections:['/']}} path="/" open={false} inert={false} name="管理员" onProfile={()=>{}} onLogout={()=>{}}/></TooltipProvider>)
  expect(html).toContain('aria-haspopup="menu"')
  expect(html).toContain('账号与退出登录')
})
