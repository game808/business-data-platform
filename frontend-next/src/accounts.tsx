import {useState,type FormEvent} from 'react'
import {useQuery,useQueryClient} from '@tanstack/react-query'
import {ArrowRight,ChartNoAxesCombined,LockKeyhole,UserRound} from 'lucide-react'
import {Button} from './components/ui'
import {navigation} from './navigation'

export const roles={admin:'管理员',operator:'业务操作员',viewer:'只读用户'} as const
type Role=keyof typeof roles
export type Account={username:string,role:Role,enabled:boolean,sections:string[]}
export type AuthStatus={account:Account|null,setup:boolean,setupFile?:string}

const roleDescriptions:Record<Role,string>={
 admin:'可管理账号、权限、配置和全部业务功能。',
 operator:'可操作业务看板、退费、结算、上传和历史数据。',
 viewer:'可查看业务看板与计算明细，并导出看板摘要。',
}

function roleAllows(role:Role,path:string){
 if(path==='/configuration')return role==='admin'
 if(['/finance','/upload','/history'].includes(path))return role!=='viewer'
 return true
}

export function canOpen(account:Account,path:string){
 return path==='/account'||account.sections.includes(path==='/business'?'/':path)
}

export async function authRequest<T>(path:string,body?:object):Promise<T>{
 const response=await fetch('/api/auth/'+path,body===undefined?{}:{
  method:'POST',headers:{'Content-Type':'application/json','X-Dashboard-Request':'1'},body:JSON.stringify(body),
 })
 const result=await response.json()
 if(!response.ok)throw Error(result.error||'账号操作失败，请重试')
 return result
}

function message(error:unknown){return error instanceof Error?error.message:'操作失败，请重试'}
const passwordLimits={minLength:12,maxLength:128}
const usernameLimits={minLength:3,maxLength:32,pattern:'[a-zA-Z0-9_.\\-]{3,32}'}

export function Login({status}:{status:AuthStatus}){
 const [busy,setBusy]=useState(false),[error,setError]=useState('')
 async function submit(event:FormEvent<HTMLFormElement>){
  event.preventDefault()
  const values=Object.fromEntries(new FormData(event.currentTarget))
  if(status.setup&&values.password!==values.confirm){setError('两次输入的密码不一致');return}
  setBusy(true);setError('')
  try{
   await authRequest(status.setup?'setup':'login',{username:values.username,password:values.password,code:values.code})
   location.reload()
  }catch(error){setError(message(error));setBusy(false)}
 }
 return <main className="account-entry">
  <div className="account-login">
   <header className="account-platform"><span className="account-mark"><ChartNoAxesCombined size={23} aria-hidden="true"/></span>经营分析平台</header>
   <div className="account-intro">
    <p className="account-intro-title">业务经营<br/>一处查看</p>
    <p>查看权益产品、话费充值、渠道变化与结算。登录后可访问账号权限范围内的业务。</p>
   </div>
   <form className="account-panel account-form account-login-form" onSubmit={submit}>
   <h1>{status.setup?'创建管理员账号':'登录平台'}</h1>
   {status.setup&&<div className="account-help">
    <p>打开运行平台的电脑上的初始化码文件，复制其中的内容。首次创建的账号拥有管理员权限。</p>
    <code>{status.setupFile}</code>
    <label>初始化码<input name="code" autoComplete="off" required maxLength={64}/></label>
   </div>}
   <label>账号<span className="account-input"><UserRound size={16} aria-hidden="true"/><input name="username" autoComplete="username" autoCapitalize="none" required {...usernameLimits}/></span></label>
   <label>密码<span className="account-input"><LockKeyhole size={16} aria-hidden="true"/><input name="password" type="password" autoComplete={status.setup?'new-password':'current-password'} required {...(status.setup?passwordLimits:{maxLength:128})}/></span></label>
   {status.setup&&<><label>确认密码<input name="confirm" type="password" autoComplete="new-password" required {...passwordLimits}/></label><p className="account-help">密码至少 12 个字符。</p></>}
   {error&&<p role="alert" className="account-error">{error}</p>}
   <Button type="submit" disabled={busy}>{busy?'正在提交…':status.setup?'创建并登录':'登录'}<ArrowRight size={16} aria-hidden="true"/></Button>
   </form>
  </div>
 </main>
}

function PasswordForm({account}:{account:Account}){
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[saved,setSaved]=useState(false)
 async function submit(event:FormEvent<HTMLFormElement>){
  event.preventDefault()
  const form=event.currentTarget,values=Object.fromEntries(new FormData(form))
  setError('');setSaved(false)
  if(values.password!==values.confirm){setError('两次输入的新密码不一致');return}
  setBusy(true)
  try{
   await authRequest('password',{currentPassword:values.currentPassword,password:values.password})
   form.reset();setSaved(true)
  }catch(error){setError(message(error))}finally{setBusy(false)}
 }
 return <form className="account-panel account-form" onSubmit={submit}>
  <h2>修改密码</h2>
  <p className="account-help">{account.username} · {roles[account.role]}</p>
  <label>当前密码<input name="currentPassword" type="password" autoComplete="current-password" required maxLength={128}/></label>
  <label>新密码<input name="password" type="password" autoComplete="new-password" required {...passwordLimits}/></label>
  <label>确认新密码<input name="confirm" type="password" autoComplete="new-password" required {...passwordLimits}/></label>
  <p className="account-help">密码至少 12 个字符。修改后，其他登录会话将失效。</p>
  {error&&<p className="account-error" role="alert">{error}</p>}
  {saved&&<p role="status">密码已更新。</p>}
  <Button type="submit" disabled={busy}>{busy?'正在保存…':'保存新密码'}</Button>
 </form>
}

