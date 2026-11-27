'use strict';
const $=id=>document.getElementById(id), esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const moneyFormat = new Intl.NumberFormat('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
const fmt=n=>moneyFormat.format(n);
const pct=v=>v==null?'—':(v*100).toFixed(1)+'%';
function num(v){return v==null?null:Number(v);}
function message(t,error=false){const el=$('message');el.textContent=t;el.style.display=t?'block':'none';el.style.background=error?'var(--danger-soft)':'var(--subtle)';el.style.color=error?'var(--danger-strong)':'var(--ink)';}
async function api(url){const r=await fetch(url,{headers:{'X-Dashboard-Request':'1'}});const d=await r.json();if(!r.ok)throw Error(d.error||'请求失败');return d;}
function toggleMonth(button){
  const row=button.closest('tr').nextElementSibling;
  if(row&&row.classList.contains('month-detail')){
    const open=row.hidden;row.hidden=!open;button.setAttribute('aria-expanded',String(open));
  }
}
function render(d){
  const t=d.totals;
  $('previewMetrics').dataset.count='4';
  $('previewMetrics').innerHTML=[
    ['总收入',fmt(t.income)],['总成本',fmt(t.cost)],['总利润',fmt(t.profit)],['总利润率',pct(num(t.margin))]
  ].map(([label,value])=>`<div class="card"><span class="muted">${label}</span><strong>${value}</strong>${label==='总利润率'?'':'<span class="muted">元</span>'}</div>`).join('');
  const costHead=[['promotion','推广费'],['crack','破解费'],['refund','退费'],['penalty','扣罚'],['accountCost','工号成本'],['unlockCost','破解成本'],['seatCost','坐席成本'],['trafficCost','流量包成本']];
  const rows=d.products.map(p=>{
    // 该产品实际有值的成本列（汇总层面任一非0）
    const activeCosts=costHead.filter(([key])=>num(p[key])!==0);
    const monthRows=p.months.map(m=>{
      const inc=num(m.income);
      const cells=activeCosts.map(([key])=>`<td class="num">${fmt(num(m[key]))}</td>`).join('');
      return `<tr><td>${esc(m.month)}</td><td class="num">${m.income==null?'待补':fmt(inc)}</td>${cells}<td class="num">${fmt(num(m.cost))}</td><td class="num ${num(m.profit)<0?'negative':''}">${m.profit==null?'待补':fmt(num(m.profit))}</td><td class="num">${pct(num(m.margin))}</td></tr>`;
    }).join('');
    const colCount=2+activeCosts.length+3;
    const detail=`<tr class="month-detail" hidden><td colspan="${colCount}"><div class="month-table-wrap"><table><thead><tr><th>月份</th><th class="num">收入</th>${activeCosts.map(([,l])=>`<th class="num">${l}</th>`).join('')}<th class="num">成本合计</th><th class="num">利润</th><th class="num">利润率</th></tr></thead><tbody>${monthRows}</tbody></table></div></td></tr>`;
    return `<tr><td><button type="button" class="expand-btn" aria-expanded="false" aria-label="展开每月明细"><svg class="ui-icon" aria-hidden="true" focusable="false"><use href="/icons.svg#icon-chevron"/></svg></button> ${esc(p.product)}</td><td class="num">${fmt(num(p.income))}</td><td class="num">${fmt(num(p.cost))}</td><td class="num ${num(p.profit)<0?'negative':''}">${fmt(num(p.profit))}</td><td class="num">${pct(num(p.margin))}</td><td class="num">${p.months.length} 个月</td></tr>`+detail;
  }).join('');
  $('previewProducts').innerHTML=rows
    ?`<table><thead><tr><th>产品</th><th class="num">总收入</th><th class="num">总成本</th><th class="num">总利润</th><th class="num">利润率</th><th class="num">月份数</th></tr></thead><tbody>${rows}</tbody></table>`
    :'<div class="empty">暂无已保存的结算数据。请先在结算中心保存各月核算。</div>';
  $('previewProducts').querySelectorAll('.expand-btn').forEach(button=>{button.onclick=()=>toggleMonth(button);});
}
(async()=>{
  try{render(await api('/api/settlement/preview'));}catch(e){message(e.message,true);$('previewMetrics').innerHTML='';$('previewProducts').innerHTML='<div class="empty">结算预览读取失败</div>';}
})();
