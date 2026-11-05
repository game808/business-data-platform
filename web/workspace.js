/* Navigation shell only: no business calculations or automatic financial edits. */
(function(){
 'use strict';
 // Compatibility entry for a server already running before module extraction.
 if(window===window.top&&!new URLSearchParams(location.search).has('next')){location.replace('/next/#/');return;}
 const $=id=>document.getElementById(id);
 const types={rights_product:'权益产品',micro_topup:'小额话费',qinghai_topup:'青海话费',manager_topup:'客户经理话费'};
 const views={home:'首页',analysis:'数据看板',business:'数据分析',history:'历史数据',configuration:'配置中心'};
 const sections={overview:'本月概览',month:'整月明细',year:'全年趋势',refund:'退费情况',retention:'次月留存',settlement:'结算与利润',profit:'利润分析'};
 let navigation=null,context=null,key='',pendingRestore=false,captured=false;
 const positions=new Map();
 const read=(name,fallback)=>{try{return JSON.parse(localStorage.getItem(name))??fallback;}catch(_){return fallback;}};
 const write=(name,value)=>{try{localStorage.setItem(name,JSON.stringify(value));}catch(_){}};
 const valid=target=>target&&Object.hasOwnProperty.call(views,target.view)&&(!target.type||Object.hasOwnProperty.call(types,target.type))&&(!target.section||Object.hasOwnProperty.call(sections,target.section))&&(!target.year||/^\d{4}$/.test(target.year));
 const route=target=>target.view==='analysis'?'#/analysis/'+target.type+'/'+target.section+(target.year?'/'+target.year:''):'#/'+target.view;
 function parseRoute(hash){const p=hash.replace(/^#\//,'').split('/');const target={view:p[0]};if(p[0]==='analysis')Object.assign(target,{type:p[1]||'rights_product',section:p[2]||'overview',year:p[3]||''});return valid(target)?target:{view:'home'};}
 function capture(){if(key){positions.set(key,window.scrollY);captured=true;}}
 const mobileMedia=matchMedia('(max-width:760px)');
 function sidebarAccessibility(){const mobile=mobileMedia.matches,opened=document.body.classList.contains('workspace-sidebar-open'),collapsed=document.body.classList.contains('workspace-sidebar-collapsed');const hidden=mobile?!opened:collapsed;$('appSidebar').inert=hidden;$('appSidebar').setAttribute('aria-hidden',String(hidden));document.querySelector('.shell').inert=mobile&&opened;}
 function closeSidebar(){document.body.classList.remove('workspace-sidebar-open');$('openAppSidebar').setAttribute('aria-expanded','false');sidebarAccessibility();}
 function collapseSidebar(){if(mobileMedia.matches){closeSidebar();$('openAppSidebar').focus();return;}document.body.classList.add('workspace-sidebar-collapsed');write('workspaceSidebarCollapsed',true);$('openAppSidebar').setAttribute('aria-expanded','false');sidebarAccessibility();$('openAppSidebar').focus();}
 function openSidebar(){document.body.classList.remove('workspace-sidebar-collapsed');if(mobileMedia.matches)document.body.classList.add('workspace-sidebar-open');write('workspaceSidebarCollapsed',false);$('openAppSidebar').setAttribute('aria-expanded','true');sidebarAccessibility();document.querySelector('.app-sidebar .nav-btn').focus();}
 async function navigate(target){if(!navigation||!valid(target))return;capture();closeSidebar();try{await navigation.navigate(target);}catch(error){$('workspaceStatus').textContent='打开失败：'+error.message;}}
 function sync(next){
  if(!valid(next))return;
  const nextKey=route(next),changed=key!==nextKey;
  if(changed){if(key&&!captured)positions.set(key,window.scrollY);pendingRestore=true;key=nextKey;}
  captured=false;context=next;
  $('workspaceTitle').textContent=next.view==='analysis'?types[next.type]:views[next.view];
  $('workspaceBreadcrumb').textContent=next.view==='analysis'?'数据看板 / '+sections[next.section]+(next.period?' / '+next.period:''):'业务数据平台 / 工作区';
  $('sidebarBusinessLabel').textContent=types[next.type]||'当前业务';
  document.querySelectorAll('.category-btn').forEach(button=>{const active=next.view==='analysis'&&button.dataset.fixedType===next.type;button.classList.toggle('active',active);button.setAttribute('aria-current',active?'page':'false');});
  if(location.hash!==nextKey){const old=parseRoute(location.hash),resolveLatest=next.view==='analysis'&&old.view===next.view&&old.type===next.type&&old.section===next.section&&!old.year;const fn=location.hash&&!resolveLatest?'pushState':'replaceState';history[fn]({},'',nextKey);}
  if(pendingRestore&&(next.view!=='analysis'||next.ready)){pendingRestore=false;const saved=positions.get(nextKey)||0;requestAnimationFrame(()=>window.scrollTo({top:saved,behavior:'instant'}));}
 }
 const catalog=[
  {label:'首页 · 当月业务概况',group:'首页',target:{view:'home'}},
  {label:'数据分析与总结',group:'分析',target:{view:'business'}},
  {label:'历史数据',group:'数据管理',target:{view:'history'}},
  {label:'配置中心',group:'业务设置',target:{view:'configuration'}},
  {label:'下游结算价与调价记录',group:'配置中心',target:{view:'configuration',tab:'downstream'}},
  {label:'小额话费白名单与利润规则',group:'配置中心',target:{view:'configuration',tab:'micro'}},
  {label:'青海话费金额统计规则',group:'配置中心',target:{view:'configuration',tab:'qinghai'}},
  {label:'客户经理白名单',group:'配置中心',target:{view:'configuration',tab:'manager'}}
 ];
 for(const [type,name] of Object.entries(types)){let items=['overview','month','year'];if(type==='rights_product')items.push('refund','retention');if(type==='micro_topup')items.push('profit');items.forEach(section=>catalog.push({label:name+' · '+sections[section],group:'数据看板',target:{view:'analysis',type,section}}));}
 function resolve(query){
  const q=String(query||'').replace(/\s+/g,'');if(!q)return null;
  if(/^首页$/.test(q))return {view:'home'};
  if(/上传|导入/.test(q))return {upload:true};
  if(/调价|结算价|白名单|配置|统计规则|计算规则|产品价格/.test(q)){
   let tab=/下游|调价|结算价/.test(q)?'downstream':/小额/.test(q)?'micro':/青海/.test(q)?'qinghai':/经理/.test(q)?'manager':'rights';
   return {view:'configuration',tab};
  }
  if(/历史数据|历史文件|月度数据包/.test(q))return {view:'history'};
  if(/数据分析|分析总结/.test(q))return {view:'business'};
  let type=/小额/.test(q)?'micro_topup':/青海/.test(q)?'qinghai_topup':/客户经理|经理话费/.test(q)?'manager_topup':/权益|退费|退款|留存|结算|回款|发票/.test(q)?'rights_product':null;
  if(!type)return null;
  let section=/退费|退款/.test(q)?'refund':/留存/.test(q)?'retention':/结算|回款|发票|付款/.test(q)?'settlement':/全年|年度|趋势/.test(q)?'year':/整月|月度|明细|面值/.test(q)?'month':/利润/.test(q)&&type==='micro_topup'?'profit':'overview';
  if(type!=='rights_product'&&['refund','retention','settlement'].includes(section))return null;
  return {view:'analysis',type,section};
 }
 async function runCommand(query){const target=resolve(query);if(!target){$('workspaceStatus').textContent='暂未找到对应功能。可以输入“权益产品退费”“青海话费整月明细”或“下游调价”，也可以从左侧选择。';return false;}if(target.upload){navigation.upload();return true;}$('workspaceStatus').textContent='已打开对应工作区，统计数据按平台现有规则计算。';await navigate(target);return true;}
 $('closeAppSidebar').addEventListener('click',collapseSidebar);$('openAppSidebar').addEventListener('click',openSidebar);$('sidebarScrim').addEventListener('click',()=>{closeSidebar();$('openAppSidebar').focus();});
 $('openAppSidebar').setAttribute('aria-controls','appSidebar');$('openAppSidebar').setAttribute('aria-expanded','false');
 document.addEventListener('keydown',event=>{if(event.key==='Escape'&&document.body.classList.contains('workspace-sidebar-open')){closeSidebar();$('openAppSidebar').focus();}});
 window.addEventListener('popstate',()=>navigate(parseRoute(location.hash)));
 window.addEventListener('message',event=>{if(event.origin!==location.origin)return;const settlement=document.getElementById('settlementFrame');if(event.source===$('configurationFrame').contentWindow&&event.data?.kind==='workspace:configuration-close')navigate({view:'analysis'});if(settlement&&event.source===settlement.contentWindow&&event.data?.kind==='workspace:open-configuration'){const tab=['downstream','penalties'].includes(event.data.tab)?event.data.tab:'downstream';if(new URLSearchParams(location.search).get('next')==='1'&&window.parent!==window)window.parent.postMessage({kind:'next:navigate',path:'/configuration',tab},location.origin);else navigate({view:'configuration',tab});}});
 // The icon rail stays visible by default on desktop.
 document.body.classList.remove('workspace-sidebar-collapsed');
 sidebarAccessibility();mobileMedia.addEventListener('change',()=>{closeSidebar();sidebarAccessibility();});
 let profile={name:'本地用户',avatar:''},avatarDraft='',profileLoading=false;
 async function profileApi(method,value){const r=await fetch('/api/profile',{method,headers:{'X-Dashboard-Request':'1','Content-Type':'application/json'},...(value?{body:JSON.stringify(value)}:{})});const d=await r.json();if(!r.ok)throw Error(d.error||'个人设置读取失败');return d;}
 function paintProfile(){const img=$('profileAvatar');img.hidden=!profile.avatar;if(profile.avatar)img.src=profile.avatar;else img.removeAttribute('src');$('profileInitial').hidden=!!profile.avatar;$('profileInitial').textContent=profile.name.slice(0,1);$('profileButton').title=profile.name+' · 个人外观设置';$('profileButton').setAttribute('aria-label',profile.name+'，个人外观设置');}
 function previewAvatar(){const img=$('profilePreview');img.hidden=!avatarDraft;if(avatarDraft)img.src=avatarDraft;else img.removeAttribute('src');}
 $('profileButton').onclick=()=>{$('profileName').value=profile.name;avatarDraft=profile.avatar;previewAvatar();$('profileMessage').textContent='';$('profileFile').value='';$('profileDialog').showModal();};
 $('closeProfile').onclick=()=>$('profileDialog').close();$('profileDialog').addEventListener('click',e=>{if(e.target===$('profileDialog'))$('profileDialog').close();});$('profileDialog').addEventListener('close',()=>$('profileButton').focus());
 $('clearProfileAvatar').onclick=()=>{avatarDraft='';$('profileFile').value='';previewAvatar();};
 $('profileFile').onchange=async e=>{const file=e.target.files[0];if(!file)return;if(!['image/png','image/jpeg','image/webp'].includes(file.type)||file.size>8*1024*1024){$('profileMessage').textContent='请选择8MB以内的PNG、JPEG或WebP图片。';e.target.value='';return;}profileLoading=true;$('saveProfile').disabled=true;let url='';try{url=URL.createObjectURL(file);const image=new Image();image.src=url;await image.decode();const canvas=document.createElement('canvas');canvas.width=canvas.height=256;const ctx=canvas.getContext('2d');ctx.fillStyle='#f1effb';ctx.fillRect(0,0,256,256);const size=Math.min(image.naturalWidth,image.naturalHeight);ctx.drawImage(image,(image.naturalWidth-size)/2,(image.naturalHeight-size)/2,size,size,0,0,256,256);avatarDraft=canvas.toDataURL('image/jpeg',.88);previewAvatar();$('profileMessage').textContent='头像预览已更新，点击保存生效。';}catch(_){$('profileMessage').textContent='图片无法读取，请更换图片。';}finally{if(url)URL.revokeObjectURL(url);profileLoading=false;$('saveProfile').disabled=false;}};
 $('profileForm').onsubmit=async e=>{e.preventDefault();if(profileLoading)return;$('saveProfile').disabled=true;try{profile=await profileApi('POST',{name:$('profileName').value.trim(),avatar:avatarDraft});paintProfile();$('profileDialog').close();}catch(error){$('profileMessage').textContent=error.message;}finally{$('saveProfile').disabled=false;}};
 $('profileButton').disabled=true;
 profileApi('GET').then(d=>{profile=d;paintProfile();$('profileButton').disabled=false;}).catch(()=>{$('profileButton').disabled=true;$('profileButton').title='个人设置读取失败，请刷新页面重试';});
 window.platformWorkspace={navigate,capture,sync,beforeNavigate:function(){capture();closeSidebar();},bind:function(api){navigation=api;navigate(parseRoute(location.hash));}};
})();
