const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('web/dashboard.js','utf8');
const start=source.indexOf('    function retentionCohortSeries('),end=source.indexOf('    function retentionCohortChart(',start),context=vm.createContext({});
const paletteStart=source.indexOf('    var dashboardSeriesColors=');
const paletteEnd=source.indexOf('    function uiColor(',paletteStart);
vm.runInContext(source.slice(paletteStart,paletteEnd),context);
vm.runInContext(source.slice(start,end),context);
const rows=[{cohortMonth:'2026-09',product:'产品B',baseCount:100,stages:{T1:{retainedCount:100,retentionRate:1},T2:{retainedCount:60,retentionRate:.6}}},{cohortMonth:'2026-09',product:'产品A',baseCount:200,stages:{T1:{retainedCount:200,retentionRate:1},T2:{retainedCount:120,retentionRate:.6},T3:{retainedCount:0,retentionRate:0}}},{cohortMonth:'2026-09',product:'未知base',baseCount:null,stages:{T1:{retainedCount:99,retentionRate:null}}}];
const result=context.retentionCohortSeries(rows);
assert.equal(result.length,2);assert.equal(result[0].product,'产品A');assert.equal(result[0].points[0].value,100);assert.equal(result[0].points[0].base,200);assert.equal(result[0].points[1].value,60);assert.equal(result[0].points[2].value,0);assert.equal(result[0].points[3],null);assert.equal(result[1].product,'产品B');assert.equal(result[1].points[0].value,100);assert.equal(result[1].points[1].value,60);assert.equal(result[1].points[2],null);
assert.equal(source.includes('drawLine(retentionCanvas'),false);
console.log('Retention product series: per-product rates, valid zero, missing stages, and unknown bases passed.');
const sectionStart=source.indexOf('      function retentionTrendSection('),sectionEnd=source.indexOf('      function refundSection(',sectionStart);
context.state={retentionChartMonthFilter:'',retentionProductFilter:'产品乙'};
context.data={retention:{rows:[
  {cohortMonth:'2026-09',product:'产品甲',baseCount:100,stages:{T1:{retainedCount:100,retentionRate:1}}},
  {cohortMonth:'2026-09',product:'产品乙',baseCount:200,stages:{T1:{retainedCount:200,retentionRate:1}}},
  {cohortMonth:'2026-09',product:'四川医保宝会员',baseCount:300,stages:{T1:{retainedCount:300,retentionRate:1}}},
  {cohortMonth:'2026-08',product:'产品甲',baseCount:50,stages:{T1:{retainedCount:50,retentionRate:1}}}
]}};
context.escapeHtml=value=>String(value).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/'/g,'&#39;');
let chartRows;
context.retentionCohortChart=items=>{chartRows=items;return '<svg></svg>';};
vm.runInContext(source.slice(sectionStart,sectionEnd),context);
let section=context.retentionTrendSection();
assert.match(section,/id="retentionChartMonthFilter"/);assert.equal(chartRows.length,2);assert.ok(chartRows.every(r=>r.cohortMonth==='2026-09'));assert.ok(chartRows.every(r=>r.product!=='四川医保宝会员'),'sichuan product must be excluded');assert.equal(context.state.retentionProductFilter,'产品乙','chart filter must not change table filter');
context.state.retentionChartMonthFilter='2026-08';context.retentionTrendSection();assert.equal(chartRows.length,1);assert.equal(chartRows[0].product,'产品甲');
context.state.retentionChartMonthFilter='已不存在的月份';context.retentionTrendSection();assert.equal(context.state.retentionChartMonthFilter,'2026-09');assert.equal(chartRows.length,2);
assert.match(source,/updateFixedRegion\('retention-chart'\)/);
assert.match(source,/kind==='retention-chart'&&fresh/);
console.log('Retention chart month selection: month-only, Sichuan exclusion, independent detail filter, and stale selection reset passed.');
const chartEnd=source.indexOf('    function drawLine(',end);
vm.runInContext(source.slice(end,chartEnd),context);
context.number=v=>String(v);
let animated=context.retentionCohortChart(rows);
assert.match(animated,/--retention-duration:1200ms/);
assert.match(animated,/class="retention-animated-line" pathLength="1"/);
assert.match(animated,/class="retention-animated-point"/);
assert.match(context.retentionCohortChart(rows,800),/--retention-duration:800ms/);
assert.match(source,/html=retentionTrendSection\(800\)/);
const motionCss=fs.readFileSync('web/next-module.css','utf8');
assert.match(motionCss,/@media\(prefers-reduced-motion:reduce\)[^}]*retention-animated-point[^}]*animation:none/);
assert.doesNotMatch(motionCss,/retention-line-draw[^;}]*infinite/);
console.log('Retention animation: entry/switch timing, points, single playback and reduced motion passed.');
let observed,observerCallback,disconnects=0;const classes=new Set();
context.document={querySelector:()=>({isConnected:true,classList:{add:n=>classes.add(n),remove:n=>classes.delete(n)}})};
context.window={matchMedia:()=>({matches:false})};context.requestAnimationFrame=fn=>fn();
context.IntersectionObserver=function(callback){observerCallback=callback;this.observe=x=>observed=x;this.disconnect=()=>disconnects++;};
vm.runInContext(source.slice(source.indexOf('    var retentionMotionObserver='),source.indexOf('    function drawLine(')),context);
context.startRetentionMotion();assert.ok(observed);assert.ok(classes.has('retention-motion-pending'));assert.ok(!classes.has('retention-motion-play'));
observerCallback([{isIntersecting:false}]);assert.ok(!classes.has('retention-motion-play'));
observerCallback([{isIntersecting:true}]);assert.ok(classes.has('retention-motion-play'));assert.ok(!classes.has('retention-motion-pending'));assert.equal(disconnects,1);
classes.clear();context.window.matchMedia=()=>({matches:true});context.startRetentionMotion();assert.equal(classes.size,0);
console.log('Motion starts only when visible, plays once, and respects reduced-motion settings.');
