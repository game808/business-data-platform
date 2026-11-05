'use strict';
// Upstream belongs to products; downstream belongs to channels.
const openChannels = new Set();
const layoutStyle = document.createElement('style');
layoutStyle.textContent = '.channel-menu{border:1px solid var(--line);border-radius:var(--radius-md);margin:12px 0;overflow:hidden}.channel-menu>summary{cursor:pointer;background:var(--subtle);padding:16px;font-weight:650;display:flex;align-items:center;gap:12px;flex-wrap:wrap}.channel-menu>summary{list-style:none}.channel-menu>summary::-webkit-details-marker{display:none}.channel-content{padding:16px}.channel-summary{margin-left:auto;color:var(--muted);font-size:12px;font-weight:400}.voucher-block{white-space:normal;min-width:290px;max-width:460px}.voucher-entry{margin:7px 0;padding:8px;background:var(--subtle);border-radius:var(--radius-sm)}.voucher-entry button{font-size:12px;margin:3px}.channel-documents{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:18px}.channel-documents h3{font-size:15px}.channel-documents .voucher-entry{white-space:normal}.upstream-buttons{display:flex;gap:6px;margin-bottom:8px}.channel-cost-table{min-width:760px}@media(max-width:700px){.channel-documents{grid-template-columns:1fr}}';
document.head.append(layoutStyle);
layoutStyle.textContent += '[hidden]{display:none!important}.upstream-view-cell{text-align:center;min-width:90px}.upstream-view-cell button{padding:5px 10px;border:0;background:transparent;color:var(--brand)}.record-list{min-width:0;white-space:normal}';
layoutStyle.textContent += '.channel-summary{display:flex;gap:8px 14px;align-items:center;justify-content:flex-end;flex-wrap:wrap;line-height:1.7}.channel-summary .tag{white-space:nowrap}.channel-unsettled{font-weight:650;color:var(--warning-strong)}.channel-unsettled.settled{color:var(--success)}@media(max-width:760px){.channel-summary{margin-left:0;width:100%;justify-content:flex-start}}';

function channelSettlementSummary(subtotal,pending,invoiced,payments,month){
 const paid=payments.filter(({p})=>p.confirmed).reduce((sum,{p})=>sum+p.allocations.filter(a=>a.month===month).reduce((s,a)=>s+cents(a.amount),0),0);
 const remaining=Math.max(0,subtotal-paid);
 const invoiceStatus=invoiced<=0?(pending||subtotal>0?'未开票':'无需开票'):pending?'已开票 · 待核对':invoiced<subtotal?'部分开票':invoiced>subtotal?'超额开票':'已开票';
 const paymentStatus=pending?(paid>0?'已付款 · 待核算':'未付款'):subtotal===0?(paid>0?'超额付款':'无需付款'):paid===0?'未付款':paid<subtotal?'部分付款':paid>subtotal?'超额付款':'已付款';
 return {paid,remaining,invoiceStatus,paymentStatus,settled:!pending&&remaining===0};
}

function documentButtons(ids){return (ids||[]).map(id=>`<button type="button" data-layout-preview="${esc(id)}">${esc(vouchers.find(v=>v.id===id)?.name||'查看凭证')}</button>`).join('');}
function eventEntry(event,index){return `<div class="voucher-entry"><span class="tag">${event.kind==='payment'?'付款凭证':event.kind==='supplier_invoice'?'下游来票':'发票'}</span> ${esc(event.date)} · ${fmt(cents(event.amount))} 元${event.kind==='payment'&&!event.confirmed?'（待确认到账）':''}<br>${documentButtons(event.vouchers)}<button type="button" data-layout-event="${index}">编辑记录</button>${event.number?`<div class="muted">票号 / 流水：${esc(event.number)}</div>`:''}</div>`;}
function payoutEntry(p,index){return `<div class="voucher-entry"><span class="tag ${p.confirmed?'good':'warning'}">${p.confirmed?'我司已付款':'付款待确认'}</span> ${esc(p.date)} · ${fmt(cents(p.amount))} 元<br><span class="muted">收款方：${esc(p.payee||'未填写')} · 已分配 ${fmt(cents(p.amount)-cents(p.advance))} 元 · 预付款 ${fmt(cents(p.advance))} 元</span><br>${documentButtons(p.vouchers)}<button type="button" data-layout-payout="${index}">查看 / 编辑付款分配</button></div>`;}

