import {expect,it} from 'vitest'
import {financeTab,isReactFinance,financeTabs} from './finance-routes'

it('keeps the upstream/downstream/statements/preview tabs',()=>{
 expect(financeTabs.map(t=>t.value)).toEqual(['upstream','downstream','statements','preview'])
})

it('defaults to upstream and routes everything through the iframe',()=>{
 expect(financeTab('upstream')).toBe('upstream')
 expect(financeTab('downstream')).toBe('downstream')
 expect(financeTab('statements')).toBe('statements')
 expect(financeTab('preview')).toBe('preview')
 expect(financeTab('unknown')).toBe('upstream')
 expect(isReactFinance(financeTab('upstream'))).toBe(false)
})
