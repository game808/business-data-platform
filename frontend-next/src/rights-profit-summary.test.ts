import {expect,it} from 'vitest'
import {productLabel,topProducts} from './rights-profit-summary'

it('derives a short label from region and product name without hardcoding', () => {
  expect(productLabel('示例移动-甲乙联合会员')).toBe('示例·甲乙')
  expect(productLabel('示例电信-丙丁随心行')).toBe('示例·丙丁')
  expect(productLabel('无横线产品')).toBe('无横线')
})

it('folds Hebei and shows the next four by income', () => {
  const items = [
    {label: '青海·石油', income: 61400, cost: 1, profit: 1, throughMonth: ''},
    {label: '山西·锦江', income: 374800, cost: 1, profit: 1, throughMonth: ''},
    {label: '山西·龙腾', income: 870800, cost: 1, profit: 1, throughMonth: ''},
    {label: '河北·高铁', income: 257600, cost: 1, profit: 1, throughMonth: ''},
    {label: '上海·航旅', income: 43400, cost: 1, profit: 1, throughMonth: ''},
    {label: '广西·龙腾', income: 333200, cost: 1, profit: 1, throughMonth: ''},
  ] as never
  expect(topProducts(items, 4).map(item => (item as {label: string}).label)).toEqual(['山西·龙腾', '山西·锦江', '广西·龙腾', '青海·石油'])
})

it('strips generic suffixes when the product name has no region separator', () => {
  expect(productLabel('青海中石油产品')).toBe('青海中石油')
  expect(productLabel('四川医保宝会员')).toBe('四川医保宝')
})
