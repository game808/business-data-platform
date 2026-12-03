'use strict';
const $=id=>document.getElementById(id);
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const sources=[['face_value','充值面值'],['sales_price','销售价'],['raw_amount','原始充值金额 / 实付金额']];
let loaded=null,pending=null,dirty=false,busy=false;
const definitions={
  upstream:[['name','产品名称 / 省份','text'],['amount','结算单价','number']],
  amounts:[['distributor','分销商标准名称','text'],['source','金额来源','select'],['multiplier','金额倍数','number']]
};
function row(kind,value={}){
  const tr=document.createElement('tr');
  tr.innerHTML=definitions[kind].map(([key,label,type])=>'<td>'+(type==='select'?'<select data-field="'+key+'" aria-label="'+label+'">'+sources.map(([v,n])=>'<option value="'+v+'" '+(value[key]===v?'selected':'')+'>'+n+'</option>').join('')+'</select>':'<input data-field="'+key+'" aria-label="'+label+'" type="'+type+'" '+(type==='number'?'min="0" step="'+(key==='multiplier'?'0.0001':'0.01')+'"':'')+' required value="'+esc(value[key]??(key==='multiplier'?'1':''))+'">')+'</td>').join('')+'<td><button type="button" class="remove" data-remove>移除</button></td>';
  $(kind).append(tr);
}
function readRows(kind){return [...$(kind).children].map(tr=>Object.fromEntries([...tr.querySelectorAll('[data-field]')].map(input=>[input.dataset.field,input.value.trim()])));}
function lines(value){const values=value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);if(new Set(values).size!==values.length)throw Error('名单中存在重复名称，请检查');return values;}
function aliases(value){const result={};for(const line of value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean)){const i=line.indexOf('=');if(i<1||!line.slice(i+1).trim())throw Error('名称映射请按“原名称 = 标准名称”填写');const from=line.slice(0,i).trim(),to=line.slice(i+1).trim();if(Object.prototype.hasOwnProperty.call(result,from))throw Error('名称映射存在重复原名称');Object.defineProperty(result,from,{value:to,enumerable:true});}return result;}
function aliasText(value){return Object.entries(value||{}).map(([a,b])=>a+' = '+b).join('\n');}
function status(text,error=false){
 $('status').textContent=text;
 $('status').classList.toggle('error',error);
 if(text)$('status').scrollIntoView({block:'nearest',behavior:'smooth'});
 reviewError(error&&text?text:'');
}
function reviewError(text){
 const review=$('review');if(!review)return;
 let line=$('reviewError');
 if(!line&&!text)return;
 if(!line){
  line=document.createElement('p');line.id='reviewError';line.className='error';
  line.setAttribute('role','alert');
  review.querySelector('.dialog-actions').before(line);
 }
 line.textContent=text||'';line.hidden=!text;
}
async function api(url,options={}){const response=await fetch(url,{...options,headers:{'Content-Type':'application/json','X-Dashboard-Request':'1',...(options.headers||{})}});const data=await response.json();if(!response.ok)throw Error(data.error||'请求失败');if(options.method==='POST')window.dispatchEvent(new Event('platform:data-changed'));return data;}
const allocationLabels={distributor:'待拆分的分销商',directChannels:'直接识别渠道（每行一个）',phoneChannels:'按号码匹配的渠道（每行一个）',managerChannel:'客户经理渠道名称',leafManager:'特殊客户经理姓名',leafChannel:'特殊客户经理归属渠道',matchToleranceSeconds:'时间匹配容差（秒，0–60）'};
let ownerOptions={};
function render(){
 const {rules:r,whitelist:w}=loaded.settings;
 for(const [kind,owners] of Object.entries(ownerOptions)){
  const mapping=loaded.settings.ownerAssignments?.[kind]||{};
  const names=[...new Set([...(loaded.ownerCandidates?.[kind]||[]),...Object.keys(mapping)])];
  const host=$(kind==='manager_topup'?'managerOwners':'microOwners');
  host.innerHTML=names.length?'<div class="owner-assignment-scroll"><table class="owner-assignment-table"><thead><tr><th>'+(kind==='manager_topup'?'地市':'渠道')+'</th>'+owners.map(owner=>'<th>'+esc(owner)+'</th>').join('')+'</tr></thead><tbody>'+names.map(name=>'<tr data-assignment-name="'+esc(name)+'"><th scope="row">'+esc(name)+'</th>'+owners.map(owner=>'<td><input type="checkbox" data-owner-name="'+esc(owner)+'" aria-label="'+esc(name+'归属'+owner)+'" '+(mapping[name]===owner?'checked':'')+'></td>').join('')+'</tr>').join('')+'</tbody></table></div>':'<p>暂无已识别的'+(kind==='manager_topup'?'地市':'渠道')+'，上传对应业务数据后可勾选分配。</p>';
 }
 for(const kind of Object.keys(definitions))$(kind).replaceChildren();
 Object.entries(r.upstreamPrices).forEach(([name,amount])=>row('upstream',{name,amount}));
 r.qinghaiAmounts.distributors.forEach(v=>row('amounts',v));
 $('excludedChannels').value=(w.excludedChannels||[]).join('\n');
 $('microExcludedDistributors').value=(w.microExcludedDistributors||[]).join('\n');
 $('microAliases').value=aliasText(w.aliases.micro_topup);
 $('managerAliases').value=aliasText(w.aliases.manager_topup);
 $('managerExclusions').value=(r.managerStoreKeywords||[]).join('\n');
 $('qinghaiAliases').value=aliasText(w.aliases.qinghai_topup);$('purchaseKeywords').value=r.purchaseChannelKeywords.qinghai_topup.join('\n');$('defaultSource').value=r.qinghaiAmounts.defaultSource;
 $('deduction').value=Number((Number(r.profitRules.deductionRate)*100).toFixed(8));$('directDistributors').value=r.profitRules.directDistributors.join('\n');$('directKeywords').value=r.profitRules.directChannelKeywords.join('\n');$('qinghaiExempt').checked=r.profitRules.qinghaiExempt;$('profitExcluded').value=(r.profitRules.profitExcludedDistributors||[]).join('\n');
 $('allocationFields').innerHTML=Object.entries(allocationLabels).map(([key,label])=>'<label>'+label+(Array.isArray(r.changchuan[key])?'<textarea data-allocation="'+key+'" rows="4">'+esc(r.changchuan[key].join('\n'))+'</textarea>':'<input data-allocation="'+key+'" value="'+esc(r.changchuan[key])+'" '+(key==='matchToleranceSeconds'?'type="number" min="0" max="60" step="1"':'')+'>')+'</label>').join('');
 $('history').innerHTML=loaded.history.map(h=>'<tr><td>v'+esc(h.version)+'</td><td>'+esc(h.effective_from?.slice(0,7)||'历史基线')+'</td><td>'+esc(h.created_at)+'</td><td>'+esc(h.note)+'</td></tr>').join('')||'<tr><td colspan="4">尚无修改，正在使用原有配置。</td></tr>';
 const currentMonth=new Date().toLocaleDateString('sv-SE',{timeZone:'Asia/Shanghai'}).slice(0,7);$('effectiveFrom').value=loaded.editingMonth||currentMonth;
 $('note').value='';dirty=false;$('save').disabled=false;
}
function settings(){
 const result=JSON.parse(JSON.stringify(loaded.settings)),r=result.rules,w=result.whitelist;
 r.upstreamPrices={};for(const v of readRows('upstream')){if(!v.name||Object.prototype.hasOwnProperty.call(r.upstreamPrices,v.name))throw Error('产品或省份名称不能为空或重复');Object.defineProperty(r.upstreamPrices,v.name,{value:v.amount,enumerable:true});}
 if(!Object.keys(r.upstreamPrices).length)throw Error('至少保留一个权益产品价格');
 r.qinghaiAmounts={defaultSource:$('defaultSource').value,distributors:readRows('amounts')};
 w.microExcludedDistributors=lines($('microExcludedDistributors').value);
 w.excludedChannels=lines($('excludedChannels').value);

 r.managerStoreKeywords=lines($('managerExclusions').value);
 w.aliases={...w.aliases,micro_topup:aliases($('microAliases').value),manager_topup:aliases($('managerAliases').value),qinghai_topup:aliases($('qinghaiAliases').value)};
 for(const kind of ['micro_topup','manager_topup'])w[kind]=[...new Set([...w[kind],...Object.values(w.aliases[kind])])];
 result.ownerAssignments={};
 for(const [kind,owners] of Object.entries(ownerOptions)){
  const mapping={};
  const host=$(kind==='manager_topup'?'managerOwners':'microOwners');
  for(const input of host.querySelectorAll('input[data-owner-name]:checked')){
   const name=input.closest('[data-assignment-name]').dataset.assignmentName;
   if(Object.prototype.hasOwnProperty.call(mapping,name))throw Error(name+' 已分配给其他负责人');
   Object.defineProperty(mapping,name,{value:input.dataset.ownerName,enumerable:true});
  }
  result.ownerAssignments[kind]=mapping;
 }
 w.qinghai_topup=[...new Set([...w.qinghai_topup,...Object.values(w.aliases.qinghai_topup)])];
 r.purchaseChannelKeywords.qinghai_topup=lines($('purchaseKeywords').value);
 r.profitRules={deductionRate:String(Number($('deduction').value)/100),directDistributors:lines($('directDistributors').value),directChannelKeywords:lines($('directKeywords').value),qinghaiExempt:$('qinghaiExempt').checked,profitExcludedDistributors:lines($('profitExcluded').value)};
 for(const input of document.querySelectorAll('[data-allocation]')){const key=input.dataset.allocation;r.changchuan[key]=Array.isArray(r.changchuan[key])?lines(input.value):key==='matchToleranceSeconds'?Number(input.value):input.value.trim();}
 return result;
}
const changeLabels={microExcludedDistributors:'小额话费排除名单',excludedChannels:'排除统计渠道',upstreamPrices:'权益产品价格',managerWhitelist:'客户经理姓名白名单',managerExclusions:'客户经理排除规则',profitRules:'话费利润规则',qinghaiAmounts:'青海金额统计规则',purchaseChannelKeywords:'青海进货渠道关键字',changchuan:'渠道分配规则',micro_topup:'小额话费白名单',manager_topup:'客户经理地市白名单',qinghai_topup:'青海名称目录',aliases:'渠道名称映射'};
const fieldLabels={deductionRate:'销售价扣费比例',directDistributors:'免扣费分销商',directChannelKeywords:'免扣费进货渠道关键字',qinghaiExempt:'青海渠道免扣费',profitExcludedDistributors:'只计金额不计利润的分销商',defaultSource:'默认金额来源',distributors:'分销商单独金额规则',name:'名称',amount:'单价',effective:'生效日期',distributor:'分销商',source:'金额来源',multiplier:'倍数',qinghai_topup:'青海话费',micro_topup:'小额话费',manager_topup:'客户经理话费',rights_product:'权益产品',...allocationLabels};
function describe(value,key=''){if(key==='deductionRate')return Number(value)*100+'%';if(typeof value==='boolean')return value?'是':'否';if(value==null)return '未设置';if(Array.isArray(value))return value.length?value.map(v=>describe(v)).join('；'):'未设置';if(typeof value==='object')return Object.entries(value).map(([k,v])=>(fieldLabels[k]||k)+'：'+describe(v,k)).join('；');return sources.find(([code])=>code===value)?.[1]||String(value);}
function changes(before,after){const result=[];for(const group of ['rules','whitelist'])for(const [key,value] of Object.entries(after[group])){if(JSON.stringify(value)!==JSON.stringify(before[group][key]))result.push((changeLabels[key]||key)+'：'+describe(before[group][key])+' → '+describe(value));}if(JSON.stringify(before.ownerAssignments||{})!==JSON.stringify(after.ownerAssignments||{}))result.push('负责人归属：'+describe(before.ownerAssignments)+' → '+describe(after.ownerAssignments));return result;}
async function load(confirmed=false){if(busy)return;if(dirty&&confirmed!==true&&!confirm('有未保存的配置，重新载入将丢弃这些修改，是否继续？'))return;busy=true;try{const month=$('effectiveFrom').value||new Date().toLocaleDateString('sv-SE',{timeZone:'Asia/Shanghai'}).slice(0,7);loaded=await api('/api/configuration?month='+encodeURIComponent(month));ownerOptions=loaded.ownerOptions||{};render();status('');}catch(e){status(e.message,true);}finally{busy=false;}}

