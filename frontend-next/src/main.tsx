import React,{useEffect,useState,useRef,useLayoutEffect,lazy,Suspense} from 'react'
import {createRoot} from 'react-dom/client'
import {createRouter,createRootRoute,createRoute,RouterProvider,Outlet,useRouterState,createHashHistory} from '@tanstack/react-router'
import {QueryClient,QueryClientProvider,useIsFetching,useQuery,useQueryClient} from '@tanstack/react-query'
import {RefreshCw,Menu,X} from 'lucide-react'
import {TooltipProvider,Tooltip,Button,IconButton} from './components/ui'
import {Home} from './home'
import {RefreshInfo} from './components/refresh-info'
import {Loading} from './components/dashboard-feedback'
const Qinghai=lazy(()=>import('./pages').then(m=>({default:m.Qinghai})))
const Micro=lazy(()=>import('./pages').then(m=>({default:m.Micro})))
const Manager=lazy(()=>import('./pages').then(m=>({default:m.Manager})))
import {request} from './api'
const UploadPage=lazy(()=>import('./data-pages').then(m=>({default:m.UploadPage})))
const HistoryPage=lazy(()=>import('./data-pages').then(m=>({default:m.HistoryPage})))
import {ModuleWorkspaces} from './module-workspace'
import './styles.css'
import {normalizeSearch} from './search'
import type {Profile} from './components/profile-settings'
const ProfileSettings=lazy(()=>import('./components/profile-settings').then(m=>({default:m.ProfileSettings})))
import {Breadcrumbs} from './components/breadcrumbs'
import {GlobalPeriod} from './components/global-period'
import {FinanceNavigation} from './components/finance-navigation'
import {CommandPalette} from './components/command-palette'
import {dashboardRoutes,usePeriod} from './period'
const FinancePage=lazy(()=>import('./finance'))
import {Sidebar} from './components/sidebar'
import {useTheme} from './use-theme'
import AccountMenu from './components/account-menu'
import {AccountSettings,Login,authRequest,canOpen,type Account,type AuthStatus} from './accounts'
import {SessionExpired} from './components/session-expired'
const queryClient=new QueryClient({defaultOptions:{queries:{staleTime:300_000,gcTime:1_800_000,retry:1,refetchOnWindowFocus:false}}})
function LoginRequired(){
 const auth=useQuery({queryKey:['auth-status'],queryFn:()=>authRequest<AuthStatus>('status'),refetchInterval:30_000,refetchOnWindowFocus:'always'})
 const client=useQueryClient()
 const theme=useTheme()
 useEffect(()=>{
  function check(){void auth.refetch()}
  window.addEventListener('next:session-check',check)
  return ()=>window.removeEventListener('next:session-check',check)
 },[auth.refetch])
 const wasSignedIn=useRef(false)
 const [sessionEnded,setSessionEnded]=useState(false)
 useEffect(()=>{
  if(auth.data?.account){wasSignedIn.current=true;setSessionEnded(false)}
  else if(auth.data&&wasSignedIn.current)setSessionEnded(true)
 },[auth.data])
 function leaveExpiredSession(){
  for(const query of client.getQueryCache().getAll()){
   if(query.queryKey[0]!=='auth-status')client.removeQueries({queryKey:query.queryKey,exact:true})
  }
  setSessionEnded(false)
 }
 if(auth.isPending)return <Loading/>
 if(sessionEnded&&!auth.data?.account)return <SessionExpired onContinue={leaveExpiredSession}/>
 if(!auth.data)return <main className="account-entry"><div className="account-panel account-form"><h1>暂时无法连接平台</h1><Button onClick={()=>void auth.refetch()}>重试</Button></div></main>
 if(!auth.data.account)return <Login status={auth.data}/>
 if(!Array.isArray(auth.data.account.sections))return <main className="account-entry">
  <div className="account-panel account-form">
   <h1>平台需要重新启动</h1>
   <p>请从 Finder 双击「打开数据平台」，启动新版服务后再重新加载。</p>
   <Button onClick={()=>location.reload()}>重新加载</Button>
  </div>
 </main>
 return <Shell key={auth.data.account.username+':'+auth.data.account.role+':'+auth.data.account.sections.join(',')} account={auth.data.account} theme={theme}/>
}
function Shell({account,theme}:{account:Account,theme:ReturnType<typeof useTheme>}){
 const path=useRouterState({select:s=>s.location.pathname}),client=useQueryClient(),fetching=useIsFetching({predicate:q=>!['profile','ui-info','auth-status','accounts'].includes(String(q.queryKey[0]))})
 const info=useQuery({queryKey:['ui-info'],queryFn:({signal})=>request<{preview:boolean}>('/api/ui-info',signal)})
 const [refreshFeedback,setRefreshFeedback]=useState('')
 const [logoutError,setLogoutError]=useState(''),[loggingOut,setLoggingOut]=useState(false)
 async function logout(){
  setLoggingOut(true);setLogoutError('')
  try{await authRequest('logout',{});location.reload()}
  catch(error){setLogoutError(error instanceof Error?error.message:'退出失败，请重试');setLoggingOut(false)}
 }
 const transitionKey=useRouterState({select:s=>s.location.pathname+'?'+new URLSearchParams({
  tab:String(s.location.search.tab||''),
  owner:String(s.location.search.owner||''),
  year:String(s.location.search.year||''),
  month:String(s.location.search.month||''),
 }).toString()})
 useLayoutEffect(()=>{
  if(matchMedia('(prefers-reduced-motion: reduce)').matches)return
  const content=document.getElementById('main-content')
  const animation=content?.animate(
   [{opacity:.25,transform:'translateY(6px)'},{opacity:1,transform:'translateY(0)'}],
   {duration:560,easing:'cubic-bezier(.22,.61,.36,1)'},
  )
  return ()=>animation?.cancel()
 },[transitionKey])
 const allowed=canOpen(account,path)
 const homeTypes=Object.entries(dashboardRoutes).filter(([route])=>canOpen(account,route)).map(([,type])=>type)
 const {year,month}=usePeriod()
 const overview=path==='/'||path==='/business'
 const [overviewHeading,setOverviewHeading]=useState<HTMLDivElement|null>(null)
 const [overviewGrid,setOverviewGrid]=useState<HTMLDivElement|null>(null)
 const sidebarRef=useRef<HTMLElement>(null)
 useLayoutEffect(()=>{
  const sidebar=sidebarRef.current
  if(!overview||!overviewGrid||!sidebar)return
  const align=()=>{
   const bounds=overviewGrid.getBoundingClientRect()
   sidebar.style.setProperty('--dashboard-sidebar-top',bounds.top+window.scrollY+'px')
   sidebar.style.setProperty('--dashboard-sidebar-height',bounds.height+'px')
  }
  const observer=new ResizeObserver(align)
  observer.observe(overviewGrid)
  const main=overviewGrid.closest('main')
  const header=main?.previousElementSibling
  if(main)observer.observe(main)
  if(header)observer.observe(header)
  window.addEventListener('resize',align)
  align()
  return()=>{
   observer.disconnect()
   window.removeEventListener('resize',align)
   sidebar.style.removeProperty('--dashboard-sidebar-top')
   sidebar.style.removeProperty('--dashboard-sidebar-height')
  }
 },[overview,overviewGrid])
 const [headerActions,setHeaderActions]=useState<HTMLDivElement|null>(null)
 const canWrite=account.role!=='viewer'
 const [refreshing,setRefreshing]=useState(false)
 async function refreshStatistics(){setRefreshing(true);setRefreshFeedback('正在刷新统计…');setRefreshVersion(v=>v+1);try{await client.refetchQueries({type:'active'},{throwOnError:true});setRefreshFeedback('统计已刷新；数据截止日期以业务记录为准')}catch{setRefreshFeedback('部分统计刷新失败，请重试')}finally{setRefreshing(false)}}
 const [refreshVersion,setRefreshVersion]=useState(0),[uploadVisited,setUploadVisited]=useState(false),[historyVisited,setHistoryVisited]=useState(false)
 const positions=useRef<Record<string,number>>({});
 useLayoutEffect(()=>{window.scrollTo(0,positions.current[path]||0);const capture=()=>{positions.current[path]=window.scrollY};window.addEventListener('scroll',capture,{passive:true});return()=>window.removeEventListener('scroll',capture)},[path])
 useEffect(()=>{if(canWrite&&path==='/upload')setUploadVisited(true);if(canWrite&&path==='/history')setHistoryVisited(true)},[path,canWrite])
 const [small,setSmall]=useState(()=>matchMedia('(width < 768px)').matches)
 useEffect(()=>{const media=matchMedia('(width < 768px)'),sync=()=>setSmall(media.matches);media.addEventListener('change',sync);return()=>media.removeEventListener('change',sync)},[])
 const [profileOpen,setProfileOpen]=useState(false),[mobileOpen,setMobileOpen]=useState(false)
 const {resolvedTheme}=theme
 const profile=useQuery({queryKey:['profile'],queryFn:({signal})=>request<Profile>('/api/profile',signal),enabled:account.role==='admin'})

 useEffect(()=>{setMobileOpen(false)},[path])
 useEffect(()=>{const close=(e:KeyboardEvent)=>{if(e.key==='Escape')setMobileOpen(false)};document.addEventListener('keydown',close);return()=>document.removeEventListener('keydown',close)},[])

 return <TooltipProvider delayDuration={150}><a className="skip-link" href="#main-content" onClick={e=>{e.preventDefault();document.getElementById("main-content")?.focus()}}>跳到主要内容</a>{mobileOpen&&<button className="nav-scrim" aria-label="关闭导航" onClick={()=>setMobileOpen(false)}/>}<Sidebar sidebarRef={sidebarRef} path={path} open={mobileOpen} inert={small&&!mobileOpen} name={profile.data?.name||account.username} avatar={profile.data?.avatar} account={account} onProfile={()=>{setMobileOpen(false);setProfileOpen(true)}} onLogout={()=>void logout()} loggingOut={loggingOut} logoutError={logoutError}/><div className="workspace" inert={small&&mobileOpen}><header className="header"><IconButton className="mobile-nav-toggle" variant="ghost" aria-label={mobileOpen?'关闭导航':'打开导航'} aria-expanded={mobileOpen} onClick={()=>setMobileOpen(!mobileOpen)}>{mobileOpen?<X size={19}/>:<Menu size={19}/>}</IconButton>{overview?<div className="overview-heading-slot" ref={setOverviewHeading}/>:<div className="page-context"><Breadcrumbs path={path}/>{allowed&&<RefreshInfo path={path} homeTypes={homeTypes}/>}</div>}<div className="header-tools">{allowed&&<CommandPalette account={account}/>}{allowed&&<GlobalPeriod types={homeTypes}/>}<div className="header-actions" ref={setHeaderActions}><AccountMenu variant="header" account={account} name={profile.data?.name||account.username} avatar={profile.data?.avatar} onProfile={()=>{setMobileOpen(false);setProfileOpen(true)}} onLogout={()=>void logout()} loggingOut={loggingOut} logoutError={logoutError}/><span className="sr-only" role="status">{refreshFeedback}</span><Button className="header-operation" variant="outline" disabled={fetching>0||refreshing} title={refreshFeedback||undefined} onClick={refreshStatistics}><RefreshCw size={15} className={fetching||refreshing?'spin':''}/>{fetching||refreshing?'刷新中':refreshFeedback.startsWith('统计已刷新')?'已刷新':refreshFeedback.startsWith('部分统计')?'重试刷新':'刷新统计'}</Button></div></div></header><main id="main-content" tabIndex={-1}>{overview&&<div className="page-context">{allowed&&<RefreshInfo path={path} homeTypes={homeTypes}/>}</div>}{info.data?.preview&&<div className="preview-notice" role="status">只读验证副本 · 这里展示的是现有数据的副本，原始数据未被修改。修改操作已禁用。</div>}{logoutError&&<p role="alert" className="account-error">{logoutError}</p>}{allowed?<><Suspense fallback={<Loading/>}>{path==='/finance'&&<FinanceNavigation/>}{overview?<Home key={path} types={homeTypes} year={year} month={month} headingTarget={overviewHeading} gridRef={setOverviewGrid}/>:path==='/account'?<AccountSettings account={account}/>:<Outlet/>}{uploadVisited&&canOpen(account,'/upload')&&<div hidden={path!=='/upload'}><UploadPage headerActions={path==='/upload'?headerActions:null}/></div>}{historyVisited&&canOpen(account,'/history')&&<div hidden={path!=='/history'}><HistoryPage account={account} active={path==='/history'} headerActions={path==='/history'?headerActions:null}/></div>}</Suspense><ModuleWorkspaces theme={resolvedTheme} readOnly={!canWrite||info.data?.preview!==false} refreshVersion={refreshVersion}/></>:<section className="empty-state"><h1>当前账号无权访问此页面</h1><a href={canOpen(account,'/')?'#/':'#/account'}>{canOpen(account,'/')?'返回首页':'前往账号设置'}</a></section>}</main><footer className="page-footer"><span className="status-dot"/>本地运行 · 数据保存在本机</footer></div>{profileOpen&&<Suspense fallback={null}><ProfileSettings readOnly={info.data?.preview} open={profileOpen} onOpenChange={setProfileOpen}/></Suspense>}</TooltipProvider>
}
const rootRoute=createRootRoute({validateSearch:normalizeSearch,component:LoginRequired,errorComponent:({error})=><div className="fatal-error"><h1>页面加载异常</h1><p>{error instanceof Error?error.message:"页面加载失败"}</p><a href="#/">返回首页</a></div>})
function FinanceRoute(){
 const info=useQuery({queryKey:['ui-info'],queryFn:({signal})=>request<{preview:boolean}>('/api/ui-info',signal)})
 return <FinancePage readOnly={info.data?.preview!==false}/>
}
const homeRoute=createRoute({getParentRoute:()=>rootRoute,path:'/',component:()=>null})
const qinghaiRoute=createRoute({getParentRoute:()=>rootRoute,path:'/qinghai',component:Qinghai})
const microRoute=createRoute({getParentRoute:()=>rootRoute,path:'/micro',component:Micro})
const managerRoute=createRoute({getParentRoute:()=>rootRoute,path:'/manager',component:Manager})
const rightsRoute=createRoute({getParentRoute:()=>rootRoute,path:'/rights',component:()=>null})
const financeRoute=createRoute({getParentRoute:()=>rootRoute,path:'/finance',component:FinanceRoute})
const configRoute=createRoute({getParentRoute:()=>rootRoute,path:'/configuration',component:()=>null})
const uploadRoute=createRoute({getParentRoute:()=>rootRoute,path:'/upload',component:()=>null})
const historyRoute=createRoute({getParentRoute:()=>rootRoute,path:'/history',component:()=>null})
const businessRoute=createRoute({getParentRoute:()=>rootRoute,path:'/business',component:()=>null})
const accountRoute=createRoute({getParentRoute:()=>rootRoute,path:'/account',component:()=>null})
const router=createRouter({routeTree:rootRoute.addChildren([homeRoute,qinghaiRoute,microRoute,managerRoute,rightsRoute,financeRoute,configRoute,uploadRoute,historyRoute,businessRoute,accountRoute]),history:createHashHistory(),defaultNotFoundComponent:()=> <div className="empty-state"><h1>页面不存在</h1><a href="#/">返回首页</a></div>})
declare module '@tanstack/react-router'{interface Register{router:typeof router}}
createRoot(document.getElementById('root')!).render(<React.StrictMode><QueryClientProvider client={queryClient}><RouterProvider router={router}/></QueryClientProvider></React.StrictMode>)
