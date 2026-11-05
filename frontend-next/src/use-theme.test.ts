import {describe,it,expect} from 'vitest'
import {normalizeTheme,resolveTheme} from './use-theme'
describe('theme selection',()=>{
 it('uses the current system appearance only in system mode',()=>{
  expect(resolveTheme('system',true)).toBe('dark')
  expect(resolveTheme('system',false)).toBe('light')
  expect(resolveTheme('light',true)).toBe('light')
  expect(resolveTheme('dark',false)).toBe('dark')
 })
 it('recovers safely from missing or unsupported saved preferences',()=>{
  expect(normalizeTheme(null)).toBe('system')
  expect(normalizeTheme('unknown')).toBe('system')
  expect(normalizeTheme('dark')).toBe('dark')
 })
})