document.querySelector('main').addEventListener('input',e=>{if(e.target.id==='note'||e.target.closest('#panels'))dirty=true;});

/* 权益产品预测（留存 / 退费 12 个月） */
let forecastState={version:0,products:{}},forecastProducts=[]
function forecastInputs(){return [...$('forecastRows').querySelectorAll('input[data-forecast]')];}
function renderForecastInputs(){
 const name=forecastProductName();const item=forecastState.products[name]||{};
 const rows=$('forecastRows').querySelectorAll('tr');
 const sharedSelect=$('forecastSharedFrom');
 if(sharedSelect){
  const sources=Object.keys(forecastState.products).filter(key=>!forecastState.products[key].sharedFrom);
  sharedSelect.innerHTML='<option value="">不使用（单独配置）</option>'+sources.map(key=>`<option value="${esc(key)}">${esc(key)}</option>`).join('');
  sharedSelect.value=item.sharedFrom||'';
  const note=$('forecastSharedNote');
  if(note)note.textContent=item.sharedFrom?`当前复用「${item.sharedFrom}」的 12 个月预测，对方修改后一起生效`:((item.retention||item.refund)?'已单独配置':'尚未配置');
 }
 if(item.sharedFrom){for(const row of rows)[...row.querySelectorAll('td')].forEach(cell=>cell.remove());renderForecastMeta();return;}
 for(const [rowIndex,key] of [[0,'retention'],[1,'refund']]){
  const row=rows[rowIndex];
  if(!row)continue;
  // 先清掉上一次渲染的单元格，避免重复追加导致列错位
  [...row.querySelectorAll('td')].forEach(cell=>cell.remove());
  for(let m=0;m<12;m++){
   const cell=document.createElement('td');
   const input=document.createElement('input');
   input.type='number';input.min='0';input.max='100';input.step='0.01';
   input.dataset.forecast=key;input.dataset.month=String(m);
   input.setAttribute('aria-label',`${name||'产品'} 第${m+1}个月 ${key==='retention'?'留存率':'退费率'}（%）`);
   const value=(item[key]||[])[m];
   input.value=value==null?'':String(value);
   cell.appendChild(input);row.appendChild(cell);
  }
 }
 renderForecastMeta();
}
function renderForecastMeta(){
 const list=Object.keys(forecastState.products);
 $('forecastList').textContent=list.length?list.join('、'):'—';
 $('forecastStatus').textContent=`当前版本 V${forecastState.version}${forecastState.updatedAt?' · 保存于 '+forecastState.updatedAt:''}`;
}
function forecastProductName(){
 const manual=($('forecastNewProduct').value||'').trim();
 if(manual)return manual;
 return $('forecastProduct').value||'';
}
function renderForecastProductOptions(){
 const names=[...new Set([...forecastProducts,...Object.keys(forecastState.products)])].sort();
 $('forecastProduct').innerHTML='<option value="">选择产品</option>'+names.map(name=>`<option value="${esc(name)}">${esc(name)}</option>`).join('');
 renderForecastInputs();
}
async function loadForecast(){
 try{
  const data=await api('/api/rights-forecast');
  forecastState=data||{version:0,products:{}};
  if(!forecastProducts.length){
   const year=String(new Date().getFullYear());
   try{const profit=await api('/api/rights-profit?year='+year);forecastProducts=[...new Set((profit.cohorts||[]).map(c=>c.product))];}catch{}
  }
  renderForecastProductOptions();
 }catch(error){$('forecastStatus').textContent=error.message;}
}
async function saveForecastShared(name,source){
 const products={...forecastState.products,[name]:{sharedFrom:source}};
 try{
  const saved=await api('/api/rights-forecast',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version:forecastState.version,products})});
  forecastState=saved;renderForecastProductOptions();$('forecastProduct').value=name;renderForecastInputs();
  $('forecastStatus').textContent=`已保存 ${name}：复用「${source}」的预测 · V${saved.version}`;
 }catch(error){$('forecastStatus').textContent=error.message;}
}
async function saveForecast(){
 const name=forecastProductName();
 if(!name){$('forecastStatus').textContent='请先选择或填写产品名称。';return}
 const sharedFrom=($('forecastSharedFrom')&&$('forecastSharedFrom').value)||'';
 if(sharedFrom){saveForecastShared(name,sharedFrom);return}
 const retention=[],refund=[];
 for(const input of forecastInputs()){
  const value=input.value===''?null:Number(input.value);
  if(value!=null&&(!Number.isFinite(value)||value<0||value>100)){$('forecastStatus').textContent='留存率与退费率应在 0 到 100 之间。';return}
  (input.dataset.forecast==='retention'?retention:refund).push(value);
 }
 const products={...forecastState.products,[name]:{retention,refund}};
 try{
  const saved=await api('/api/rights-forecast',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version:forecastState.version,products})});
  forecastState=saved;renderForecastProductOptions();
  $('forecastProduct').value=name;$('forecastNewProduct').value='';
  renderForecastInputs();
  $('forecastStatus').textContent=`已保存 ${name} 的预测 · V${saved.version}`;
 }catch(error){$('forecastStatus').textContent=error.message;}
}
$('forecastProduct').onchange=()=>{$('forecastNewProduct').value='';renderForecastInputs();};
$('forecastNewProduct').oninput=()=>{$('forecastProduct').value='';renderForecastInputs();};
$('forecastSharedFrom').onchange=()=>renderForecastInputs();
$('forecastSave').onclick=saveForecast;
$('forecastClear').onclick=()=>{
 const name=forecastProductName();
 if(!name||!forecastState.products[name]){$('forecastStatus').textContent='该产品还没有预测配置。';return}
 if(!confirm(`清空「${name}」的预测？保存后生效，历史版本仍可在修改记录中查看。`))return;
 const products={...forecastState.products};delete products[name];
 api('/api/rights-forecast',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version:forecastState.version,products})})
  .then(saved=>{forecastState=saved;renderForecastProductOptions();$('forecastStatus').textContent=`已清空 ${name} 的预测 · V${saved.version}`;})
  .catch(error=>{$('forecastStatus').textContent=error.message;});
};
loadForecast();
if($('tabs'))$('tabs').addEventListener('click',event=>{const button=event.target.closest('[data-tab="forecast"]');if(button)renderForecastInputs();});

