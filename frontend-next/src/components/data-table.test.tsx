import {describe,it,expect} from 'vitest'
import {renderToStaticMarkup} from 'react-dom/server'
import {DataTable} from './data-table'

type Row={month:string,amount:number}
const columns=[
 {accessorKey:'month',header:'业务月份'},
 {accessorKey:'amount',header:'金额'},
 {id:'select',header:()=><input type="checkbox" aria-label="全选"/>},
]

describe('数据表格语义',()=>{
 it('表头暴露 aria-sort 与列名排序说明',()=>{
  const html=renderToStaticMarkup(<DataTable<Row> data={[{month:'2026-09',amount:1}]} columns={columns}/>)
  expect(html).toContain('scope="col"')
  expect(html).toContain('aria-sort="none"')
  expect(html).toContain('aria-label="按业务月份排序"')
  expect((html.match(/aria-sort=/g)||[]).length).toBe(2)
 })
 it('函数型表头不渲染排序按钮，也不产生乱码说明',()=>{
  const html=renderToStaticMarkup(<DataTable<Row> data={[]} columns={columns}/>)
  expect(html).not.toContain('=>')
  expect(html).toContain('全选')
 })
})
