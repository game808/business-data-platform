const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('web/dashboard.js','utf8'),ctx=vm.createContext({});
vm.runInContext(source.slice(source.indexOf('    function rightsComparisonRows('),source.indexOf('    function drawFixedDailyTrend(')),ctx);
const data={currentMonthDailyRows:[{period:'2026-10-02',count:99},{period:'2026-10-01',count:99}],rightsDailyFilterRows:[{period:'2026-10-01',product:'山西移动-龙腾',count:10},{period:'2026-10-01',product:'山西移动-锦江',count:5},{period:'2026-10-01',product:'广西电信-龙腾',count:80},{period:'2026-10-02',product:'河北移动',count:99}],refunds:{cohortDailyRows:[{period:'2026-10-01',product:'山西移动-龙腾',refundCount:2},{period:'2026-10-01',product:'广西电信-龙腾',refundCount:8}]}};
const before=JSON.stringify(data),rows=ctx.rightsComparisonRows(data);
assert.equal(rows[0].count,15);assert.equal(rows[0].refundCount,2);assert.equal(rows[1].count,0);assert.equal(rows[1].countPeriodRate,-1);
assert.equal(JSON.stringify(data),before,'chart scope must not change original dashboard totals or source records');
console.log('Rights comparison: Shanxi-only bookings/refunds, sorted days and unchanged original totals passed.');