document.querySelector('main').addEventListener('change',e=>{if(e.target.closest('#panels'))dirty=true;});
$('panels').addEventListener('change',event=>{
 const input=event.target;
 if(!input.matches('input[data-owner-name]')||!input.checked)return;
 for(const other of input.closest('tr').querySelectorAll('input[data-owner-name]'))if(other!==input)other.checked=false;
});
$('panels').addEventListener('click',e=>{const add=e.target.closest('[data-add]'),remove=e.target.closest('[data-remove]');if(add){row(add.dataset.add);dirty=true;}if(remove){remove.closest('tr').remove();dirty=true;}});
$('tabs').addEventListener('click',e=>{const button=e.target.closest('[data-tab]');if(!button)return;if(e.isTrusted&&window.parent!==window)window.parent.postMessage({kind:'configuration:tab',tab:button.dataset.tab},location.origin);for(const b of $('tabs').querySelectorAll('button')){const active=b===button;b.classList.toggle('active',active);b.setAttribute('aria-pressed',String(active));}for(const panel of document.querySelectorAll('[data-panel]'))panel.hidden=panel.dataset.panel!==button.dataset.tab;if(button.dataset.tab==='penalties'&&!$('penaltiesFrame').getAttribute('src'))$('penaltiesFrame').src='/settlement-penalties';if(button.dataset.tab==='downstream'&&!$('prices').getAttribute('src')){const month=new URLSearchParams(location.search).get('month');$('prices').src='/settlement-prices?center=1'+(/^\d{4}-(0[1-9]|1[0-2])$/.test(month||'')?'&month='+encodeURIComponent(month):'');}});
$('reload').addEventListener('click',load);
$('effectiveFrom').addEventListener('change',async()=>{if(dirty&&!confirm('切换月份将丢弃未保存的配置，是否继续？')){$('effectiveFrom').value=loaded.editingMonth;return;}await load(true);if(loaded)$('effectiveFrom').value=loaded.editingMonth;});
async function saveConfiguration(next,note){
 if(busy)return;
 busy=true;$('save').disabled=true;$('confirm').disabled=true;
 status('正在保存配置…');
 try{
  loaded=await api('/api/configuration',{method:'POST',body:JSON.stringify({
   version:loaded.version,baseVersion:loaded.baseVersion,editingMonth:loaded.editingMonth,
   settings:next,note,effectiveFrom:$('effectiveFrom').value,
  })});
  render();pending=null;$('review').close();
  status('配置已保存。');
 }catch(e){status(e.message,true);}
 finally{busy=false;$('save').disabled=false;$('confirm').disabled=false;}
}
$('save').addEventListener('click',async()=>{
 try{
  if(!loaded||busy)return;
  const next=settings(),list=changes(loaded.settings,next);
  if(!list.length){status('没有配置变更，无需保存。');return;}
  const ownersOnly=list.every(item=>item.startsWith('负责人归属：'));
  if(!ownersOnly){
   const invalid=[...$('panels').querySelectorAll('input,select,textarea')].find(e=>!e.checkValidity());
   if(invalid){invalid.focus();throw Error('请检查价格、日期、倍数等字段是否填写完整且范围有效');}
   if(!$('deduction').value.trim())throw Error('请填写普通渠道扣费比例');
  }
  if(!$('effectiveFrom').checkValidity()||!$('effectiveFrom').value)throw Error('请选择规则生效月份');
  if(ownersOnly){
   await saveConfiguration(next,$('note').value.trim()||'调整渠道及地市负责人归属');
   return;
  }
  if(!$('note').value.trim()){
   $('note').focus();
   throw Error('请在页面底部填写本次修改说明');
  }
  list.unshift('本次规则自 '+$('effectiveFrom').value+' 起生效，之前月份保留历史口径');
  pending=next;
  $('changes').replaceChildren(...list.map(text=>{const li=document.createElement('li');li.textContent=text;return li;}));
  $('review').showModal();
 }catch(e){status(e.message,true);}
});
$('cancel').addEventListener('click',()=>$('review').close());
$('confirm').addEventListener('click',()=>{if(pending)void saveConfiguration(pending,$('note').value);});
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue='';}});
const initialTab=new URLSearchParams(location.search).get('tab');
const initialButton=[...$('tabs').querySelectorAll('[data-tab]')].find(b=>b.dataset.tab===initialTab);if(initialButton)initialButton.click();
if(new URLSearchParams(location.search).get('embed')==='1'&&window.parent!==window){
 document.querySelector('header a').addEventListener('click',event=>{event.preventDefault();window.parent.postMessage({kind:'workspace:configuration-close'},location.origin);});
 window.addEventListener('message',event=>{if(event.origin!==location.origin||event.source!==window.parent||event.data?.kind!=='workspace:configuration-tab')return;const button=[...$('tabs').querySelectorAll('[data-tab]')].find(b=>b.dataset.tab===event.data.tab);if(button)button.click();});
}
load();

