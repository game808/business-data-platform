const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const source=fs.readFileSync('web/desktop-bridge.js','utf8');
function setup(save){let saved=0,clicked=0;const top={location:{origin:'http://localhost'},pywebview:{api:{save_download:async(name,data)=>{saved++;return save(name,data);}}}};top.parent=top;
 const window={location:{origin:'http://localhost'},parent:top};
 function Anchor(){}Anchor.prototype.click=function(){clicked++;};
 class Reader{readAsArrayBuffer(){this.result=new Uint8Array([80,75]).buffer;this.onload();}}
 const context=vm.createContext({window,URL:{createObjectURL:()=>'',revokeObjectURL(){}},HTMLAnchorElement:Anchor,document:{addEventListener(){}},FileReader:Reader,Uint8Array,console,btoa:s=>Buffer.from(s,'binary').toString('base64'),setTimeout,fetch:()=>{throw Error('native iframe must find parent without fallback');}});
 vm.runInContext(source,context);return {window,saved:()=>saved,clicked:()=>clicked};}
(async()=>{
 const state=setup((name,data)=>({ok:true,name,path:'/Downloads/'+name}));
 const result=await state.window.platformDownloadBlob({},'账单.xlsx');assert.equal(result.path,'/Downloads/账单.xlsx');assert.equal(state.saved(),1);assert.equal(state.clicked(),0);
 const bad=setup(()=>({ok:false,error:'磁盘无法写入'}));await assert.rejects(bad.window.platformDownloadBlob({},'账单.xlsx'),/磁盘无法写入/);
 console.log('Download bridge: same-origin iframe host discovery, awaited native save, no fake anchor success and error propagation passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