function AccountEditor({editing,onClose}:{editing:Account|null,onClose:()=>void}){
 const client=useQueryClient()
 const [role,setRole]=useState<Role>(editing?.role||'viewer')
 const [sections,setSections]=useState<string[]>(()=>editing?.sections||navigation
  .filter(item=>item.path!=='/account'&&roleAllows('viewer',item.path)).map(item=>item.path))
 const selectable=navigation.filter(item=>item.path!=='/account'&&roleAllows(role,item.path))
 const [error,setError]=useState(''),[busy,setBusy]=useState(false)
 async function submit(event:FormEvent<HTMLFormElement>){
  event.preventDefault()
  const data=new FormData(event.currentTarget)
  setError('');setBusy(true)
  try{
   await authRequest('accounts/'+(editing?'update':'create'),{
    username:editing?.username||data.get('username'),password:data.get('password'),
    role,enabled:data.get('enabled')==='on',
    ...(role==='admin'?{}:{sections:selectable.map(item=>item.path).filter(path=>sections.includes(path))}),
   })
   await client.invalidateQueries({queryKey:['accounts']})
   onClose()
  }catch(error){setError(message(error))}finally{setBusy(false)}
 }
 return <form className="account-form" onSubmit={submit}>
  <h3>{editing?'编辑 '+editing.username:'新建账号'}</h3>
  {!editing&&<label>账号<input name="username" autoComplete="off" autoCapitalize="none" required {...usernameLimits}/></label>}
  <label>角色<select value={role} onChange={event=>{const next=event.target.value as Role;setRole(next);setSections(navigation.filter(item=>item.path!=='/account'&&roleAllows(next,item.path)).map(item=>item.path))}}>
   {Object.entries(roles).map(([value,label])=><option key={value} value={value}>{label}</option>)}
  </select></label>
  <p className="account-help">{roleDescriptions[role]}</p>
  <fieldset className="account-permissions">
   <legend>权限设置</legend>
   {role==='admin'?<p className="account-help">管理员可访问全部板块。</p>:<>
    <p className="account-help">勾选该账号可访问的板块。账号设置始终可用。</p>
    <div className="account-permission-options">{selectable.map(item=><label className="account-check" key={item.path}>
     <input type="checkbox" checked={sections.includes(item.path)} onChange={event=>{
      const checked=event.target.checked
      setSections(previous=>checked?[...previous,item.path]:previous.filter(path=>path!==item.path))
     }}/>{item.label}
    </label>)}</div>
    {role==='operator'&&<p className="account-help">结算中心和历史数据包含跨产品资料，请按需授权。</p>}
   </>}
  </fieldset>
  <label>{editing?'重设密码（选填）':'初始密码'}<input name="password" type="password" autoComplete="new-password" required={!editing} {...passwordLimits}/></label>
  <p className="account-help">密码至少 12 个字符。</p>
  <label className="account-check"><input name="enabled" type="checkbox" defaultChecked={editing?.enabled??true}/>启用账号</label>
  <p className="account-help">取消勾选会立即停用该账号，其现有登录会话同时失效。</p>
  {error&&<p className="account-error" role="alert">{error}</p>}
  <div className="account-actions"><Button type="submit" disabled={busy}>{busy?'正在保存…':'保存'}</Button><Button type="button" variant="outline" disabled={busy} onClick={onClose}>取消</Button></div>
 </form>
}

function AccountManagement({account}:{account:Account}){
 const {data,error,isPending,refetch}=useQuery({queryKey:['accounts'],queryFn:()=>authRequest<{accounts:Account[]}>('accounts')})
 const [editing,setEditing]=useState<Account|null|undefined>(undefined)
 return <section className="account-panel account-management">
  <header className="account-actions"><h2>账号与权限</h2><Button type="button" variant="outline" disabled={editing!==undefined} onClick={()=>setEditing(null)}>新建账号</Button></header>
  {isPending&&<p role="status">正在加载账号…</p>}
  {error&&<p role="alert" className="account-error">{message(error)} <button type="button" onClick={()=>void refetch()}>重试</button></p>}
  {data&&<div className="account-table"><table><thead><tr><th>账号</th><th>角色</th><th>可访问板块</th><th>状态</th><th>操作</th></tr></thead><tbody>
   {data.accounts.map(row=><tr key={row.username}><td>{row.username}{row.username===account.username?'（当前）':''}</td><td>{roles[row.role]}</td><td>{row.role==='admin'?'全部板块':navigation.filter(item=>row.sections.includes(item.path)).map(item=>item.label).join('、')||'仅账号设置'}</td><td>{row.enabled?'已启用':'已停用'}</td><td>{row.username!==account.username&&<Button variant="outline" type="button" aria-label={'编辑 '+row.username} disabled={editing!==undefined} onClick={()=>setEditing(row)}>编辑</Button>}</td></tr>)}
  </tbody></table></div>}
  {editing!==undefined&&<AccountEditor editing={editing} onClose={()=>setEditing(undefined)}/>}
 </section>
}

export function AccountSettings({account}:{account:Account}){
 return <div className="account-settings">
  <PasswordForm account={account}/>
  {account.role==='admin'&&<AccountManagement account={account}/>}
 </div>
}
