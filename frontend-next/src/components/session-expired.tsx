import {Button} from './ui'
export function SessionExpired({onContinue}:{onContinue:()=>void}){
 return <main className="account-entry"><div className="account-panel account-form"><h1>登录已失效</h1>
  <p>会话已过期，看板与编辑已暂停。正在上传的文件、未保存的利润参数和配置草稿不会保留。</p>
  <p className="account-help">数据本身仍保存在本机，重新登录后可继续。</p>
  <Button onClick={onContinue}>重新登录</Button>
 </div></main>
}
