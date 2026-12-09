import {it,expect} from 'vitest'
import {normalizeSearch} from './search'
it('keeps numeric years parsed from links and derives the year from a month',()=>{expect(normalizeSearch({year:2025}).year).toBe('2025');expect(normalizeSearch({month:'2026-09'})).toMatchObject({month:'2026-09',year:'2026'});expect(normalizeSearch({year:'bad',month:'2026-13',tab:'<bad>'})).toEqual({year:undefined,month:undefined,tab:undefined})})

it('keeps the selected month and year consistent and accepts overview links',()=>{
 expect(normalizeSearch({year:'2025',month:'2026-09',tab:'overview'})).toMatchObject({year:'2026',month:'2026-09',tab:'overview'})
})

it('accepts owner names without a client-side roster',()=>{
 expect(normalizeSearch({owner:'新负责人'}).owner).toBe('新负责人')
 expect(normalizeSearch({owner:'unassigned'}).owner).toBe('unassigned')
 expect(normalizeSearch({owner:''}).owner).toBeUndefined()
 expect(normalizeSearch({owner:'x'.repeat(51)}).owner).toBeUndefined()
})
