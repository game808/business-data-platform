const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('web/dashboard.js','utf8');
const callbacks={},body={addEventListener:(name,fn)=>{assert(!callbacks[name]);callbacks[name]=fn;},contains:()=>true};
let full=0,local=0,sourceOpen=0;
const state={fixedType:'rights_product',fixedSection:'refund',fixedDashboards:{rights_product:{}},refundExpandedRows:{}};
const sandbox={state,Number,String,decodeURIComponent,window:{matchMedia:()=>({matches:true,addEventListener:()=>{}})},document:{startViewTransition:fn=>{fn();return {finished:Promise.resolve(),skipTransition:()=>{}}},createElement:()=>({}),getElementById:()=>null},setTimeout:fn=>{fn();return 1;},clearTimeout:()=>{},
 $:id=>id==='fixedDashboardBody'?body:{addEventListener:()=>{}},
 renderFixedDashboard:()=>full++,openSourceDetails:()=>sourceOpen++,processRefundReview:()=>{},
 fixedPartialView:{type:state.fixedType,section:state.fixedSection,data:state.fixedDashboards.rights_product,update:kind=>{assert.equal(kind,'audit');local++;return true;}}};
const context=vm.createContext(sandbox);
vm.runInContext(source.slice(source.indexOf('    var fixedRegionTransition=null;'),source.indexOf('    bindFixedDashboardEvents();')),context);
vm.runInContext('bindFixedDashboardEvents()',context);
assert.deepEqual(Object.keys(callbacks).sort(),['change','click','input']);
const button={dataset:{refundAuditPage:'2'},disabled:false,hasAttribute:name=>name==='data-refund-audit-page'};
callbacks.click({target:{closest:()=>button}});
assert.equal(state.refundAuditPage,2);assert.equal(local,1);assert.equal(full,0);
callbacks.input({target:{id:'refundAuditSearch',value:'138',isConnected:true}});
assert.equal(state.refundAuditSearch,'138');assert.equal(local,2);assert.equal(full,0);
const statusButton={dataset:{refundStatus:'over'},disabled:false,hasAttribute:name=>name==='data-refund-status'};
callbacks.click({target:{closest:()=>statusButton}});
assert.equal(state.refundAuditStatus,'over');assert.equal(state.refundAuditPage,1);assert.equal(local,3);
state.fixedDashboards.rights_product={};
vm.runInContext("updateFixedRegion('audit')",context);assert.equal(full,1,'stale data must not use captured partial view');
const esc=source.slice(source.indexOf('    function escapeHtml('),source.indexOf('    function businessLabel('));
vm.runInContext(esc,context);
context.input='<img src=x onerror="alert(1)"> & \'quote\'';
assert.equal(vm.runInContext('escapeHtml(input)',context),'&lt;img src=x onerror=&quot;alert(1)&quot;&gt; &amp; &#39;quote&#39;');
context.input=null;assert.equal(vm.runInContext('escapeHtml(input)',context),'');
console.log('Delegated events, local filtering/paging, stale-view protection and escaping passed.');
