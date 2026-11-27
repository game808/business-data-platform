'use strict';
const ledger = document.getElementById('ledgerFrame');
const statement = document.getElementById('statementFrame');
const preview = document.getElementById('previewFrame');
const ledgerPanel = document.getElementById('ledgerPanel');
const statementPanel = document.getElementById('statementPanel');
const previewPanel = document.getElementById('previewPanel');
const statusMessage = document.getElementById('financeMessage');
const parameters = new URLSearchParams(location.search);
const validMonth = value => /^\d{4}-(0[1-9]|1[0-2])$/.test(value || '');
const ledgerViews = new Set(['upstream', 'downstream']);
let month = validMonth(parameters.get('month')) ? parameters.get('month') :
  new Date().toLocaleDateString('sv-SE', {timeZone:'Asia/Shanghai'}).slice(0, 7);
let active = 'upstream';
let vouchers = [];

function openLedger() {
  ledger.contentWindow.postMessage({kind:'finance:open', month, view:active, vouchers}, location.origin);
}

function open(tab) {
  if (!ledgerViews.has(tab) && tab !== 'statements' && tab !== 'preview') return;
  active = tab;
  const showLedger = ledgerViews.has(tab);
  const showPreview = tab === 'preview';
  ledgerPanel.hidden = !showLedger;
  statementPanel.hidden = showLedger || showPreview;
  previewPanel.hidden = !showPreview;
  const params = new URLSearchParams({next:'1', center:'1', month});
  if (showLedger) {
    if (!ledger.getAttribute('src')) {
      ledger.onload = () => {
        ledger.hidden = false;
        if (ledgerViews.has(active)) openLedger();
      };
      params.set('view', tab);
      ledger.src = '/settlement?' + params;
    } else {
      openLedger();
    }
  } else if (showPreview) {
    if (!preview.getAttribute('src')) {
      preview.onload = () => {preview.hidden = false;};
      preview.src = '/settlement-preview?' + params;
    }
  } else if (!statement.getAttribute('src')) {
    statement.onload = () => {statement.hidden = false;};
    statement.src = '/settlement-statements?' + params;
  } else {
    statement.contentWindow.postMessage({kind:'finance:month', month}, location.origin);
  }
}

async function refresh() {
  try {
    const response = await fetch('/api/finance/overview');
    const result = await response.json();
    if (!response.ok) throw Error(result.error || '请求失败');
    vouchers = result.vouchers;
  } catch (error) {
    statusMessage.textContent = '财务数据读取失败：' + error.message;
  }
}

document.getElementById('refresh').onclick = refresh;
window.addEventListener('message', event => {
  if (event.origin !== location.origin) return;
  const message = event.data;
  if (event.source === window.parent && message?.kind === 'finance:navigate') {
    if (validMonth(message.month)) month = message.month;
    open(message.tab);
    return;
  }
  if (![ledger.contentWindow, statement.contentWindow].includes(event.source) || !message) return;
  if (message.kind === 'finance:tab' || message.kind === 'finance:blocked') {
    if (validMonth(message.month)) month = message.month;
    window.parent.postMessage({kind:message.kind, tab:message.tab, month}, location.origin);
    if (message.kind === 'finance:tab') open(message.tab);
    else statusMessage.textContent = '当前月份有未保存修改，请先保存草稿再切换月份。';
  } else if (message.kind === 'finance:loaded' && event.source === ledger.contentWindow) {
    if (validMonth(message.month)) month = message.month;
  } else if (message.kind === 'next:changed' || message.kind === 'finance:updated') {
    void refresh();
  }
});
void refresh();
open(parameters.get('tab'));

const financeFrames=[ledger,statement,preview].filter(Boolean);
const financePanels={ledger:ledgerPanel,statements:statementPanel,preview:previewPanel};
window.addEventListener('message',event=>{
 if(event.origin!==location.origin||!event.data)return;
 if(event.data.kind==='next:size'){
  const frame=financeFrames.find(item=>item.contentWindow===event.source);
  const height=Number(event.data.height);
  if(!frame||!Number.isFinite(height))return;
  frame.style.height=Math.max(420,Math.min(4000,height))+'px';
  return;
 }
 if(event.source!==window.parent||event.data.kind!=='finance:navigate')return;
 const tab=event.data.tab;
 const target=ledgerViews.has(tab)?ledger:tab==='preview'?preview:statement;
 const panel=ledgerViews.has(tab)?ledgerPanel:tab==='preview'?previewPanel:statementPanel;
 if(!target||!panel||target.getAttribute('src'))return;
 if(statusMessage)statusMessage.textContent='正在打开…';
 panel.setAttribute('aria-busy','true');
 target.addEventListener('load',()=>{
  panel.removeAttribute('aria-busy');
  if(statusMessage&&statusMessage.textContent==='正在打开…')statusMessage.textContent='';
 },{once:true});
});
if(typeof MutationObserver==='function'&&statusMessage){
 const refreshButton=document.getElementById('refresh');
 new MutationObserver(()=>{
  if(!refreshButton)return;
  refreshButton.hidden=!/失败/.test(statusMessage.textContent||'');
 }).observe(statusMessage,{childList:true,characterData:true,subtree:true});
}
