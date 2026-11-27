const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const elements=new Map();
function element(id){if(!elements.has(id))elements.set(id,{id,hidden:false,innerHTML:'',textContent:'',dataset:{},before(){},setAttribute(){},addEventListener(){},querySelectorAll(){return[]},querySelector(){return element(id+'-heading')},closest(){return element(id+'-section')}});return elements.get(id)}
const ledger={products:[{income:10000,net:9000,cost:3000,profit:6000,invoices:8000,payments:4000,actualIncome:'100',costsConfirmed:true},{income:5000,net:5000,cost:1000,profit:4000,invoices:0,payments:0,actualIncome:'50',costsConfirmed:true}],costs:[{product:'A',amount:'30'},{product:'B',amount:'10'},{product:'',amount:'5'}],events:[{kind:'invoice',amount:'80'},{kind:'supplier_invoice',amount:'35'},{kind:'payment',amount:'40',confirmed:true}]};
const before=JSON.stringify(ledger);const context=vm.createContext({console,URLSearchParams,Object,location:{search:''},document:{createElement:()=>element('tabs'),querySelector:()=>element('note')},$:element,loadedMonth:'2026-09',ledger,payoutData:{payouts:[{confirmed:true,allocations:[{month:'2026-09',amount:'20'},{month:'2026-08',amount:'30'}],advance:'50'},{confirmed:false,allocations:[{month:'2026-09',amount:'40'}]}]},compute:p=>({...p,estimate:p.income,incomeKnown:true}),cents:v=>Math.round(Number(v||0)*100),costPending:c=>c.amount==null||c.amount===''||(c.mode==='unit'&&c.quantity==null&&c.sourceQuantity==null),costValue:c=>Math.round(Number(c.amount||0)*100),fmt:n=>(n/100).toFixed(2),settlementHooks:{register(phase,name,priority,run){context.run=run}}});
vm.runInContext(fs.readFileSync('web/settlement-views.js','utf8'),context);context.run();
assert.match(element('metrics').innerHTML,/应收结算（扣款后）.*140\.00/);
assert.equal(element('costs-section').hidden,true);assert.equal(element('products-section').hidden,false);
vm.runInContext("settlementView='downstream';renderSettlementView()",context);
assert.match(element('metrics').innerHTML,/本月已知应付费用.*45\.00/);
assert.match(element('metrics').innerHTML,/本月已核销付款.*20\.00/);
assert.match(element('metrics').innerHTML,/已知未付费用.*25\.00/);
assert.equal(element('products-section').hidden,true);
assert.equal(vm.runInContext('settlementViewLabels.profit',context),undefined,'利润核算视图应已移除');
assert.deepEqual(vm.runInContext('Object.keys(settlementViewLabels)',context),['upstream','downstream']);
assert.equal(JSON.stringify(ledger),before,'changing views must never alter the shared ledger');
console.log('Settlement views: upstream/downstream separation, month-specific confirmed payouts and unchanged ledger passed.');
