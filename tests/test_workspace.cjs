const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('web/dashboard.js','utf8'),workspace=fs.readFileSync('web/workspace.js','utf8');
const state={fixedType:'rights_product',fixedYear:'',fixedSection:'overview',fixedDashboards:{},managerSearch:'',monthlyMonthRange:3,rightsDailyProductFilter:'',rightsExpandedDistributors:{}};
const nodes={};let frameLoads=0,refreshes=0;
const frame={_src:'',getAttribute(){return this._src;},set src(value){this._src=value;frameLoads++;}};
const context=vm.createContext({state,window:{platformWorkspace:{capture(){}}},document:{body:{dataset:{view:'analysis'}},querySelectorAll:()=>[]},
 $:id=>id==='configurationFrame'?frame:(nodes[id]??={classList:{toggle(){} }}),
 renderHistoryDatasets(){},renderHistoryAnalyses(){},refreshDatasets(){},refreshHistory(){},renderFixedDashboard(){},refreshBusinessAnalysis(){},notifyWorkspace(){},
 refreshFixedDashboards:async()=>{refreshes++;},fixedSectionItems:type=>['overview','month','year',...(type==='rights_product'?['refund','retention','settlement']:[])].map(value=>({value}))});
vm.runInContext(source.slice(source.indexOf('    function switchView('),source.indexOf('    async function analyzeData()')),context);
(async()=>{
 state.fixedSection='refund';state.fixedYear='2026';state.managerSearch='保持筛选';state.monthlyMonthRange=6;
 await context.navigateWorkspace({view:'analysis',type:'qinghai_topup',section:'month'});
 assert.equal(state.fixedSection,'month');assert.equal(state.monthlyMonthRange,3);
 state.monthlyMonthRange=12;
 await context.navigateWorkspace({view:'analysis',type:'rights_product'});
 assert.equal(state.fixedSection,'refund');assert.equal(state.managerSearch,'保持筛选');assert.equal(state.monthlyMonthRange,6);
 await context.navigateWorkspace({view:'analysis',type:'qinghai_topup'});
 assert.equal(state.fixedSection,'month');assert.equal(state.monthlyMonthRange,12);
 context.switchView('history');context.switchView('analysis');assert.equal(state.fixedSection,'month','returning to dashboard must not reset the selected view');
 context.switchView('configuration');context.switchView('history');context.switchView('configuration');
 assert.equal(frameLoads,1,'configuration iframe and its unsaved state must survive navigation');
 assert.equal(refreshes,3);
 const commands=vm.createContext({});vm.runInContext(workspace.slice(workspace.indexOf(' function resolve(query)'),workspace.indexOf(' async function runCommand')),commands);
 assert.equal(commands.resolve('权益产品退费').section,'refund');
 assert.equal(commands.resolve('下游调价').tab,'downstream');
 assert.equal(commands.resolve('客户经理白名单').tab,'manager');
 assert.equal(commands.resolve('青海话费整月明细').type,'qinghai_topup');
 assert.equal(commands.resolve('随意执行未知操作'),null);
 assert.equal(commands.resolve('青海退款'),null);
 const routes=vm.createContext({});vm.runInContext(workspace.slice(workspace.indexOf(' const types='),workspace.indexOf(' function capture()')),routes);
 assert.equal(routes.parseRoute('').view,'home');
 assert.equal(routes.parseRoute('#/home').view,'home','home links should open the monthly overview');
 assert.doesNotMatch(workspace,/workspaceRecentRoutes|renderRecents/,'recent navigation should no longer be stored or rendered');
 const overviewNodes={homeOverviewBody:{setAttribute(){},innerHTML:''}};
 const overview=vm.createContext({$:id=>overviewNodes[id],api:async()=>({dashboards:{rights_product:{monthly:{count:5590,latestPeriod:'2026-09',countPeriodRate:0.1},daily:{latestPeriod:'2026-09-30'}},micro_topup:{monthly:{amount:1234.5,count:20,profit:45.6,latestPeriod:'2026-09'}}}}),businessLabel:t=>t,number:v=>String(v??0),escapeHtml:v=>String(v),businessAnalysisTag:(label,v)=>label+':'+(v??'—'),fixedYoyRate:(m,t)=>t==='rights_product'?m.countYoyRate:m.amountYoyRate,fixedPeriodRate:(m,t)=>t==='rights_product'?m.countPeriodRate:m.amountPeriodRate,showsProfit:t=>t==='micro_topup'});
 vm.runInContext(source.slice(source.indexOf('    var homeOverviewRequest='),source.indexOf('    async function refreshBusinessAnalysis()')),overview);
 await overview.refreshHomeOverview();
 const overviewHTML=overviewNodes.homeOverviewBody.innerHTML;
 assert.equal((overviewHTML.match(/data-home-business=/g)||[]).length,4);
 assert.match(overviewHTML,/5590 <small>笔/);
 assert.match(overviewHTML,/1234.5 <small>元/);
 assert.match(overviewHTML,/当月利润[\s\S]*45.6/);
 assert.match(overviewHTML,/尚未导入数据/);
 console.log('Workspace: business preferences, view return, persistent configuration iframe and safe command routing passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