if(new URLSearchParams(location.search).get('next')==='1')window.addEventListener('platform:reload-confirmed',()=>load(true));

if(typeof document!=='undefined'&&typeof $==='function'){
 const statusNode=$('status');
 if(statusNode&&typeof status==='function'&&typeof statusNode.scrollIntoView==='function'){
  const nativeScroll=statusNode.scrollIntoView.bind(statusNode),originalStatus=status;
  status=function(text,error=false){
   statusNode.scrollIntoView=()=>{};
   try{originalStatus(text,error);}finally{statusNode.scrollIntoView=nativeScroll;}
   if(error)nativeScroll({block:'nearest'});
  };
 }
 const saveButton=$('save');
 if(saveButton&&typeof saveButton.addEventListener==='function'){
  saveButton.addEventListener('click',()=>{
   const review=$('review');
   if(review&&review.open)return;
   const panels=$('panels'),tabs=$('tabs');
   const controls=panels?[...panels.querySelectorAll('input,select,textarea')]:[];
   const invalid=controls.find(control=>!control.checkValidity());
   if(invalid){
    const panel=invalid.closest('[data-panel]');
    const tab=panel&&tabs?[...tabs.querySelectorAll('[data-tab]')].find(button=>button.dataset.tab===panel.dataset.panel):null;
    if(tab&&panel.hidden)tab.click();
    invalid.setAttribute('aria-invalid','true');
    return;
   }
   for(const id of ['effectiveFrom','note']){
    const node=$(id);
    if(!node)continue;
    const missing=id==='note'?!node.value.trim():!node.value;
    if(missing){node.scrollIntoView({block:'center'});node.focus();return;}
   }
  },true);
  document.addEventListener('input',event=>{
   const node=event.target;
   if(node instanceof Element&&node.hasAttribute('aria-invalid'))node.removeAttribute('aria-invalid');
  });
 }
}
