import {useQueries} from '@tanstack/react-query'
import {isDataBehind} from '../home-format'
import {businessTypes,getOverview,labels,type BusinessType} from '../api'
import {dashboardRoutes} from '../period'
export function shortTimestamp(value:string|undefined){return value?value.replace('T',' ').slice(5,16):''}
export function RefreshInfo({path,homeTypes=businessTypes}:{path:string;homeTypes?:readonly BusinessType[]}){
 const types=dashboardRoutes[path]?[dashboardRoutes[path]]:path==='/'||path==='/business'?homeTypes:[]
 const queries=useQueries({queries:types.map(type=>({queryKey:['overview',type],queryFn:({signal}:{signal:AbortSignal})=>getOverview(signal,type)}))})
 const data=queries.flatMap((q,i)=>q.data?.[types[i]]?[q.data[types[i]]!]:[])
 const latest=data.map(d=>d.daily.latestPeriod).sort().at(-1),sync=data.map(d=>d.syncUpdatedAt).filter((v):v is string=>Boolean(v)).sort().at(-1)
 const lagging=data.filter(d=>isDataBehind(d.daily.latestPeriod,latest))
 if(!sync&&!lagging.length)return null
 return <div className="refresh-info">{sync&&<small>同步 {shortTimestamp(sync)}</small>}{lagging.length>0&&<span className="refresh-lag" role="status">数据滞后 · {lagging.map(d=>labels[d.businessType]).join("、")}</span>}</div>
}
