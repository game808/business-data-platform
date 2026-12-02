const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const handlers={},scrolls=[],positions={};let bound,last;
const window={top:{},addEventListener:(k,f)=>handlers[k]=f,scrollTo:v=>scrolls.push(v)};
const context=vm.createContext({window,location:{search:'?next=1',hash:'#/analysis/rights_product/refund/2026'},history:{replaceState:(_a,_b,hash)=>context.location.hash=hash},URLSearchParams,Set,Map,scrollY:100,requestAnimationFrame:fn=>fn()});
vm.runInContext(fs.readFileSync('web/workspace.js','utf8'),context);
window.platformWorkspace.bind({navigate:async target=>last=target});assert.equal(last.section,'refund');assert.equal(last.year,'2026');assert.equal(last.type,'rights_product');
window.platformWorkspace.sync({section:'refund',year:'2026',ready:true});assert.equal(context.location.hash,'#/analysis/rights_product/refund/2026');
context.location.hash='#/analysis/rights_product/retention/2025';handlers.popstate();assert.equal(last.section,'retention');assert.equal(last.year,'2025');
assert.doesNotMatch(fs.readFileSync('web/workspace.js','utf8'),/fetch\(|\/api\/profile|workspaceRecentRoutes|homeOverviewBody/);
console.log('Embedded rights navigation, section restoration and web-shell ownership passed.');

const bridgeSource=fs.readFileSync('web/next-module.js','utf8');
function openModule({embedded=false,preference=null,systemDark=true,parentTheme='light'}={}){
 const events={},writes=[],media={matches:systemDark,addEventListener:(_name,callback)=>events.system=callback};
 const root={dataset:embedded?{nextEmbedded:'1'}:{},style:{setProperty(){}}};
 const parent={document:{documentElement:{dataset:{theme:parentTheme}}},postMessage:message=>writes.push(message)};
 const origin='http://127.0.0.1:8766';
 const win={parent,matchMedia:()=>media,innerHeight:900,
  addEventListener:(name,callback)=>(events[name]??=[]).push(callback),dispatchEvent(){}};
 vm.runInNewContext(bridgeSource,{window:win,document:{documentElement:root,body:{},querySelectorAll:()=>[],querySelector:()=>null,addEventListener(){}},
  localStorage:{getItem:()=>preference},location:{origin},requestAnimationFrame(){},Event:class{},
  MutationObserver:class{observe(){}},ResizeObserver:class{observe(){}}});
 return {root,writes,events,media,relay:(theme,source=parent)=>events.message.forEach(callback=>callback({source,origin,data:{kind:'next:state',theme,readOnly:false}}))};
}
const standalone=openModule();
assert.equal(standalone.root.dataset.theme,'dark');
assert.equal(standalone.writes.length,0,'ordinary nested pages do not enter the readonly bridge');
standalone.media.matches=false;
standalone.events.system();
assert.equal(standalone.root.dataset.theme,'light');
assert.equal(openModule({preference:'light'}).root.dataset.theme,'dark','深浅色不再读取本地偏好，一律跟随系统');
const embedded=openModule({embedded:true});
assert.equal(embedded.root.dataset.theme,'light');
assert.equal(embedded.writes[0].kind,'next:ready');
embedded.relay('dark',{});
assert.equal(embedded.root.dataset.theme,'light','ignore messages from unrelated frames');
embedded.relay('dark');
assert.equal(embedded.root.dataset.theme,'dark');
assert.equal('nextTheme' in embedded.root.dataset,false);
console.log('Standalone and embedded modules share data-theme without enabling standalone write locks.');
