import {useRouterState} from '@tanstack/react-router'
import {useQuery,keepPreviousData} from '@tanstack/react-query'
import {getDashboard,type BusinessType} from './api'

export const dashboardRoutes:Record<string,BusinessType>={
 '/rights':'rights_product','/qinghai':'qinghai_topup','/micro':'micro_topup','/manager':'manager_topup',
}
const PERIOD_STORAGE_KEY = 'dashboard.module-period.v1'

/** 统计期间按模块各自记忆：权益、青海、小额、经理互不影响。 */
export function moduleKey(path: string): string {
 const match = Object.keys(dashboardRoutes).find(route => path === route || path.startsWith(route + '/'))
 return match || 'default'
}

type StoredPeriod = { year?: string, month?: string }

function readStoredPeriods(): Record<string, StoredPeriod> {
 if (typeof localStorage === 'undefined') return {}
 try {
  const raw = localStorage.getItem(PERIOD_STORAGE_KEY)
  const parsed = raw ? JSON.parse(raw) : null
  return parsed && typeof parsed === 'object' ? parsed as Record<string, StoredPeriod> : {}
 } catch {
  return {}
 }
}

export function storedPeriod(path: string): StoredPeriod {
 const value = readStoredPeriods()[moduleKey(path)]
 if (!value || typeof value !== 'object') return {}
 return { year: value.year || undefined, month: value.month || undefined }
}

/** 记录某模块最近选择的年月，供下次回到该模块时恢复。 */
export function rememberPeriod(path: string, period: StoredPeriod): void {
 if (typeof localStorage === 'undefined') return
 try {
  const all = readStoredPeriods()
  all[moduleKey(path)] = { year: period.year || undefined, month: period.month || undefined }
  localStorage.setItem(PERIOD_STORAGE_KEY, JSON.stringify(all))
 } catch {}
}

/** 目标页面的期间：同一模块沿用当前选择，跨模块只带对方自己记住的年月。 */
export function periodForPath(target: string, current: {year?: string, month?: string}, currentPath?: string): StoredPeriod {
 if (currentPath && moduleKey(currentPath) === moduleKey(target)) return { year: current.year, month: current.month }
 return storedPeriod(target)
}

export function usePeriod(){
 const search = useRouterState({select: state => state.location.search})
 const path = useRouterState({select: state => state.location.pathname})
 const stored = storedPeriod(path)
 // URL 显式指定的年月优先，其次才是该模块上次选择
 return { ...search, year: search.year || stored.year, month: search.month || stored.month }
}
export function useDashboard(type:BusinessType,year='',month='',owner=''){
 return useQuery({placeholderData:keepPreviousData,queryKey:owner?[type,year,month,owner]:[type,year,month],queryFn:({signal})=>getDashboard(type,year,signal,month,owner)})
}
export function currentFinanceMonth(){
 return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit'}).format(new Date())
}

export function useFinanceMonth(){
 const {year,month}=usePeriod(),current=currentFinanceMonth()
 return month||(year?year+'-'+current.slice(5):current)
}
