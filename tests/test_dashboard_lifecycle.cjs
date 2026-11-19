const fs=require('node:fs'),assert=require('node:assert/strict');const source=fs.readFileSync('web/dashboard.js','utf8'),html=fs.readFileSync('web/rights-workspace.html','utf8');
for(const id of ['fixedDashboardBody','fixedYearFilter','fixedSubnavItems','sourceDetailsModal','globalRefreshBtn','globalExportBtn'])assert.ok(html.includes('id="'+id+'"'),id);
for(const id of ['homeView','historyView','fileInput','manualEntryModal','businessView'])assert.ok(!html.includes('id="'+id+'"'),id);
for(const name of ['uploadFile','renderHistoryDatasets','refreshHomeOverview','refreshBusinessAnalysis','analyzeData'])assert.ok(!new RegExp('function '+name+'\\(').test(source),name);
assert.ok(source.includes("kind:'next:navigate'"));assert.ok(source.includes("window.platformWorkspace.bind({navigate:navigateWorkspace})"));
console.log('Only active rights module remains; legacy screens and duplicate upload paths removed.');
