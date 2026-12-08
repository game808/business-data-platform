import {expect,it} from 'vitest'
import {sortRows} from './sort-rows'

it('sorts numbers both directions and keeps missing values last',()=>{
  const rows=[{name:'a',rate:0.2},{name:'b',rate:null},{name:'c',rate:-0.1}]
  expect(sortRows(rows,row=>row.rate,'desc').map(row=>row.name)).toEqual(['a','c','b'])
  expect(sortRows(rows,row=>row.rate,'asc').map(row=>row.name)).toEqual(['c','a','b'])
})

it('sorts strings with locale compare',()=>{
  const rows=[{name:'乙'},{name:'甲'},{name:'丙'}]
  expect(sortRows(rows,row=>row.name,'asc').map(row=>row.name)).toEqual(['丙','甲','乙'])
})
