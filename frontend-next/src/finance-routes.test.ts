import {expect,it} from 'vitest'
import {financeTab,isReactFinance} from './finance-routes'

it('assigns each finance tab to one renderer',()=>{
 expect(['todo','documents','versions'].map(tab=>isReactFinance(financeTab(tab)))).toEqual([true,true,true])
 expect(['upstream','downstream','statements'].map(tab=>isReactFinance(financeTab(tab)))).toEqual([false,false,false])
 expect(financeTab('unknown')).toBe('todo')
})
