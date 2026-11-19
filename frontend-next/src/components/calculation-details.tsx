import {useEffect,useState} from 'react'
import {useQuery} from '@tanstack/react-query'
import {Button,Modal} from './ui'
import {request,num,labels,type BusinessType} from '../api'
type Trace={month:string,rows:{date:string,dimensions:string[],channel?:string,phone:string,amount:string|null,profit:string|null,configurationVersion:number,source:{fileName?:string,record?:number}}[],total:number,page:number,pageSize:number,totals:{count:number,amount:string|null,profit:string|null,missingAmount?:number,missingProfit?:number},definition?:string,info?:{algorithmVersion:string,includedRows:number},scope?:{excludedRows?:number,cutoffExcludedRows?:number}}
export default function CalculationDetails({open,onOpenChange,type,year='',month='',owner=''}:{open:boolean,onOpenChange:(open:boolean)=>void,type:BusinessType,year?:string,month?:string,owner?:string}){
 const [search,setSearch]=useState(''),[term,setTerm]=useState(''),[page,setPage]=useState(1)
 useEffect(()=>{const timer=setTimeout(()=>{setTerm(search);setPage(1)},180);return()=>clearTimeout(timer)},[search])
 useEffect(()=>{setPage(1);setSearch('');setTerm('')},[type,month,year,owner])
 const query=useQuery({queryKey:['calculation-details',type,year,month,term,page,owner],enabled:open,queryFn:({signal})=>{
  const params=new URLSearchParams({businessType:type,page:String(page),pageSize:'20'});if(owner)params.set('owner',owner);if(year)params.set('year',year);if(month)params.set('month',month);if(term)params.set('search',term)
  return request<Trace>('/api/calculation-details?'+params,signal)
 }})
 const data=query.data,money=(value:string|null|undefined)=>value==null?'—':num(Number(value))
 return <Modal className="trace-modal" open={open} onOpenChange={onOpenChange} title={labels[type]+' · 计算明细'} description="按已纳入统计的源记录核对金额、笔数、利润和配置版本；不会修改原始数据或结算快照。"><div className="calculation-details">
 <label>搜索日期、产品 / 渠道、号码或文件<input value={search} onChange={e=>setSearch(e.target.value)} placeholder="输入要核对的内容" maxLength={200}/></label>
 {query.isPending?<p role="status">正在读取计算明细…</p>:query.isError?<><p role="alert">{query.error.message}</p><Button variant="outline" onClick={()=>query.refetch()}>重新读取</Button></>:data&&<>
 <div className="trace-summary"><strong>{data.month} · {term?'筛选结果':'当月纳入'} {num(data.totals.count,true)} 笔</strong>{type!=='rights_product'&&<span>金额 {money(data.totals.amount)} 元 · 已识别利润 {money(data.totals.profit)} 元</span>}</div>
 {!!data.totals.missingAmount&&type!=='rights_product'&&<p className="form-error">{data.totals.missingAmount} 笔金额缺失，金额合计仅包含已识别部分。</p>}
 <div className="table-scroll"><table><thead><tr><th>业务日期 / 时间</th><th>产品 / 渠道</th><th>号码</th>{type!=='rights_product'&&<><th className="numeric">金额（元）</th><th className="numeric">利润（元）</th></>}<th>规则版本</th><th>原始文件 / 解析序号</th></tr></thead><tbody>{data.rows.map((row,index)=><tr key={index}><td>{row.date}</td><td>{row.dimensions.join(' · ')}{row.channel&&<><br/><small>{row.channel}</small></>}</td><td>{row.phone||'—'}</td>{type!=='rights_product'&&<><td className="numeric">{money(row.amount)}</td><td className="numeric">{money(row.profit)}</td></>}<td>v{row.configurationVersion}</td><td>{row.source.fileName||'—'}<br/><small>第 {row.source.record||'—'} 条</small></td></tr>)}{!data.rows.length&&<tr><td colSpan={7} className="empty-row">没有匹配的统计明细</td></tr>}</tbody></table></div>
 <div className="pagination"><span>共 {data.total} 条 · 第 {data.page||1} / {Math.max(1,Math.ceil(data.total/(data.pageSize||20)))} 页</span><Button variant="outline" disabled={page<=1||query.isFetching} onClick={()=>setPage(p=>p-1)}>上一页</Button><Button variant="outline" disabled={page*(data.pageSize||20)>=data.total||query.isFetching} onClick={()=>setPage(p=>p+1)}>下一页</Button></div>
 <p>{data.definition}</p><p>计算版本：{data.info?.algorithmVersion||'—'}；白名单 / 渠道规则排除 {data.scope?.excludedRows||0} 条，统计截止日暂缓 {data.scope?.cutoffExcludedRows||0} 条（全量输入范围）。</p>
 </>}
 </div></Modal>
}
