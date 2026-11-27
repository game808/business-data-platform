import {useEffect,useState} from 'react'
import {useQuery,useQueryClient} from '@tanstack/react-query'
import {useForm} from 'react-hook-form'
import {z} from 'zod'
import {zodResolver} from '@hookform/resolvers/zod'
import {request} from '../api'
import {Button,Modal} from './ui'
export type Profile={name:string,avatar:string}
const profileSchema=z.object({name:z.string().trim().min(1,'请填写显示名称').max(50,'名称最多50个字')})
export function ProfileSettings({open,onOpenChange,readOnly=false}:{open:boolean,onOpenChange:(v:boolean)=>void,readOnly?:boolean}){
 const client=useQueryClient(),profile=useQuery({queryKey:['profile'],queryFn:({signal})=>request<Profile>('/api/profile',signal)})
 const {register,handleSubmit,reset,formState:{errors}}=useForm({resolver:zodResolver(profileSchema)})
 const [avatar,setAvatar]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('')
 useEffect(()=>{if(open&&profile.data){reset({name:profile.data.name});setAvatar(profile.data.avatar);setError('')}},[open,profile.data,reset])
 async function fileChanged(file?:File){if(!file)return;if(!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>8*1024*1024){setError('请选择8MB以内的PNG、JPEG或WebP图片');return}setBusy(true);let url='';try{url=URL.createObjectURL(file);const image=new Image();image.src=url;await image.decode();const canvas=document.createElement('canvas');canvas.width=canvas.height=256;const context=canvas.getContext('2d')!;context.fillStyle=getComputedStyle(document.documentElement).getPropertyValue('--avatar-fill').trim()||'white';context.fillRect(0,0,256,256);const size=Math.min(image.naturalWidth,image.naturalHeight);context.drawImage(image,(image.naturalWidth-size)/2,(image.naturalHeight-size)/2,size,size,0,0,256,256);setAvatar(canvas.toDataURL('image/jpeg',.88));setError('')}catch{setError('图片无法读取，请选择其他图片')}finally{URL.revokeObjectURL(url);setBusy(false)}}
 return <Modal open={open} onOpenChange={onOpenChange} title="个人外观设置" description={readOnly?"当前入口是只读验证副本，个人设置仅可查看。":"设置个人头像与显示名称。"}>{profile.isError?<><p role="alert">{profile.error.message}</p><Button onClick={()=>profile.refetch()}>重新读取</Button></>:profile.isPending?<p>正在加载…</p>:<form onSubmit={handleSubmit(async values=>{setBusy(true);setError('');try{const result=await request<Profile>('/api/profile',undefined,{...values,avatar});client.setQueryData(['profile'],result);onOpenChange(false)}catch(e){setError((e as Error).message)}finally{setBusy(false)}})}><label>显示名称<input disabled={readOnly} {...register('name')} maxLength={50}/></label>{errors.name&&<p role="alert">{errors.name.message}</p>}<label>更换头像<input disabled={readOnly} type="file" accept="image/jpeg,image/png,image/webp" onChange={e=>fileChanged(e.target.files?.[0])}/></label><div className="profile-preview">{avatar&&<img src={avatar} alt="头像预览"/>}<Button type="button" variant="outline" disabled={busy||readOnly} onClick={()=>setAvatar('')}>恢复默认头像</Button></div>{error&&<p role="alert" className="form-error">{error}</p>}<Button type="submit" disabled={busy||readOnly}>{busy?'正在处理…':'保存设置'}</Button></form>}</Modal>
}
