const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('web/dashboard.js','utf8');
const start=source.indexOf('    function retentionCohortSeries('),end=source.indexOf('    function retentionCohortChart(',start),context=vm.createContext({});
vm.runInContext(source.slice(start,end),context);
const rows=[{cohortMonth:'2026-08',baseCount:100,stages:{T1:{retainedCount:80,retentionRate:.8},T2:{retainedCount:0,retentionRate:0}}},{cohortMonth:'2026-08',baseCount:300,stages:{T1:{retainedCount:150,retentionRate:.5}}},{cohortMonth:'2026-09',baseCount:200,stages:{T1:{retainedCount:120,retentionRate:.6}}},{cohortMonth:'2026-09',baseCount:null,stages:{T1:{retainedCount:99,retentionRate:null}}}];
const result=context.retentionCohortSeries(rows);
assert.equal(result.length,2);assert.equal(result[0].month,'2026-08');assert.ok(Math.abs(result[0].points[0].value-57.5)<1e-9);assert.equal(result[0].points[0].base,400);assert.equal(result[0].points[1].value,0);assert.equal(result[0].points[2],null);assert.equal(result[1].points[0].value,60);assert.equal(result[1].points[1],null);
assert.equal(source.includes('drawLine(retentionCanvas'),false);
console.log('Retention month series: weighted rates, valid zero, missing stages, and unknown bases passed.');
