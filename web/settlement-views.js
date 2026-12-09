'use strict';
let settlementView='upstream';
const settlementViewLabels={upstream:'上游应收',downstream:'下游应付'};
const requestedSettlementView=new URLSearchParams(location.search).get('view');
if(Object.hasOwn(settlementViewLabels,requestedSettlementView))settlementView=requestedSettlementView;
const settlementViewTabs=document.createElement('nav');
settlementViewTabs.className='settlement-view-tabs';settlementViewTabs.setAttribute('aria-label','结算分类');
settlementViewTabs.innerHTML=Object.entries(settlementViewLabels).map(([key,label])=>`<button type="button" data-settlement-view="${key}" aria-pressed="false">${label}</button>`).join('');
$('metrics').before(settlementViewTabs);
settlementViewTabs.addEventListener('click',event=>{const button=event.target.closest('[data-settlement-view]');if(!button)return;settlementView=button.dataset.settlementView;renderSettlementView();});
function renderSettlementView(){
 const upstream=settlementView==='upstream',downstream=settlementView==='downstream';
 settlementViewTabs.querySelectorAll('button').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.settlementView===settlementView)));
 $('products').closest('section').hidden=downstream;
 $('costs').closest('section').hidden=!downstream;
 $('payoutSection').hidden=!downstream;
 if(!loadedMonth){$('metrics').innerHTML='<p role="status" class="muted">正在读取本月结算数据…</p>';return;}
 const totals=ledger.products.map(compute).reduce((sum,p)=>{for(const key of ['estimate','income','net','cost','profit','invoices','payments'])sum[key]+=p[key];return sum;},{estimate:0,income:0,net:0,cost:0,profit:0,invoices:0,payments:0});
 const commonCosts=ledger.costs.filter(c=>!c.product).reduce((sum,c)=>sum+costValue(c),0);
 const knownCosts=ledger.costs.reduce((sum,c)=>sum+costValue(c),0);
 const paid=payoutData.payouts.filter(p=>p.confirmed).reduce((sum,p)=>sum+p.allocations.filter(a=>a.month===loadedMonth).reduce((n,a)=>n+cents(a.amount),0),0);
 const invoices=ledger.events.filter(e=>e.kind==='supplier_invoice').reduce((sum,e)=>sum+cents(e.amount),0);
 const incomeMissing=ledger.products.some(p=>!compute(p).incomeKnown);
 const incomeEstimated=ledger.products.some(p=>p.actualIncome==null);
 const cards=upstream?[
  [incomeEstimated?'上游收入（含预估）':'上游结算收入（扣款前）',incomeMissing?null:totals.income],['退费与产品扣罚',totals.income-totals.net],[incomeEstimated?'预估应收（扣款后）':'应收结算（扣款后）',incomeMissing?null:totals.net],
  ['我司已开票',totals.invoices],['已确认回款',totals.payments],['应收未回款',incomeMissing?null:totals.net-totals.payments]
 ]:[
  ['本月已知应付费用',knownCosts],['下游已来票',invoices],['本月已核销付款',paid],['已知未付费用',knownCosts-paid]
 ];
 $('metrics').dataset.count=String(cards.length);
 $('metrics').innerHTML=cards.map(([label,value])=>`<div class="card"><span class="muted">${label}</span><strong>${value==null?'收入资料待补':fmt(value)}</strong><span class="muted">元</span></div>`).join('');
 $('products').closest('section').querySelector('h2').textContent=upstream?'上游产品结算与回款':'下游渠道结算与凭证';
 const productTable=$('products').querySelector('table');
 if(productTable?.rows){
  // 按列标识隐藏（data-col），不再依赖硬编码列下标：列顺序变化不会藏错列
  const hiddenCols=upstream?['cost','profit']:[];
  for(const row of productTable.rows){
   for(const cell of row.cells){
    const col=cell.dataset.col;
    cell.hidden=col?hiddenCols.includes(col):false;
   }
  }
  const costStatus=productTable.querySelector('tbody tr td .tag');if(costStatus)costStatus.hidden=upstream;
  const note=$('hiddenColumnsNote');
  if(note){note.hidden=!upstream;note.textContent=upstream?'已隐藏「产品费用 / 产品利润」两列，切到「下游应付」查看。':'';}
 }
 if($('uploadUpstream'))$('uploadUpstream').hidden=!upstream;
 if($('upstreamStatement'))$('upstreamStatement').hidden=!upstream;
}
settlementHooks.register('afterRender','settlement-views',40,renderSettlementView);

renderSettlementView();
