const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync('web/settlement-statements.html','utf8'),source=html.match(/<script>\s*([\s\S]*?)<\/script>/)[1];
const nodes={};const node=id=>nodes[id]??={value:'',innerHTML:'',textContent:'',disabled:false,setAttribute(){}};
let result={months:[],rows:[]},fail=false;
const context=vm.createContext({window:{addEventListener(){}},document:{getElementById:node,querySelectorAll:()=>[]},URLSearchParams,location:{search:'?month=2026-09'},Date,fetch:async()=>{if(fail)throw Error('network');return {ok:true,json:async()=>result};}});
vm.runInContext(source.replace(/;load\(\);\s*$/,';'),context);
(async()=>{
 await context.load();assert.equal(node('month').value,'2026-09');assert.match(node('month').innerHTML,/2026-08/);assert.match(node('rows').innerHTML,/暂无可生成账单的渠道办理明细/);assert.match(node('rows').innerHTML,/settlement\?month=2026-09/);
 result={months:['2026-08'],rows:[{month:'2026-08',channel:'测试甲',company:'测试公司',total:'100',pending:0},{month:'2026-08',channel:'测试乙',company:'',total:'0',pending:1}]};
 await context.load();assert.equal(node('month').value,'2026-09','requested unsaved month must remain selected');
 node('month').value='2026-08';context.render();assert.match(node('rows').innerHTML,/data-generate="0" >生成账单/);assert.match(node('rows').innerHTML,/data-generate="1" disabled/);
 node('search').value='不存在';context.render();assert.match(node('rows').innerHTML,/未找到匹配/);node('search').value='';
 fail=true;await context.load();assert.match(node('message').textContent,/加载失败/);assert.doesNotMatch(node('rows').innerHTML,/暂无可生成账单的渠道办理明细/);
 console.log('Statement page: unsaved-month selection, preserved month, actionable empty states, pending generation and load errors passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
