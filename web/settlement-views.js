'use strict';
// Separate views share one ledger and one save/version boundary; switching never recalculates it.
let settlementView='upstream';
const settlementViewLabels={upstream:'上游结算',downstream:'下游结算',profit:'利润核算'};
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
 if($('penaltySnapshot'))$('penaltySnapshot').hidden=settlementView!=='profit';
 if(!loadedMonth){$('metrics').innerHTML='<p role="status" class="muted">正在读取本月结算数据…</p>';return;}
 const totals=ledger.products.map(compute).reduce((sum,p)=>{for(const key of ['estimate','income','net','cost','profit','invoices','payments'])sum[key]+=p[key];return sum;},{estimate:0,income:0,net:0,cost:0,profit:0,invoices:0,payments:0});
 const commonCosts=ledger.costs.filter(c=>!c.product).reduce((sum,c)=>sum+costValue(c),0);
 const knownCosts=ledger.costs.reduce((sum,c)=>sum+costValue(c),0);
 const unpaidItems=ledger.costs.filter(c=>costPending(c)).length;
 const paid=payoutData.payouts.filter(p=>p.confirmed).reduce((sum,p)=>sum+p.allocations.filter(a=>a.month===loadedMonth).reduce((n,a)=>n+cents(a.amount),0),0);
 const invoices=ledger.events.filter(e=>e.kind==='supplier_invoice').reduce((sum,e)=>sum+cents(e.amount),0);
 const incomeEstimated=ledger.products.some(p=>p.actualIncome==null);
 const confirmed=ledger.products.length>0&&ledger.products.every(p=>p.actualIncome!=null&&p.costsConfirmed)&&!unpaidItems&&!ledger.penaltyIssues?.length;
 const cards=upstream?[
  [incomeEstimated?'上游收入（含预估）':'上游结算收入（扣款前）',totals.income],['退费与产品扣罚',totals.income-totals.net],[incomeEstimated?'预估应收（扣款后）':'应收结算（扣款后）',totals.net],
  ['我司已开票',totals.invoices],['已确认回款',totals.payments],['应收未回款',totals.net-totals.payments]
 ]:downstream?[
  ['本月已知应付费用',knownCosts],['下游已来票',invoices],['本月已核销付款',paid],['已知未付费用',knownCosts-paid]
 ]:[['上游净结算收入',totals.net],['已知费用合计',knownCosts],[confirmed?'核算利润':'预估利润 · 待核算',totals.profit-commonCosts]];
 $('metrics').dataset.count=String(cards.length);
 $('metrics').innerHTML=cards.map(([label,value])=>`<div class="card"><span class="muted">${label}</span><strong>${fmt(value)}</strong><span class="muted">元</span></div>`).join('');
 $('products').closest('section').querySelector('h2').textContent=upstream?'上游产品结算与回款':'各产品利润核算';
 const productTable=$('products').querySelector('table');
 if(productTable?.rows)for(const row of productTable.rows){
  for(let index=0;index<row.cells.length;index++)row.cells[index].hidden=upstream?[6,7].includes(index):settlementView==='profit'?[8,9,10,12,13].includes(index):false;
  const costStatus=row.cells[0]?.querySelector('.tag');if(costStatus)costStatus.hidden=upstream;
 }
 if($('uploadUpstream'))$('uploadUpstream').hidden=!upstream;
 const note=document.querySelector('.note');
 note.textContent=downstream?`下游应付按已保存或正在编辑的费用计算；付款仅统计已确认且分配至 ${loadedMonth} 的金额，预付款不自动抵扣。${unpaidItems?'还有 '+unpaidItems+' 项费用待定价，以上为已知金额。':''} 来票、付款本身不重复影响利润。`:upstream?'上游按产品分别核对收入、扣款、我司发票与回款。到账情况不改变业务利润。三个视图共用本月核算，编辑后统一保存。':'利润＝上游净结算收入－产品费用－公共费用。上游扣罚、下游扣款及我司承担的罚款按账本快照计算；收款、付款不重复增加收入或成本。成本未齐或收入未确认时，利润为暂估。';
}
settlementHooks.register('afterRender','settlement-views',40,renderSettlementView);

renderSettlementView();
