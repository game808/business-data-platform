const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('web/dashboard.js','utf8');
const constants=source.slice(source.indexOf('    const standardNumberFormat'),source.indexOf('    function invalidateFixedDashboardCache'));
const functions=source.slice(source.indexOf('    function number('),source.indexOf('    function trend('));
const clock=source.slice(source.indexOf('    function updateSystemClock('),source.indexOf('    function toast('));
let constructed=0;
const countedIntl={NumberFormat:function(...args){constructed++;return new Intl.NumberFormat(...args);},DateTimeFormat:function(...args){constructed++;return new Intl.DateTimeFormat(...args);}};
const context=vm.createContext({Intl:countedIntl,$:()=>({textContent:''})});
vm.runInContext(constants+functions+clock,context);
assert.equal(constructed,7);
for(const value of [null,undefined,0,-0,1,-1,0.123456,-0.123456,9999.999,123456789,'1234.50',NaN,Infinity]){
 context.value=value;
 for(const compact of [false,true]){
  context.compact=compact;
  assert.equal(vm.runInContext('number(value,compact)',context),value==null?'—':new Intl.NumberFormat('zh-CN',{maximumFractionDigits:2,notation:compact?'compact':'standard'}).format(value));
 }
 for(const signed of [false,true]){
  const options={style:'percent',maximumFractionDigits:2,...(signed?{signDisplay:'exceptZero'}:{})};
  assert.equal(vm.runInContext((signed?'percent':'plainPercent')+'(value)',context),value==null?'—':new Intl.NumberFormat('zh-CN',options).format(value));
 }
 const expected=value==null?'—':(value>0?'↑ ':value<0?'↓ ':'→ ')+new Intl.NumberFormat('zh-CN',{style:'percent',maximumFractionDigits:2}).format(Math.abs(value));
 assert.equal(vm.runInContext('rate(value)',context),expected);
}
vm.runInContext('for(let i=0;i<10000;i++){number(i,false);number(i,true);percent(i/100);plainPercent(i/100);rate(-i/100);}updateSystemClock();',context);
assert.equal(constructed,7,'rendering must not construct more formatters');
const core=fs.readFileSync('web/settlement-core.js','utf8');
vm.runInContext(core.slice(core.indexOf('const settlementMoneyFormat'),core.indexOf('const today')),context);
for(const amount of [0,1,123456,-123456,1e10]){context.amount=amount;assert.equal(vm.runInContext('fmt(amount)',context),new Intl.NumberFormat('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2}).format(amount/100));}
assert.equal(constructed,8);
console.log('Formatter reuse and display parity passed (50,000 calls; no repeated construction).');