function renderBusinessLayout(){
  if(!loadedMonth)return;
  // Keep the existing editors, move their entry points next to the owning product.
  const productTable=$('products').querySelector('table');
  if(productTable&&!productTable.querySelector('[data-upstream-head]')){
    for(const title of ['付款凭证','发票']){const th=document.createElement('th');th.textContent=title;th.dataset.upstreamHead='';productTable.querySelector('thead tr').append(th);}
    [...productTable.querySelectorAll('tbody tr')].forEach((row,i)=>{
      const product=ledger.products[i].product;
      for(const kind of ['payment','invoice']){
        const cell=document.createElement('td');cell.className='upstream-view-cell';
        cell.innerHTML=ledger.events.some(e=>e.product===product&&e.kind===kind)?`<button type="button" data-view-upstream="${kind}" data-product-index="${i}">查看</button>`:'<span class="muted">—</span>';
        row.append(cell);
      }
    });
  }
  if(!$('uploadUpstream')){
    const upload=document.createElement('button');upload.id='uploadUpstream';upload.className='secondary';upload.textContent='上传发票 / 付款凭证';
    $('products').closest('section').querySelector('.toolbar .actions').prepend(upload);
    upload.onclick=()=>openEditor('event');
  }
  $('events').closest('section').hidden=true;
  const costSection=$('costs').closest('section');costSection.querySelector('h2').textContent='下游渠道结算与凭证';
  if(!$('priceSettings')){
    const settings=document.createElement('a');settings.id='priceSettings';settings.textContent='结算价设置';settings.style.cssText='color:var(--brand);padding:10px';
    const recalc=document.createElement('button');recalc.id='repriceCosts';recalc.textContent='按价格规则重新核算';
    const bills=document.createElement('a');bills.id='settlementStatements';bills.textContent='结算账单';bills.style.cssText='color:var(--brand);padding:10px;border:1px solid var(--control-line);border-radius:var(--radius-sm)';
    const actions=document.createElement('div');actions.className='actions';actions.append(bills,settings,recalc);costSection.querySelector('.toolbar').append(actions);
    recalc.onclick=async()=>{if(dirty){message('请先保存或重新加载当前修改，再按价格规则重新核算。',true);return;}if(!confirm('将按办理时间重新计算本月自动推广费并同步办理量。核对后需保存本月核算，是否继续？'))return;recalc.disabled=true;try{const d=await api('/api/settlement?month='+encodeURIComponent(loadedMonth)+'&reprice=1');applyRecalculation(d);message('已同步办理量并按生效时间重算，请核对分段明细并保存。已付款金额不变。');}catch(e){message(e.message,true);}finally{recalc.disabled=false;}};
  }
  $('priceSettings').href='/configuration?tab=downstream&month='+encodeURIComponent(loadedMonth);
  if(!costSection.dataset.configurationBridge){
    costSection.dataset.configurationBridge='1';
    costSection.addEventListener('click',event=>{const link=event.target.closest('a[href^="/configuration"]');if(link&&window.parent!==window){event.preventDefault();window.parent.postMessage({kind:'workspace:open-configuration',tab:'downstream'},location.origin);}});
  }
  $('settlementStatements').href='/settlement-statements?month='+encodeURIComponent(loadedMonth);
  $('settlementStatements').onclick=event=>{if(dirty){event.preventDefault();message('当前修改尚未保存，请先点击“保存本月核算”，再生成结算账单。',true);}};
  const description=costSection.querySelector('p');if(description)description.textContent='在“结算价设置”中维护渠道、产品与生效日期；系统按办理日期分段计算应付。已保存月份需点击“按价格规则重新核算”并保存后更新。展开渠道查看计费明细、发票及付款回单。';
  const table=$('costs').querySelector('table')||document.createElement('table');
  if(table){
    const rows=[...table.querySelectorAll('tbody tr')],head=table.querySelector('thead')?.cloneNode(true)||document.createElement('thead'),groups=new Map();
    ledger.costs.forEach((c,i)=>{const row=rows[i];if(!row||!c.autoGenerated)return;row.cells[2].textContent=c.mode==='fixed'?(c.note?.startsWith('按生效日期')?'按日期分段计费':'固定推广费'):'按单计费';row.cells[3].textContent=c.amount==null?'待定价':fmt(cents(c.amount));row.cells[4].textContent=(costQuantity(c)??'待核对')+' 笔';row.cells[7].innerHTML=`<a href="/configuration?tab=downstream&month=${encodeURIComponent(loadedMonth)}" style="color:var(--brand)">设置结算价</a>`;});
    ledger.costs.forEach((cost,i)=>{const channel=cost.channel||'';if(!groups.has(channel))groups.set(channel,[]);groups.get(channel).push({cost,row:rows[i]});});
    ledger.events.filter(e=>e.kind==='supplier_invoice').forEach(e=>{if(!groups.has(e.channel))groups.set(e.channel,[]);});
    payoutData.payouts.forEach(p=>{if(!groups.has(p.channel))groups.set(p.channel,[]);});
    const existingWarning=$('costs').querySelector('p');const fragment=document.createDocumentFragment();if(existingWarning)fragment.append(existingWarning);
    [...groups.entries()].sort(([a],[b])=>a.localeCompare(b,'zh-CN')).forEach(([channel,items])=>{
      if(channel.trim()==='其他'){
        const own=document.createElement('details');own.className='channel-menu';
        own.innerHTML=`<summary><svg class="ui-icon channel-chevron" aria-hidden="true" focusable="false"><use href="/icons.svg#icon-chevron"/></svg><span>其他（自有收益）</span><span class="channel-summary"><span class="tag good">无需下游结算</span><span>仅上游结算 · 不产生推广费用</span></span></summary><div class="channel-content"><p class="muted">对应办理量已计入上方产品收入与利润，不计入下游应付、待定价或未结算余额。上游发票及回款在对应产品中查看。</p><table><thead><tr><th>产品</th><th class="num">办理笔数</th></tr></thead><tbody>${items.map(({cost})=>`<tr><td>${esc(cost.product)}</td><td class="num">${costQuantity(cost)} 笔</td></tr>`).join('')}</tbody></table></div>`;
        fragment.append(own);return;
      }
      const details=document.createElement('details');details.className='channel-menu';details.open=openChannels.has(channel);
      const subtotal=items.reduce((sum,{cost})=>sum+costValue(cost),0),pending=items.filter(({cost})=>costPending(cost)).length;
      const invoices=ledger.events.map((e,i)=>({e,i})).filter(({e})=>e.kind==='supplier_invoice'&&e.channel===channel);
      const payments=payoutData.payouts.map((p,i)=>({p,i})).filter(({p})=>p.channel===channel);
      const invoiced=invoices.reduce((sum,{e})=>sum+cents(e.amount),0);
      const status=channelSettlementSummary(subtotal,pending,invoiced,payments,loadedMonth);
      const summary=`<span>${items.length} 项费用 · 本月应付 ${fmt(subtotal)} 元${pending?`（${pending}项待定价）`:''}</span><span class="tag ${status.invoiceStatus==='已开票'?'good':'warning'}">${status.invoiceStatus}</span><span>已开票 ${fmt(invoiced)} 元</span><span class="tag ${status.paymentStatus==='已付款'?'good':'warning'}">${status.paymentStatus}</span><span>已付 ${fmt(status.paid)} 元</span><span class="channel-unsettled ${status.settled?'settled':''}">${pending?'剩余未结算：待核算 · 已知未付 '+fmt(status.remaining)+' 元':'剩余未结算 '+fmt(status.remaining)+' 元'}</span>`;
      details.innerHTML=`<summary><svg class="ui-icon channel-chevron" aria-hidden="true" focusable="false"><use href="/icons.svg#icon-chevron"/></svg><span>${esc(channel||'公共费用 / 未指定渠道')}</span><span class="channel-summary">${summary}</span></summary><div class="channel-content"><div class="channel-prices scroll"></div><p class="muted">状态按 ${esc(loadedMonth)} 业务月份计算；“已付”仅包含已确认付款中分配到本月的金额，未分配预付款不抵扣本月余额。</p><div class="channel-documents"><div><div class="toolbar"><h3>下游渠道开的发票 · ${esc(loadedMonth)}</h3>${channel?`<button type="button" data-new-supplier="${esc(channel)}"><svg class="ui-icon" aria-hidden="true" focusable="false"><use href="/icons.svg#icon-plus"/></svg> 登记来票</button>`:''}</div>${invoices.map(({e,i})=>eventEntry(e,i)).join('')||'<p class="muted">本月尚未登记该渠道的发票</p>'}</div><div><div class="toolbar"><h3>我司付款与银行回单 · 全部月份</h3>${channel?`<button type="button" data-new-channel-payout="${esc(channel)}"><svg class="ui-icon" aria-hidden="true" focusable="false"><use href="/icons.svg#icon-plus"/></svg> 登记付款</button>`:''}</div>${payments.map(({p,i})=>payoutEntry(p,i)).join('')||'<p class="muted">尚未登记该渠道的付款</p>'}</div></div></div>`;
      details.addEventListener('toggle',()=>{if(details.open)openChannels.add(channel);else openChannels.delete(channel);});
      const t=document.createElement('table');t.className='channel-cost-table';t.append(head.cloneNode(true));const body=document.createElement('tbody');items.forEach(({row})=>{if(row)body.append(row);});t.append(body);details.querySelector('.channel-prices').append(t);fragment.append(details);
    });
    $('costs').replaceChildren(fragment);
  }
  // Global payout totals remain a compact summary; documents now live in channel menus.
  $('payoutSection').querySelector('h2').textContent='下游应付与付款汇总';
  $('addPayout').hidden=true;$('payoutList').hidden=true;
  const oldTitle=$('payoutSection').querySelector('h3');if(oldTitle)oldTitle.hidden=true;
  document.querySelectorAll('[data-layout-preview]').forEach(b=>b.onclick=()=>previewVoucher(b.dataset.layoutPreview));
  document.querySelectorAll('[data-layout-event]').forEach(b=>b.onclick=()=>openEditor('event',Number(b.dataset.layoutEvent)));
  document.querySelectorAll('[data-view-upstream]').forEach(b=>b.onclick=()=>showUpstreamRecords(Number(b.dataset.productIndex),b.dataset.viewUpstream));
  document.querySelectorAll('[data-layout-payout]').forEach(b=>b.onclick=()=>openPayout(payoutData.payouts[Number(b.dataset.layoutPayout)]));
  document.querySelectorAll('[data-new-upstream]').forEach(b=>b.onclick=()=>{openEditor('event');const form=$('entryForm');form.elements.kind.value=b.dataset.newUpstream;form.elements.product.value=ledger.products[Number(b.dataset.productIndex)].product;setEventOwnership();});
  document.querySelectorAll('[data-new-supplier]').forEach(b=>b.onclick=()=>{openEditor('event');$('entryForm').elements.kind.value='supplier_invoice';$('eventChannel').value=b.dataset.newSupplier;setEventOwnership();});
  document.querySelectorAll('[data-new-channel-payout]').forEach(b=>b.onclick=()=>{const channel=b.dataset.newChannelPayout;if(!payoutData.costs.some(c=>c.channel===channel)){message('请先填写该渠道的结算价并保存本月核算，再登记付款。',true);return;}openPayout();$('payoutChannel').value=channel;currentPayout.channel=channel;renderAllocations();});
}

