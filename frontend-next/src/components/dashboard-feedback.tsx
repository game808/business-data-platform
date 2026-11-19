import {ArrowUpRight,ArrowDownRight,ChartNoAxesCombined,ArrowRight,Info} from 'lucide-react'
import {Button,Card} from './ui'
import {pct} from '../api'
export function Change({label,value,className}:{label:string,value:number|null|undefined,className?:string}){return <span aria-label={`${label}${value==null?'暂无数据':value>0?'增长 '+pct(value):value<0?'下降 '+pct(value):'持平'}`} className={`change ${value==null||value===0?'neutral':value>0?'positive':'negative'}${className?' '+className:''}`}>{value!=null&&value!==0&&(value>0?<ArrowUpRight size={13}/>:<ArrowDownRight size={13}/>)}{label} {pct(value)}</span>}
export function Loading(){return <div className="skeleton-grid" role="status" aria-label="正在加载数据">{[1,2,3,4].map(n=><div className="card skeleton" key={n}><span/><span/><span/></div>)}</div>}
export function ErrorState({error,retry}:{error:Error,retry:()=>void}){return <Card className="error-state" role="alert"><Info/><h2>数据暂时无法读取</h2><p>{error.message}</p><Button variant="outline" onClick={retry}>重新加载</Button></Card>}
export function Empty({business='青海话费'}:{business?:string}){return <Card className="empty-state"><ChartNoAxesCombined size={32}/><h2>尚未导入{business}数据</h2><p>上传对应的 Excel 或 CSV 后，系统会按现有统计规则生成看板。</p><a className="button button-primary" href="#/upload">前往上传数据<ArrowRight size={15}/></a></Card>}
