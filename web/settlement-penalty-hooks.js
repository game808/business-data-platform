'use strict';
const penaltyKindLabels={upstream:'上游扣罚产品',channel_deduct:'扣下游渠道款',channel_cost:'我司承担渠道罚款'};
settlementHooks.register('afterRender','penalty-snapshot',30,()=>{
 let section=$('penaltySnapshot');if(!section){section=document.createElement('section');section.id='penaltySnapshot';section.className='card';$('products').closest('section').after(section);}
 const records=ledger.penalties||[],issues=ledger.penaltyIssues||[];
 section.innerHTML='<div class="toolbar"><h2>本月扣罚快照</h2><div class="actions"><button type="button" id="managePenalties">登记 / 管理扣罚</button><button type="button" id="syncPenalties">同步扣罚记录</button></div></div><p class="muted">此处显示当前账本纳入计算的扣罚。上游扣罚减少应收与利润；扣下游款减少应付、增加利润；我司承担的渠道罚款增加应付与成本。确认收入使用扣罚前金额，勿在退费扣款或其他费用中重复登记。</p>'+
 (penaltiesChanged?'<p class="warning">配置中心扣罚记录已有变更，请同步、核对后保存本月核算。</p>':'')+
 (issues.length?'<p class="warning">以下扣罚尚未抵扣，利润仍为暂估，当前不能保存：'+issues.map(esc).join('；')+'</p>':'')+
 '<div class="scroll"><table><thead><tr><th>日期</th><th>产品 / 渠道</th><th>方向</th><th class="num">扣罚金额</th><th>原因</th></tr></thead><tbody>'+
 (records.map(r=>`<tr><td>${esc(r.date)}</td><td>${esc(r.product)}<br>${esc(r.channel||'上游')}</td><td>${esc(penaltyKindLabels[r.kind])}</td><td class="num">${fmt(cents(r.amount))} 元</td><td>${esc(r.reason)}</td></tr>`).join('')||'<tr><td colspan="5">本月账本未纳入扣罚记录</td></tr>')+'</tbody></table></div>';
 $('managePenalties').onclick=()=>{if(window.parent!==window)window.parent.postMessage({kind:'workspace:open-configuration',tab:'penalties'},location.origin);else location.href='/configuration?tab=penalties';};
 $('syncPenalties').onclick=async()=>{if(dirty){message('请先保存或重新加载当前修改，再同步扣罚。',true);return;}if(!confirm('同步本月扣罚记录到当前核算预览？核对后仍需保存本月核算；已有付款不会改变。'))return;const button=$('syncPenalties');button.disabled=true;try{const d=await api('/api/settlement?month='+encodeURIComponent(loadedMonth)+'&syncPenalties=1');ledger=d.data;base=d.base;version=d.version;upstreamPrices=d.upstreamPrices||{};penaltiesChanged=false;for(const product of new Set([...d.products,...base.map(r=>r.product)])){if(!ledger.products.some(p=>p.product===product))ledger.products.push(productDefault(product));}ledger.products.forEach(p=>p.costsConfirmed=false);touch();render();message('扣罚已同步到核算预览，请检查利润、渠道应付及付款分配后保存。');}catch(error){message(error.message,true);}finally{button.disabled=false;}};
});
