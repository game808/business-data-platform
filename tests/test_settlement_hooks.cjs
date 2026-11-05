const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const context=vm.createContext({});
vm.runInContext(fs.readFileSync('web/settlement-hooks.js','utf8'),context);
const order=vm.runInContext(`const calls=[];
settlementHooks.register('render','layout',20,()=>calls.push('layout'));
settlementHooks.register('render','costs',10,()=>calls.push('costs'));
settlementHooks.run('render');calls.join(',');`,context);
assert.equal(order,'costs,layout');
assert.throws(()=>vm.runInContext("settlementHooks.register('render','costs',1,()=>{})",context));
for(const file of ['settlement-core.js','settlement-enhancements.js','settlement-layout.js','settlement-start.js']){
 const source=fs.readFileSync('web/'+file,'utf8');new vm.Script(source);
 assert.doesNotMatch(source,/\b(?:render|openEditor)\s*=\s*function/);
}
console.log('Settlement hooks: explicit order and no function overrides OK');
