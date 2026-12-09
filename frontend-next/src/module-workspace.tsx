import {financeTab,isReactFinance} from './finance-routes'
import {RightsNavigation} from './components/rights-navigation'
import {configurationTab,isReactConfiguration} from './configuration-routes'
import {useFinanceMonth} from './period'
import {useEffect,useRef,useState,lazy,Suspense} from 'react'
import {createPortal} from 'react-dom'
import {ListChecks,FileDown} from 'lucide-react'
import {useBlocker,useNavigate,useRouterState} from '@tanstack/react-router'
import {useQueryClient} from '@tanstack/react-query'
import {Button,Card,Modal} from './components/ui'
const RightsProfit=lazy(()=>import('./rights-profit'))
const RightsOverview=lazy(()=>import('./rights-overview'))
const RightsRefund=lazy(()=>import('./rights-refund'))
const CalculationDetails=lazy(()=>import('./components/calculation-details'))
const modules:Record<string,{title:string,url:string}>={
 '/rights':{title:'权益产品',url:'/?next=1#/analysis/rights_product/overview'},
}
export function ModuleWorkspaces({theme,readOnly,refreshVersion}:{theme:"light"|"dark",readOnly:boolean,refreshVersion:number}){
 const path=useRouterState({select:s=>s.location.pathname}),search=useRouterState({select:s=>s.location.search}) as {year?:string,month?:string,tab?:string,entity?:string},navigate=useNavigate(),client=useQueryClient()
 const financeMonth=useFinanceMonth()
 const showEmbeddedModule=Boolean(modules[path])&&(path!=='/finance'||!isReactFinance(financeTab(search.tab)))&&(path!=='/configuration'||!isReactConfiguration(configurationTab(search.tab)))&&!(path==='/rights'&&(search.tab==='profit'||search.tab==='overview2'||!search.tab||search.tab==='overview'||search.tab==='refund2'))
 const [visited,setVisited]=useState<Record<string,string>>({}),[ready,setReady]=useState<Record<string,boolean>>({}),[dirty,setDirty]=useState<Record<string,boolean>>({}),[notice,setNotice]=useState(''),[confirm,setConfirm]=useState(false),[stale,setStale]=useState<Record<string,boolean>>({}),[download,setDownload]=useState<{url:string,name:string,key:string}>()
 const unsaved=Object.values(dirty).some(Boolean)
 useBlocker({disabled:!unsaved,shouldBlockFn:()=>{if(window.confirm('当前模块有未保存的修改，离开后将丢失，仍要离开？')){setDirty({});return false}return true}})
 useEffect(()=>()=>{if(download)URL.revokeObjectURL(download.url)},[download])
 const [traceOpen,setTraceOpen]=useState(false),[tracePeriod,setTracePeriod]=useState<{year?:string,month?:string}>({})
 const frames=useRef<Record<string,HTMLIFrameElement|null>>({}),lastRefresh=useRef(refreshVersion)
 useEffect(()=>{
  if(!showEmbeddedModule)return;
  let url=modules[path].url;
  if(path==='/rights'&&search.year)url+='/'+search.year;
  if((path==='/configuration'||path==='/rights')&&search.tab)url+='&tab='+encodeURIComponent(search.tab);
  if(path==='/finance')url+='&'+new URLSearchParams({month:financeMonth,tab:financeTab(search.tab)});
  setVisited(previous=>previous[path]?previous:{...previous,[path]:url});
 },[path,search.year,search.tab,financeMonth,showEmbeddedModule])
 function sendState(frame:HTMLIFrameElement|null){frame?.contentWindow?.postMessage({kind:'next:state',theme,readOnly,viewportHeight:frame?.clientHeight||innerHeight},location.origin)}
 useEffect(()=>{Object.values(frames.current).forEach(sendState)},[theme,readOnly])
 useEffect(()=>{const receive=(event:MessageEvent)=>{if(event.origin!==location.origin)return;const key=Object.keys(frames.current).find(k=>frames.current[k]?.contentWindow===event.source);if(!key)return;const message=event.data;if(message?.kind==='next:navigate'&&dirty[key]&&!window.confirm('当前模块有未保存的修改，离开后将丢失这些修改。仍要离开？'))return;if(message?.kind==='next:download'){
 try{if(!(message.blob instanceof Blob)||!message.blob.size||message.blob.size>20*1024*1024||typeof message.name!=='string'||message.name.length>240||!(/\.(xlsx|csv)$/i).test(message.name))throw Error('下载文件格式无效');const name=message.name.replace(/[\\/]/g,'_'),url=URL.createObjectURL(message.blob),a=document.createElement('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setDownload({url,name,key});event.source?.postMessage({kind:'next:download-result',id:message.id,ok:true},{targetOrigin:location.origin});}catch(error){event.source?.postMessage({kind:'next:download-result',id:message.id,ok:false,error:(error as Error).message},{targetOrigin:location.origin});}return;
 }if(key==='/finance'&&path==='/finance'&&['finance:tab','finance:blocked'].includes(message?.kind)&&typeof message.month==='string'&&/^\d{4}-(0[1-9]|1[0-2])$/.test(message.month)){
  const tab=message.kind==='finance:blocked'?financeTab(search.tab):financeTab(message.tab);
  if(message.kind==='finance:blocked')setNotice('当前月份有未保存修改，请先保存草稿再切换月份。');
  if(message.month!==financeMonth||tab!==financeTab(search.tab))void navigate({to:'/finance',search:{month:message.month,year:message.month.slice(0,4),tab},replace:message.kind==='finance:blocked'});
  return;
 }if(key==='/configuration'&&path==='/configuration'&&message?.kind==='configuration:tab'&&['rights','downstream','penalties','micro','qinghai','manager','allocation','history'].includes(message.tab)){
  if(message.tab!==(search.tab||'rights'))void navigate({to:'/configuration',search:{...search,tab:message.tab}});
  return;
 }if(key==='/rights'&&path==='/rights'&&message?.kind==='rights:section'&&['overview','month','year','refund','retention','profit'].includes(message.section)&&message.section!==(search.tab||'overview')){
  void navigate({to:'/rights',search:{...search,tab:message.section,entity:undefined}});
  return;
 }if(message?.kind==='next:size'&&typeof message.height==='number')return;if(message?.kind==='next:ready'){setReady(v=>({...v,[key]:true}));sendState(frames.current[key])}if(message?.kind==='next:error')setNotice(String(message.message||'模块加载异常'));if(message?.kind==='next:year-unavailable')setNotice(`${message.year} 年未在当前权益数据中找到，请检查上传结果或使用模块内的年度选择。`);if(message?.kind==='next:dirty')setDirty(v=>({...v,[key]:true}));if(message?.kind==='next:changed'){setDirty(v=>({...v,[key]:false}));client.invalidateQueries();setStale(v=>({...v,...Object.fromEntries(Object.keys(frames.current).filter(k=>k!==key).map(k=>[k,true]))}));setNotice('数据已保存。其他看板已标记为需要刷新；已保存的结算快照保持原样。')}if(message?.kind==='next:navigate'&&['/','/rights','/configuration','/business','/finance'].includes(message.path))navigate({to:message.path as '/configuration',search:{year:search.year,month:search.month,tab:typeof message.tab==='string'&&['rights','downstream','penalties','micro','qinghai','manager','allocation','history','upstream','statements','preview','profit'].includes(message.tab)?message.tab:undefined}});};window.addEventListener('message',receive);return()=>window.removeEventListener('message',receive)},[theme,readOnly,client,navigate,path,financeMonth,search.year,search.month,search.tab,dirty])
 useEffect(()=>{const change=()=>setStale(v=>({...v,...Object.fromEntries(Object.keys(frames.current).map(k=>[k,true]))}));window.addEventListener('next:data-changed',change);return()=>window.removeEventListener('next:data-changed',change)},[])
 useEffect(()=>{if(!showEmbeddedModule||!stale[path]||!ready[path]||dirty[path])return;frames.current[path]?.contentWindow?.postMessage({kind:'next:refresh'},location.origin);setStale(v=>({...v,[path]:false}))},[path,stale,ready,dirty,showEmbeddedModule])
 useEffect(()=>{if(!Object.values(dirty).some(Boolean))return;const guard=(e:BeforeUnloadEvent)=>{e.preventDefault();e.returnValue=''};window.addEventListener('beforeunload',guard);return()=>window.removeEventListener('beforeunload',guard)},[dirty])
 useEffect(()=>{if(path==='/rights'&&ready[path])frames.current[path]?.contentWindow?.postMessage({
  kind:'next:period',year:search.year||'',month:search.month||'',section:['month','year','refund','retention'].includes(search.tab||'')?search.tab:'overview',shellPeriod:true,entity:search.entity||''
 },location.origin)},[path,search.year,search.month,search.tab,search.entity,ready['/rights']])
 useEffect(()=>{if(path==='/configuration'&&ready[path])frames.current[path]?.contentWindow?.postMessage({kind:'workspace:configuration-tab',tab:search.tab||'rights'},location.origin)},[path,search.tab,ready['/configuration']])
 useEffect(()=>{if(path==='/finance'&&showEmbeddedModule&&ready[path])frames.current[path]?.contentWindow?.postMessage({
  kind:'finance:navigate',tab:financeTab(search.tab),month:financeMonth,shellPeriod:true
 },location.origin)},[path,search.tab,financeMonth,showEmbeddedModule,ready['/finance']])
 function refresh(discardConfirmed=false){frames.current[path]?.contentWindow?.postMessage({kind:'next:refresh',discardConfirmed},location.origin);setDirty(v=>({...v,[path]:false}));setConfirm(false)}
 useEffect(()=>{if(lastRefresh.current===refreshVersion)return;lastRefresh.current=refreshVersion;if(!showEmbeddedModule)return;if(dirty[path])setConfirm(true);else refresh()},[refreshVersion])
 return <>{path==='/rights'&&<RightsNavigation tab={search.tab}/>}{path==='/rights'&&search.tab==='profit'&&<Suspense fallback={<Card>正在读取利润预估…</Card>}><RightsProfit readOnly={readOnly}/></Suspense>}
{path==='/rights'&&(search.tab==='overview2'||!search.tab||search.tab==='overview')&&<Suspense fallback={<Card>正在读取权益概览…</Card>}><RightsOverview/></Suspense>}
{path==='/rights'&&search.tab==='refund2'&&<Suspense fallback={<Card>正在读取新版退费核对…</Card>}><RightsRefund/></Suspense>}{Object.entries(visited).map(([key,url])=><div key={key} hidden={path!==key||!showEmbeddedModule} className="module-workspace"><div className="module-state"><span>{stale[key]&&dirty[key]?'后台数据有更新；当前编辑已保留，请保存后刷新。':dirty[key]?'编辑内容保留在本模块，操作后请保存。':''}</span>{key==='/rights'&&path===key&&showEmbeddedModule&&createPortal(<Button className="header-operation" variant="outline" onClick={()=>{const doc=frames.current[key]?.contentDocument;setTracePeriod({year:(doc?.getElementById("fixedYearFilter") as HTMLSelectElement|null)?.value||search.year,month:(doc?.getElementById("embeddedMonthFilter") as HTMLSelectElement|null)?.value||search.month});setTraceOpen(true)}}><ListChecks size={15}/>计算明细</Button>,document.querySelector('.header-actions')!)}{key==='/rights'&&path===key&&showEmbeddedModule&&createPortal(<Button className="header-operation" variant="outline" disabled={!ready[key]} onClick={()=>frames.current[key]?.contentWindow?.postMessage({kind:'next:export'},location.origin)}><FileDown size={15}/>{search.tab==='year'?'导出年度摘要':'导出本月摘要'}</Button>,document.querySelector('.header-actions')!)}</div>{download?.key===key&&<p className="operation-notice">账单已生成。如未开始下载：<a className="button button-outline" href={download.url} download={download.name}>下载 {download.name}</a></p>}{notice&&<p role="status" className="operation-notice">{notice}</p>}{!ready[key]&&<Card className="empty-row" role="status">正在打开{modules[key].title}…</Card>}<iframe ref={el=>{frames.current[key]=el}} className="module-frame" src={url} title={modules[key].title+'完整操作区'} onLoad={()=>{sendState(frames.current[key]);setReady(v=>({...v,[key]:true}))}}/></div>)}{traceOpen&&<Suspense fallback={null}><CalculationDetails open={traceOpen} onOpenChange={setTraceOpen} type="rights_product" year={tracePeriod.year} month={tracePeriod.month}/></Suspense>}<Modal open={confirm} onOpenChange={setConfirm} title="刷新模块数据" description="本模块有尚未确认保存的编辑，重新读取数据可能覆盖这些内容。"><div className="row-actions"><Button variant="outline" onClick={()=>setConfirm(false)}>继续编辑</Button><Button onClick={()=>refresh(true)}>确认重新读取</Button></div></Modal></>
}
