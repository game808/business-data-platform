import {useRouterState} from '@tanstack/react-router'
import {useQuery,keepPreviousData} from '@tanstack/react-query'
import {getDashboard,type BusinessType} from './api'

export const dashboardRoutes:Record<string,BusinessType>={
 '/rights':'rights_product','/qinghai':'qinghai_topup','/micro':'micro_topup','/manager':'manager_topup',
}
export function usePeriod(){
 return useRouterState({select:state=>state.location.search})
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
