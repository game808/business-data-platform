import React,{useEffect,useState,useRef,useLayoutEffect,lazy,Suspense} from 'react'
import {createRoot} from 'react-dom/client'
import {createRouter,createRootRoute,createRoute,RouterProvider,Outlet,useNavigate,useRouterState,createHashHistory} from '@tanstack/react-router'
import {QueryClient,QueryClientProvider,useIsFetching,useQuery,useQueryClient} from '@tanstack/react-query'
import {RefreshCw,Sun,Moon,Menu,X} from 'lucide-react'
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
import {pageTitle} from './navigation'
import {Sidebar} from './components/sidebar'
import {useTheme} from './use-theme'
const queryClient=new QueryClient({defaultOptions:{queries:{staleTime:60_000,retry:1,refetchOnWindowFocus:false}}})
function Shell(){
 const path=useRouterState({select:s=>s.location.pathname}),navigate=useNavigate(),client=useQueryClient(),fetching=useIsFetching({predicate:q=>!['profile','ui-info'].includes(String(q.queryKey[0]))})
 const info=useQuery({queryKey:['ui-info'],queryFn:({signal})=>request<{preview:boolean}>('/api/ui-info',signal)})
 const [refreshFeedback,setRefreshFeedback]=useState('')
 const [refreshing,setRefreshing]=useState(false)
 async function refreshStatistics(){setRefreshing(true);setRefreshFeedback('正在刷新统计…');setRefreshVersion(v=>v+1);try{await client.refetchQueries({type:'active'},{throwOnError:true});setRefreshFeedback('统计已刷新；数据截止日期以业务记录为准')}catch{setRefreshFeedback('部分统计刷新失败，请重试')}finally{setRefreshing(false)}}
 const [refreshVersion,setRefreshVersion]=useState(0),[uploadVisited,setUploadVisited]=useState(false),[historyVisited,setHistoryVisited]=useState(false)
 const positions=useRef<Record<string,number>>({});
 useLayoutEffect(()=>{window.scrollTo(0,positions.current[path]||0);const capture=()=>{positions.current[path]=window.scrollY};window.addEventListener('scroll',capture,{passive:true});return()=>window.removeEventListener('scroll',capture)},[path])
 useEffect(()=>{if(path==='/upload')setUploadVisited(true);if(path==='/history')setHistoryVisited(true)},[path])
 const title=pageTitle(path)
 const [small,setSmall]=useState(()=>matchMedia('(max-width:760px)').matches)
 useEffect(()=>{const media=matchMedia('(max-width:760px)'),sync=()=>setSmall(media.matches);media.addEventListener('change',sync);return()=>media.removeEventListener('change',sync)},[])
 const [profileOpen,setProfileOpen]=useState(false),[mobileOpen,setMobileOpen]=useState(false)
 const {theme,resolvedTheme,toggleTheme}=useTheme()
 const profile=useQuery({queryKey:['profile'],queryFn:({signal})=>request<Profile>('/api/profile',signal)})

 useEffect(()=>{setMobileOpen(false)},[path])
 useEffect(()=>{const close=(e:KeyboardEvent)=>{if(e.key==='Escape')setMobileOpen(false)};document.addEventListener('keydown',close);return()=>document.removeEventListener('keydown',close)},[])

 return <TooltipProvider delayDuration={150}><a className="skip-link" href="#main-content" onClick={e=>{e.preventDefault();document.getElementById("main-content")?.focus()}}>跳到主要内容</a>{mobileOpen&&<button className="nav-scrim" aria-label="关闭导航" onClick={()=>setMobileOpen(false)}/>}<Sidebar path={path} open={mobileOpen} inert={small&&!mobileOpen} name={profile.data?.name} avatar={profile.data?.avatar} onNavigate={destination=>navigate({to:destination})} onProfile={()=>{setMobileOpen(false);setProfileOpen(true)}}/><div className="workspace" inert={small&&mobileOpen}><header className="header"><IconButton className="mobile-nav-toggle" variant="ghost" aria-label={mobileOpen?'关闭导航':'打开导航'} aria-expanded={mobileOpen} onClick={()=>setMobileOpen(!mobileOpen)}>{mobileOpen?<X size={19}/>:<Menu size={19}/>}</IconButton><div className="header-context"><span className="breadcrumb"><span className="header-product">业务数据平台 / </span>{title}</span></div><div className="header-actions"><RefreshInfo path={path}/><span className="sr-only" role="status">{refreshFeedback}</span><Tooltip label={resolvedTheme==='dark'?'切换浅色模式':'切换深色模式'}><IconButton variant="ghost" aria-label="切换深浅色模式" onClick={toggleTheme}>{resolvedTheme==='dark'?<Sun size={17}/>:<Moon size={17}/>}</IconButton></Tooltip><Button variant="outline" disabled={fetching>0||refreshing} title={refreshFeedback||undefined} onClick={refreshStatistics}><RefreshCw size={15} className={fetching||refreshing?'spin':''}/>{fetching||refreshing?'刷新中':refreshFeedback.startsWith('统计已刷新')?'已刷新':refreshFeedback.startsWith('部分统计')?'重试刷新':'刷新统计'}</Button></div></header><main id="main-content" tabIndex={-1}>{info.data?.preview&&<div className="preview-notice" role="status">只读验证副本 · 这里展示的是现有数据的副本，原始数据未被修改。修改操作已禁用。</div>}<Suspense fallback={<Loading/>}><Outlet/>{uploadVisited&&<div hidden={path!=='/upload'}><UploadPage/></div>}{historyVisited&&<div hidden={path!=='/history'}><HistoryPage active={path==='/history'}/></div>}</Suspense><ModuleWorkspaces theme={theme} readOnly={info.data?.preview!==false} refreshVersion={refreshVersion}/></main><footer className="page-footer"><span className="status-dot"/>本地运行 · 数据保存在本机<span>业务统计与财务核算独立留存</span></footer></div>{profileOpen&&<Suspense fallback={null}><ProfileSettings readOnly={info.data?.preview} open={profileOpen} onOpenChange={setProfileOpen}/></Suspense>}</TooltipProvider>
}
const rootRoute=createRootRoute({validateSearch:normalizeSearch,component:Shell,errorComponent:({error})=><div className="fatal-error"><h1>页面加载异常</h1><p>{error instanceof Error?error.message:"页面加载失败"}</p><a href="/">返回首页</a></div>})
const homeRoute=createRoute({getParentRoute:()=>rootRoute,path:'/',component:Home})
const qinghaiRoute=createRoute({getParentRoute:()=>rootRoute,path:'/qinghai',component:Qinghai})
const microRoute=createRoute({getParentRoute:()=>rootRoute,path:'/micro',component:Micro})
const managerRoute=createRoute({getParentRoute:()=>rootRoute,path:'/manager',component:Manager})
const rightsRoute=createRoute({getParentRoute:()=>rootRoute,path:'/rights',component:()=>null})
const financeRoute=createRoute({getParentRoute:()=>rootRoute,path:'/finance',component:()=>null})
const configRoute=createRoute({getParentRoute:()=>rootRoute,path:'/configuration',component:()=>null})
const uploadRoute=createRoute({getParentRoute:()=>rootRoute,path:'/upload',component:()=>null})
const historyRoute=createRoute({getParentRoute:()=>rootRoute,path:'/history',component:()=>null})
const businessRoute=createRoute({getParentRoute:()=>rootRoute,path:'/business',component:Home})
const router=createRouter({routeTree:rootRoute.addChildren([homeRoute,qinghaiRoute,microRoute,managerRoute,rightsRoute,financeRoute,configRoute,uploadRoute,historyRoute,businessRoute]),history:createHashHistory(),defaultNotFoundComponent:()=> <div className="empty-state"><h1>页面不存在</h1><a href="#/">返回首页</a></div>})
declare module '@tanstack/react-router'{interface Register{router:typeof router}}
createRoot(document.getElementById('root')!).render(<React.StrictMode><QueryClientProvider client={queryClient}><RouterProvider router={router}/></QueryClientProvider></React.StrictMode>)
