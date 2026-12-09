import {expect,it} from 'vitest'
import {productLabel} from './rights-profit-summary'

it('derives a short label from region and product name without hardcoding', () => {
  expect(productLabel('示例移动-甲乙联合会员')).toBe('示例·甲乙')
  expect(productLabel('示例电信-丙丁随心行')).toBe('示例·丙丁')
  expect(productLabel('无横线产品')).toBe('无横线产品')
})
