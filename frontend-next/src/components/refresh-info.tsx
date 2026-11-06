import {useQueries} from '@tanstack/react-query'
import {businessTypes,getOverview,labels,type BusinessType} from '../api'
const routeTypes:Record<string,BusinessType>={'/rights':'rights_product','/qinghai':'qinghai_topup','/micro':'micro_topup','/manager':'manager_topup'}
export function shortTimestamp(value:string|undefined){return value?value.replace('T',' ').slice(5,16):''}
export function RefreshInfo({path}:{path:string}){
 const types=routeTypes[path]?[routeTypes[path]]:path==='/'||path==='/business'?[...businessTypes]:[]
 const queries=useQueries({queries:types.map(type=>({queryKey:['overview',type],queryFn:({signal}:{signal:AbortSignal})=>getOverview(signal,type)}))})
 const data=queries.flatMap((q,i)=>q.data?.[types[i]]?[q.data[types[i]]!]:[])
 const latest=data.map(d=>d.daily.latestPeriod).sort().at(-1),sync=data.map(d=>d.syncUpdatedAt).filter((v):v is string=>Boolean(v)).sort().at(-1)
 if(!types.length)return null
 return <div className="refresh-info" title={data.map(d=>`${labels[d.businessType]}：业务截至 ${d.daily.latestPeriod}${d.syncUpdatedAt?'；同步 '+d.syncUpdatedAt:''}`).join('\n')}><span>最新业务日 {latest||'—'}</span>{sync&&<small>同步 {shortTimestamp(sync)}</small>}</div>
}
