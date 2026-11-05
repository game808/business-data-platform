import {describe,it,expect} from 'vitest'
import {validateFile,historyTargets,affectedGroups,groupIdsToDatasetIds,type MonthlyGroup} from './data-api'
const group=(groupId:string,ids:string[])=>({groupId,datasetIds:ids} as MonthlyGroup)
describe('Data management safeguards',()=>{
 it('rejects unsupported, empty and over-limit files before starting upload',()=>{expect(()=>validateFile({name:'file.xls',size:1})).toThrow('XLSX');expect(()=>validateFile({name:'file.xlsx',size:0})).toThrow('文件为空');expect(()=>validateFile({name:'file.csv',size:101*1024*1024})).toThrow('100MB');expect(()=>validateFile({name:'ALL.XLSX',size:100*1024*1024})).not.toThrow()})
 it('deduplicates file identifiers across monthly groups',()=>{expect(groupIdsToDatasetIds([group('a',['1','2']),group('b',['2','3'])],['a','b'])).toEqual(['1','2','3'])})
 it('shows every other month affected by shared source file deletion',()=>{const groups=[group('aug',['shared']),group('sep',['shared','new']),group('oct',['other'])];expect(affectedGroups(groups,['aug']).map(g=>g.groupId)).toEqual(['sep']);expect(affectedGroups(groups,['aug','sep'])).toEqual([])})
})

it('opens mixed top-up months in either business and keeps observation months separate from booking months',()=>{expect(historyTargets('topup_total','2026-09').map(t=>t.path)).toEqual(['/qinghai','/micro']);expect(historyTargets('rights_retention','2026-09')[0].search).toEqual({year:'2026',tab:'retention'});expect(historyTargets('micro_topup','2026-09')[0].search).toEqual({year:'2026',month:'2026-09'})})
