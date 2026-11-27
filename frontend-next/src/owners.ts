import {useQuery} from '@tanstack/react-query'
import {request} from './api'
export type OwnerOptions=Record<string,string[]>
type UiInfo={preview:boolean,ownerOptions?:OwnerOptions}
export function useOwnerOptions():OwnerOptions{
 const query=useQuery({queryKey:['ui-info'],queryFn:({signal})=>request<UiInfo>('/api/ui-info',signal)})
 return query.data?.ownerOptions||{}
}
