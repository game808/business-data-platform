import {request,labels,type BusinessType} from './api'
export type MonthlyGroup={groupId:string,businessType:string,month:string,rowCount:number,fileSize:number,datasetIds:string[],originalFileNames:string[],storageNames:string[],formats:string[],latestCreatedAt:string,status:string,sourceFileCount:number}
export type Backup={id:string,created_at:string,file_count:number}
export const businessName=(type:string)=>labels[type as BusinessType]||({rights_retention:'权益留存',rights_refund:'权益退费',topup_total:'综合话费'}[type])||type
export function groupIdsToDatasetIds(groups:MonthlyGroup[],selected:string[]){return [...new Set(groups.filter(g=>selected.includes(g.groupId)).flatMap(g=>g.datasetIds))]}
export function affectedGroups(groups:MonthlyGroup[],selected:string[]){const ids=new Set(groupIdsToDatasetIds(groups,selected));return groups.filter(g=>!selected.includes(g.groupId)&&g.datasetIds.some(id=>ids.has(id)))}
export function validateFile(file:Pick<File,'name'|'size'>){if(!/\.(xlsx|csv|tsv|txt)$/i.test(file.name))throw Error('请选择 XLSX、CSV 或 TSV 文件；旧版 XLS 请先另存为 XLSX');if(file.size===0)throw Error('文件为空');if(file.size>100*1024*1024)throw Error('文件超过100MB限制')}
export type UploadResult={datasetId:string,fileName:string,rowCount:number,businessType:string,importSummary?:{newRows?:number,retentionRows?:number,refundRows?:number,pendingRows?:number},retentionImportIssues?:{count?:number}|unknown}
export type UploadStage='uploading'|'reading'|'checking'|'saving'|'updating'|'done'
export function uploadFile(file:File,type:string,month:string,onProgress:(percent:number)=>void,onStage?:(stage:UploadStage)=>void):Promise<UploadResult>{
 validateFile(file);return new Promise((resolve,reject)=>{
 const xhr=new XMLHttpRequest(),id=crypto.randomUUID().replaceAll('-','');let timer:ReturnType<typeof setInterval>|undefined,polling=false,finished=false;
 const stop=()=>{finished=true;if(timer)clearInterval(timer)};
 xhr.open('POST','/api/upload');xhr.setRequestHeader('X-Dashboard-Request','1');xhr.setRequestHeader('X-Upload-Id',id);xhr.setRequestHeader('X-Filename',encodeURIComponent(file.name));xhr.setRequestHeader('X-Business-Type',type);if(month)xhr.setRequestHeader('X-Retention-Month',month);
 onStage?.('uploading');xhr.upload.onprogress=e=>{if(e.lengthComputable)onProgress(Math.round(e.loaded/e.total*100))};
 xhr.upload.onload=()=>{onProgress(100);onStage?.('reading');timer=setInterval(async()=>{if(polling||finished)return;polling=true;try{const s=await request<{stage:string}>('/api/upload-progress?id='+id);if(!finished&&['reading','checking','saving'].includes(s.stage))onStage?.(s.stage as UploadStage)}catch{}finally{polling=false}},800)};
 xhr.onload=()=>{stop();let result;try{result=JSON.parse(xhr.responseText)}catch{reject(Error('服务响应异常，请先查看历史数据确认是否已保存'));return}if(xhr.status>=200&&xhr.status<300){window.dispatchEvent(new Event('next:data-changed'));resolve(result)}else reject(Error(result.error||'上传失败'))};
 xhr.onerror=()=>{stop();reject(Error('连接中断，请先查看历史数据确认是否已保存，再决定是否重试'))};xhr.onabort=()=>{stop();reject(Error('上传已中断，请查看历史数据确认保存状态'))};xhr.send(file)
 })
}
export const getGroups=(signal?:AbortSignal)=>request<{groups:MonthlyGroup[]}>('/api/monthly-datasets',signal)
export function bytesLabel(value:number){if(!value)return '未记录';const units=['B','KB','MB','GB'];let i=0,size=value;while(size>=1024&&i<units.length-1){size/=1024;i++}return `${size.toFixed(i?1:0)} ${units[i]}`}

export function historyTargets(businessType:string,month:string){
 const year=month.slice(0,4);
 if(businessType==='topup_total')return [{path:'/qinghai',label:'青海该月',search:{year,month}},{path:'/micro',label:'小额该月',search:{year,month}}];
 // Retention/refund package months are observation/registration months, not booking months.
 if(businessType==='rights_retention'||businessType==='rights_refund')return [{path:'/rights',label:businessType==='rights_retention'?'查看留存':'查看退费',search:{year,tab:businessType==='rights_retention'?'retention':'refund'}}];
 return [{path:({rights_product:'/rights',qinghai_topup:'/qinghai',micro_topup:'/micro',manager_topup:'/manager'} as Record<string,string>)[businessType]||'/',label:'查看该月',search:{year,month}}]
}