function showUpstreamRecords(productIndex,kind){
 const product=ledger.products[productIndex].product;
 const records=ledger.events.map((event,index)=>({event,index})).filter(({event})=>event.product===product&&event.kind===kind);
 const items=records.flatMap(({event,index})=>(event.vouchers||[]).map(id=>({id,eventIndex:index})));
 if(!items.length){message('该记录尚未上传文件，请补充上传。');if(records.length)openEditor('event',records[0].index);return;}
 previewVoucher(items[0].id,{items,index:0,onEdit:item=>openEditor('event',item.eventIndex)});
}

settlementHooks.register('beforeRender','self-owned-channel',10,()=>{ledger.costs.forEach(c=>{if((c.channel||'').trim()==='其他')c.amount='0.00';});});
settlementHooks.register('afterRender','business-layout',20,renderBusinessLayout);

function setEventOwnership(){
 const form=$('entryForm'),supplier=form.elements.kind.value==='supplier_invoice';
 form.elements.product.closest('label').hidden=supplier;
 $('eventChannel').closest('label').hidden=!supplier;$('eventChannel').required=supplier;
 form.elements.amount.closest('label').firstChild.textContent=supplier?'该渠道发票金额（元）':'关联本产品的金额（元）';
 form.elements.confirmed.closest('label').parentElement.hidden=form.elements.kind.value!=='payment';
 if(supplier)form.elements.product.value='';
 else if(!form.elements.product.value)form.elements.product.value=ledger.products[0]?.product||'';
}
settlementHooks.register('afterEditor','ownership',20,(kind,index)=>{
 if(kind!=='event')return;
 const event=ledger.events[index],form=$('entryForm');
 const total=document.createElement('div');total.innerHTML=field('documentTotal','整张凭证总金额（跨产品、月份分摊时必填）',event?.documentTotal,'number','min="0" step="0.01"');$('fields').append(total.firstElementChild);
 form.elements.kind.innerHTML='<option value="invoice">发票（我司开具）</option><option value="payment">付款凭证（上游回款）</option><option value="supplier_invoice">下游渠道开给我司的发票</option>';
 form.elements.kind.value=event?.kind||'invoice';
 const empty=document.createElement('option');empty.value='';empty.textContent='渠道来票不关联单个产品';form.elements.product.append(empty);
 const channels=[...new Set([...ledger.costs.map(c=>c.channel),...payoutData.costs.map(c=>c.channel),...ledger.events.map(e=>e.channel)].filter(Boolean))].sort();
 const label=document.createElement('label');label.innerHTML=`归属渠道<select name="channel" id="eventChannel"><option value="">请选择渠道</option>${channels.map(c=>`<option value="${esc(c)}" ${c===event?.channel?'selected':''}>${esc(c)}</option>`).join('')}</select>`;
 $('fields').prepend(label);form.elements.kind.onchange=setEventOwnership;setEventOwnership();
 form.elements.product.closest('label').firstChild.textContent='省份权益产品';
 $('editorTitle').textContent='上传发票 / 付款凭证';
});
