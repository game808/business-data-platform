import {expect,it} from 'vitest'
import {allowedTabs,normalizeSearch} from './search'
import {configurationTabs} from './configuration-routes'
import {financeTabs} from './finance-routes'

it('keeps every tab that a page actually defines', () => {
  const tabs=[...configurationTabs.map(tab=>tab.value),...financeTabs.map(tab=>tab.value),'overview','refund','retention','profit','month','year']
  for(const tab of tabs){
    expect(allowedTabs.has(tab)).toBe(true)
    expect(normalizeSearch({tab}).tab).toBe(tab)
  }
})

it('drops unknown tabs and invalid months', () => {
  expect(normalizeSearch({tab:'unknown-tab'}).tab).toBeUndefined()
  expect(normalizeSearch({month:'2026-13'}).month).toBeUndefined()
  expect(normalizeSearch({month:'2026-11',tab:'forecast'})).toEqual({month:'2026-11',year:'2026',tab:'forecast'})
})
