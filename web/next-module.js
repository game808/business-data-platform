'use strict';
(()=>{
 const root=document.documentElement;
 const systemTheme=window.matchMedia?.('(prefers-color-scheme: dark)');
 const syncTheme=()=>{
  let preference;
  try{preference=localStorage.getItem('next-theme');}catch{}
  root.dataset.theme=preference==='light'||preference==='dark'?preference:systemTheme?.matches?'dark':'light';
 };
 syncTheme();
 if(window.parent===window||root.dataset.nextEmbedded!=='1'){
  systemTheme?.addEventListener('change',()=>{syncTheme();window.dispatchEvent(new Event('resize'));});
  return;
 }
 try{
  const parentTheme=window.parent.document.documentElement.dataset.theme;
  if(parentTheme==='light'||parentTheme==='dark')root.dataset.theme=parentTheme;
 }catch{}
 window.addEventListener('error',event=>{if(event.target instanceof HTMLScriptElement)window.parent.postMessage({kind:'next:error',message:'模块脚本加载失败，请重新打开页面。'},location.origin);else if(event.message)window.parent.postMessage({kind:'next:error',message:event.message},location.origin);},true);
 window.addEventListener('unhandledrejection',event=>window.parent.postMessage({kind:'next:error',message:String(event.reason?.message||event.reason||'模块加载异常')},location.origin));
 let readOnly=true,viewportHeight=window.innerHeight;const locked=new Set(),downloads=new Map();
 const isWrite=button=>/保存|删除|恢复|添加|移除|登记|识别|填入|应用|重新核算|同步扣罚|更新办理|复制上月|确认本月核算|确认并保存版本|确认已核实|撤销处理|生成账单|^处理$/.test(button.textContent||'');
 function syncReadOnlyNotice(){
 if(window.parent===window)return;
 let notice=document.querySelector('#nextReadOnlyNotice');
 if(!readOnly){notice?.remove();return;}
 if(notice)return;
 if(typeof document.createElement!=='function'||typeof document.body?.prepend!=='function')return;
 notice=document.createElement('p');notice.id='nextReadOnlyNotice';
 notice.className='next-readonly-notice';notice.setAttribute('role','status');
 notice.textContent='当前为只读模式，修改操作已停用';
 document.body.prepend(notice);
}
function lockWrites(){syncReadOnlyNotice();if(!readOnly){locked.forEach(b=>{b.disabled=false;b.removeAttribute('title');});locked.clear();return;}const lock=el=>{if(el&&!el.disabled){locked.add(el);el.disabled=true;el.title='当前为只读模式，修改操作不可用';}};document.querySelectorAll('button,input[type=file]').forEach(b=>{if(b.matches('input[type=file]')||isWrite(b))lock(b);});document.querySelectorAll('td input,td select,td textarea,#panels input,#panels select,#panels textarea,dialog input,dialog select,dialog textarea').forEach(lock);}
 const allowed=new Set(['/','/configuration','/settlement','/settlement-prices','/settlement-penalties','/settlement-statements']);
 const relay=state=>{if(!state)return;readOnly=state.readOnly!==false;viewportHeight=Math.max(200,Math.min(window.innerHeight,Number(state.viewportHeight)||window.innerHeight));document.documentElement.style.setProperty('--embedded-viewport-height',viewportHeight+'px');lockWrites();document.documentElement.dataset.theme=state.theme==='dark'?'dark':'light';document.querySelectorAll('iframe').forEach(f=>f.contentWindow?.postMessage({kind:'next:state',...state},location.origin));window.dispatchEvent(new Event('resize'));requestAnimationFrame(()=>document.querySelectorAll('canvas').forEach(c=>{if(c.getClientRects().length&&c._themeRedraw)c._themeRedraw();}));};
 window.addEventListener('message',e=>{if(e.origin!==location.origin||e.source!==window.parent)return;if(e.data?.kind==='next:download-result'){const child=downloads.get(e.data.id);if(child){downloads.delete(e.data.id);child.postMessage(e.data,location.origin);}return;}if(e.data?.kind==='next:state')relay(e.data);if(e.data?.kind==='next:period'&&window.platformWorkspace?.navigate){if(e.data.shellPeriod)root.dataset.shellPeriod='1';window.platformWorkspace.navigate({view:'analysis',type:'rights_product',year:e.data.year,month:e.data.month,section:e.data.section||'month',entity:e.data.entity});}if(e.data?.kind==='next:export')document.querySelector('#globalExportBtn')?.click();if(e.data?.kind==='next:year'&&/^\d{4}$/.test(e.data.year)){const select=document.querySelector('#fixedYearFilter');if(select&&[...select.options].some(o=>o.value===e.data.year)){select.value=e.data.year;select.dispatchEvent(new Event('change',{bubbles:true}));}else window.parent.postMessage({kind:'next:year-unavailable',year:e.data.year},location.origin);}if(e.data?.kind==='next:refresh'){if(e.data.discardConfirmed&&location.pathname==='/configuration'){window.dispatchEvent(new Event('platform:reload-confirmed'));return;}const b=document.querySelector('#globalRefreshBtn, #reload, #load, #refresh');b?.click();}});
 function embedFrame(frame){const src=frame.getAttribute('src');if(!src)return;const u=new URL(src,location.href);if(u.origin===location.origin&&allowed.has(u.pathname)&&u.searchParams.get('next')!=='1'){u.searchParams.set('next','1');frame.src=u.pathname+u.search+u.hash;}}
 const frames=new MutationObserver(records=>{lockWrites();for(const r of records){if(r.type==='attributes'&&r.target instanceof HTMLIFrameElement)embedFrame(r.target);for(const n of r.addedNodes)if(n instanceof Element){if(n instanceof HTMLIFrameElement)embedFrame(n);n.querySelectorAll('iframe').forEach(embedFrame);}}});
 frames.observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['src']});document.querySelectorAll('iframe').forEach(embedFrame);
 document.addEventListener('click',e=>{const b=e.target.closest('button');if(readOnly&&b&&isWrite(b)){e.preventDefault();e.stopImmediatePropagation();return;}const a=e.target.closest('a[href]');if(!a||a.target==='_blank'||a.hasAttribute('download'))return;const u=new URL(a.href,location.href);if(u.origin!==location.origin)return;if(u.pathname==='/configuration'){e.preventDefault();e.stopPropagation();window.parent.postMessage({kind:'next:navigate',path:'/configuration',tab:u.searchParams.get('tab')||'rights'},location.origin);return;}if(u.pathname==='/'&&!u.hash){e.preventDefault();window.parent.postMessage({kind:'next:navigate',path:'/'},location.origin);return;}if(allowed.has(u.pathname)){e.preventDefault();u.searchParams.set('next','1');location.href=u.pathname+u.search+u.hash;}},true);
 const reportDirty=event=>{const input=event.target;if(!(input instanceof Element))return;const editing=input.matches('#note')||!!input.closest('#panels,td,dialog,form');if(editing)window.parent.postMessage({kind:'next:dirty'},location.origin);};
 document.addEventListener('input',reportDirty);
 document.addEventListener('change',reportDirty);
 window.addEventListener('platform:data-changed',()=>window.parent.postMessage({kind:'next:changed'},location.origin));
 window.addEventListener('message',e=>{if(e.origin!==location.origin||![...document.querySelectorAll('iframe')].some(f=>f.contentWindow===e.source))return;if(e.data?.kind==='next:download'){if(!(e.data.blob instanceof Blob)){e.source.postMessage({kind:'next:download-result',id:e.data.id,ok:false,error:'下载内容无效，请重试'},location.origin);return;}
   if(e.data.blob.size>20*1024*1024){e.source.postMessage({kind:'next:download-result',id:e.data.id,ok:false,error:'文件超过 20MB，请缩小导出范围后重试'},location.origin);return;}downloads.set(e.data.id,e.source);window.parent.postMessage(e.data,location.origin);return;}if(e.data?.kind==='next:size'&&Number.isFinite(e.data.height)){const frame=[...document.querySelectorAll('iframe')].find(f=>f.contentWindow===e.source);if(frame){frame.dataset.naturalHeight=String(Math.max(200,Math.min(100000,e.data.height)));if(frame.dataset.dialogOpen!=='1'&&Math.abs(frame.clientHeight-e.data.height)>2)frame.style.height=frame.dataset.naturalHeight+'px';}return;}if(e.data?.kind==='next:dialog'){const frame=[...document.querySelectorAll('iframe')].find(f=>f.contentWindow===e.source);if(frame){frame.dataset.dialogOpen=e.data.open?'1':'0';frame.style.height=(e.data.open?viewportHeight:Number(frame.dataset.naturalHeight)||980)+'px';if(e.data.open)frame.scrollIntoView({block:'start'});}return;}if(['next:ready','next:changed','next:dirty','next:navigate'].includes(e.data?.kind)){if(e.data.kind==='next:ready')e.source.postMessage({kind:'next:state',theme:document.documentElement.dataset.theme,readOnly,viewportHeight},location.origin);else window.parent.postMessage(e.data,location.origin);}});
 let sizePending=false;
 const reportSize=()=>{if(sizePending)return;sizePending=true;requestAnimationFrame(()=>{sizePending=false;const main=document.querySelector('body>main')||document.querySelector('.shell')||document.body;window.parent.postMessage({kind:'next:size',height:Math.ceil(main.getBoundingClientRect().height+32)},location.origin);});};
 let dialogOpen=false;const reportDialog=()=>{const open=!!document.querySelector('dialog[open]');if(open!==dialogOpen){dialogOpen=open;window.parent.postMessage({kind:'next:dialog',open},location.origin);reportSize();}};new MutationObserver(reportDialog).observe(document.body,{subtree:true,attributes:true,attributeFilter:['open'],childList:true});
 new ResizeObserver(reportSize).observe(document.body);reportSize();
 window.parent.postMessage({kind:'next:ready'},location.origin);
})();
