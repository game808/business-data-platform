const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('web/dashboard.js','utf8');
const events={},timers=new Map();let next=0,renders=0;
const context=vm.createContext({state:{},$:(id)=>({addEventListener:(event,fn)=>events[id]=fn}),
 setTimeout:fn=>{timers.set(++next,fn);return next;},clearTimeout:id=>timers.delete(id),renderHistoryDatasets:()=>renders++});
vm.runInContext(source.slice(source.indexOf('    var historySearchTimer;'),source.indexOf('    async function chooseRecovery')),context);
for(const value of ['a','ab','abc'])events.historyFileSearch.call({value});
assert.equal(renders,0);assert.equal(timers.size,1);assert.equal(context.state.historySearch,'abc');
for(const fn of [...timers.values()])fn();assert.equal(renders,1);
events.historyFileSearch.call({value:'next'});events.historyDateFrom.call({value:'2026-09-01'});
assert.equal(timers.size,0);assert.equal(renders,2);assert.equal(context.state.historyDateFrom,'2026-09-01');
assert.equal(source.includes('label:"结算与利润"'),false);
assert.equal(source.includes("frame.id='settlementFrame'"),false);
assert.ok(source.includes("kind:'next:navigate',path:'/finance',tab:'upstream'"));
console.log('History debounce and settlement-center navigation passed.');
