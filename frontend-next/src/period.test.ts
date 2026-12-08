import {beforeEach,expect,it} from 'vitest'
import {moduleKey,periodForPath,rememberPeriod,storedPeriod} from './period'

class MemoryStorage {
  private store = new Map<string, string>()
  getItem(key: string) { return this.store.has(key) ? this.store.get(key)! : null }
  setItem(key: string, value: string) { this.store.set(key, value) }
  removeItem(key: string) { this.store.delete(key) }
  clear() { this.store.clear() }
}

beforeEach(() => {
  Object.defineProperty(globalThis, 'localStorage', {value: new MemoryStorage(), configurable: true})
})

it('maps routes to their own module key', () => {
  expect(moduleKey('/rights')).toBe('/rights')
  expect(moduleKey('/rights/x')).toBe('/rights')
  expect(moduleKey('/qinghai')).toBe('/qinghai')
  expect(moduleKey('/micro')).toBe('/micro')
  expect(moduleKey('/manager')).toBe('/manager')
  expect(moduleKey('/finance')).toBe('default')
  expect(moduleKey('/')).toBe('default')
})

it('remembers a month per module without leaking to others', () => {
  rememberPeriod('/qinghai', {year: '2026', month: '2026-10'})
  expect(storedPeriod('/qinghai')).toEqual({year: '2026', month: '2026-10'})
  expect(storedPeriod('/micro')).toEqual({})
  expect(storedPeriod('/rights')).toEqual({})
})

it('carries the current period only inside the same module', () => {
  rememberPeriod('/micro', {year: '2026', month: '2026-09'})
  const current = {year: '2026', month: '2026-10'}
  expect(periodForPath('/qinghai', current, '/qinghai')).toEqual({year: '2026', month: '2026-10'})
  expect(periodForPath('/micro', current, '/qinghai')).toEqual({year: '2026', month: '2026-09'})
  expect(periodForPath('/rights', current, '/qinghai')).toEqual({})
})
