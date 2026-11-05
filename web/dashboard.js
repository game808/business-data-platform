var state = { datasetId: null, schema: null, result: null, metric: "", dimensions: [], datasets: [], monthlyGroups:[], history: [], historySearch:"", historyDateFrom:"", historyDateTo:"", historyFormat:"", historyPage:1, historyPageSize:10, historySelectedGroups:{}, fixedDashboards: {}, fixedDashboardCache: {}, fixedDashboardCacheGeneration: 0, fixedType: "rights_product", fixedYear: "", fixedMonth: "", fixedSection: "overview", fixedTrendMetricByType: {rights_product:"count",micro_topup:"amount",qinghai_topup:"amount",manager_topup:"amount"}, fixedChartScaleModeByType:{}, monthlyCellMode:"compact", managerCityFilter: "", managerSearch:"", rightsDailyDistributorFilter: "", rightsDailyProductFilter: "", rightsDailyView: "detail", rightsExpandedDistributors: {}, refundExpandedRows:{}, retentionProductFilter: "", retentionStageRange: 3, dailyDayRange: 7, monthlyMonthRange: 3, businessAnalysisDashboards: {}, modalReturnFocus: null, sourceDetailsHtml:"" };
    const standardNumberFormat = new Intl.NumberFormat('zh-CN', {maximumFractionDigits:2, notation:'standard'});
    const compactNumberFormat = new Intl.NumberFormat('zh-CN', {maximumFractionDigits:2, notation:'compact'});
    const signedPercentFormat = new Intl.NumberFormat('zh-CN', {style:'percent', maximumFractionDigits:2, signDisplay:'exceptZero'});
    const plainPercentFormat = new Intl.NumberFormat('zh-CN', {style:'percent', maximumFractionDigits:2});
    const integerNumberFormat = new Intl.NumberFormat('zh-CN', {maximumFractionDigits:0});
    const systemClockFormat = new Intl.DateTimeFormat('zh-CN', {hour:'2-digit', minute:'2-digit', second:'2-digit', hour12:false});
    const syncTimeFormat = new Intl.DateTimeFormat('zh-CN', {timeZone:'Asia/Shanghai', year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', second:'2-digit', hour12:false});
    function invalidateFixedDashboardCache(){
      state.fixedDashboardCache={};
      state.fixedDashboardCacheGeneration=(state.fixedDashboardCacheGeneration||0)+1;
    }
    var $ = function(id) { return document.getElementById(id); };

    function setSidebarCollapsed(collapsed, remember) {
      $("analysisView").classList.toggle("sidebar-collapsed", collapsed);
      var button = $("sidebarToggle");
      button.textContent = collapsed ? "›" : "‹";
      button.setAttribute("aria-expanded", collapsed ? "false" : "true");
      button.title = collapsed ? "展开导入栏" : "收起导入栏";
      if (remember) localStorage.setItem("dashboardSidebarCollapsed", collapsed ? "1" : "0");
    }

    function showLoading(show, message) { $("loading").classList.toggle("show", show);if(message)$("loadingText").textContent=message;if(!show)$("loadingText").textContent="正在处理，请稍候…"; }
    function updateSystemClock() {
      var clock=$("systemClock");
      if(clock)clock.textContent=systemClockFormat.format(new Date());
    }
    function toast(message, isError) {
      var node = $("toast");
      node.textContent = message;
      node.className = "toast show" + (isError ? " error" : "");
      clearTimeout(toast.timer);
      toast.timer = setTimeout(function() { node.className = "toast"; }, 3000);
    }
    async function api(path, options) {
      if (window.location.protocol === "file:") {
        throw new Error("打开方式不正确：请双击程序目录中的“启动统计网站.command”，不要直接打开网页 HTML 文件");
      }
      options=Object.assign({},options||{});
      options.headers=new Headers(options.headers||{});
      options.headers.set("X-Dashboard-Request","1");
      var response = await fetch(path, options);
      var data = await response.json().catch(function() { return {}; });
      if (!response.ok) throw new Error(data.error || "请求失败");
      if(options.method==='POST')window.dispatchEvent(new Event('platform:data-changed'));
      return data;
    }
    function uploadApi(file) {
      return new Promise(function(resolve,reject){
        var xhr=new XMLHttpRequest();
        xhr.open("POST","/api/upload");
        xhr.timeout=600000;
        xhr.setRequestHeader("X-Dashboard-Request","1");
        xhr.setRequestHeader("Content-Type","application/octet-stream");
        xhr.setRequestHeader("X-Filename",encodeURIComponent(file.name));
        xhr.setRequestHeader("X-Business-Type","auto");
        if($("retentionUploadMonth").value)xhr.setRequestHeader("X-Retention-Month",$("retentionUploadMonth").value);
        xhr.upload.addEventListener("progress",function(event){if(event.lengthComputable){var value=Math.min(100,Math.round(event.loaded/event.total*100));$("loadingText").textContent=value<100?"正在上传 "+value+"%":"上传完成，正在解析数据…";}});
        xhr.upload.addEventListener("load",function(){$("loadingText").textContent="上传完成，正在解析数据…";});
        xhr.addEventListener("load",function(){var data={};try{data=JSON.parse(xhr.responseText||"{}");}catch(_error){}if(xhr.status>=200&&xhr.status<300)resolve(data);else reject(new Error(data.error||"上传失败"));});
        xhr.addEventListener("error",function(){reject(new Error("上传中断，请检查文件后重试"));});
        xhr.addEventListener("timeout",function(){reject(new Error("处理超过 10 分钟，请先到历史数据核对是否已保存，再决定是否重试"));});
        xhr.addEventListener("abort",function(){reject(new Error("上传已中断，请先核对历史数据再重试"));});
        xhr.send(file);
      });
    }
    function fillSelect(node, columns, selected, includeRowCount) {
      node.innerHTML = "";
      if (includeRowCount) {
        var countOption = document.createElement("option");
        countOption.value = "__row_count__";
        countOption.textContent = "笔数（记录条数）";
        countOption.selected = selected === "__row_count__";
        node.appendChild(countOption);
      }
      columns.forEach(function(column) {
        var option = document.createElement("option");
        option.value = column.name;
        option.textContent = column.name + " · " + ({date:"日期", number:"数值", text:"文本"}[column.type] || column.type);
        option.selected = column.name === selected;
        node.appendChild(option);
      });
    }
    function loadDataset(data) {
      state.datasetId = data.datasetId;
      state.schema = data;
      $("fileName").textContent = data.fileName;
      $("rowCount").textContent = data.rowCount.toLocaleString("zh-CN") + " 行数据";
      var distribution=data.distribution;
      $("distributionNote").textContent=distribution?"分配（去重前）：小额话费 "+distribution.micro_topup+" 行，青海话费 "+distribution.qinghai_topup+" 行；其中 "+distribution.sharedRows+" 行两边统计，"+distribution.excludedRows+" 行未纳入。":"";
      $("datasetPill").style.display = "block";
      $("config").style.display = "none";
      fillSelect($("dateColumn"), data.columns, data.suggested.dateColumn, false);
      fillSelect($("metricColumn"), data.columns, "__row_count__", true);
      syncMetricMode();
      renderDimensions(data.columns, data.suggested.dimensions || []);
      if(data.businessType==="topup_total"){
        state.fixedType=distribution&&distribution.micro_topup===0&&distribution.qinghai_topup>0?"qinghai_topup":"micro_topup";
      }else if(data.businessType){state.fixedType=["rights_retention","rights_refund"].includes(data.businessType)?"rights_product":data.businessType;}
      toast((data.businessType ? "已识别为“" + businessLabel(data.businessType) + "”，" : "") + "数据载入成功" + channelScopeNote(data.channelScope));
      state.fixedYear="";
      setSidebarCollapsed(true, false);
      refreshFixedDashboards();
      if(data.retentionImportIssues&&data.retentionImportIssues.count)showRightsImportReview(data.retentionImportIssues);
    }
    function rightsImportIssuesTable(samples){return '<div style="overflow:auto"><table><thead><tr><th>工作表</th><th>产品</th><th>原办理时间</th><th>观察月份</th><th>待核对原因</th></tr></thead><tbody>'+(samples||[]).map(function(row){return '<tr><td>'+escapeHtml(row.sheet)+'</td><td>'+escapeHtml(row.product)+'</td><td>'+escapeHtml(row.originalTime)+'</td><td>'+escapeHtml(row.observationMonth||'未选择')+'</td><td>'+escapeHtml(row.reason)+'</td></tr>';}).join('')+'</tbody></table></div>';}
    function showRightsImportReview(info){
      var dialog=$('rightsImportReview');if(!dialog){dialog=document.createElement('dialog');dialog.id='rightsImportReview';dialog.style.cssText='width:min(960px,94vw);max-height:86vh;overflow:auto;padding:24px;border:1px solid #e2e8f0;border-radius:var(--radius-lg);background:var(--paper);color:var(--ink)';document.body.append(dialog);}
      dialog.innerHTML='<h2>数据已保存，部分留存待核对</h2><p style="line-height:1.8">新增和正常留存已导入；有 <strong>'+Number(info.count)+'</strong> 条留存月份存在冲突，原始记录已保留，暂不计入留存率。请按下列办理时间和状态核对，平台没有自动改动月份。</p>'+rightsImportIssuesTable(info.samples)+'<p style="color:var(--muted)">此处最多展示20条样例；完整原始数据已保存在历史数据中。</p><button type="button" id="closeRightsImportReview" class="btn btn-primary">知道了</button>';
      $('closeRightsImportReview').onclick=function(){dialog.close();};dialog.showModal();
    }
    function renderDimensions(columns, selected) {
      var list = $("dimensionList");
      list.innerHTML = "";
      columns.forEach(function(column) {
        var label = document.createElement("label");
        var input = document.createElement("input");
        input.type = "checkbox";
        input.value = column.name;
        input.checked = selected.indexOf(column.name) >= 0;
        var text = document.createElement("span");
        text.textContent = column.name;
        label.appendChild(input);
        label.appendChild(text);
        list.appendChild(label);
      });
    }
    async function uploadFile(file) {
      if (!file) return;
      if($("uploadOptions")&&$("uploadOptions").open)$("uploadOptions").close();
      if(file.size>100*1024*1024){toast("文件超过 100MB 限制",true);return;}
      if(state.uploading){toast("文件正在上传，请稍候");return;}
      state.uploading=true;
      showLoading(true,"准备上传…");
      try {
        var data = await uploadApi(file);
        invalidateFixedDashboardCache();
        loadDataset(data);
        switchView("analysis");
        // History is refreshed when opened; don't hold the upload UI for a full-library scan.
      } catch (error) { toast(error.message, true); }
      finally { state.uploading=false;showLoading(false);$("fileInput").value=""; }
    }
    var manualFieldDefinitions={
      rights_product:[
        {key:"date",label:"办理日期",type:"date"},
        {key:"phone",label:"手机号（用于去重，可选）",type:"text",placeholder:"请输入手机号",required:false},
        {key:"distributor",label:"分销商",type:"text",placeholder:"请输入分销商名称"},
        {key:"product",label:"产品名称",type:"text",placeholder:"请输入权益产品名称"}
      ],
      micro_topup:[
        {key:"date",label:"充值日期",type:"date"},
        {key:"orderNumber",label:"订单号（用于去重，可选）",type:"text",placeholder:"请输入订单号",required:false},
        {key:"distributor",label:"分销商",type:"text",placeholder:"请输入分销商名称"},
        {key:"amount",label:"销售价 / 充值金额（元）",type:"number",step:"0.01",min:"0"},
        {key:"purchasePrice",label:"进货价（元）",type:"number",step:"0.01",min:"0"},
        {key:"faceValue",label:"面值（元）",type:"number",step:"0.01",min:"0.01"},
        {key:"purchaseChannel",label:"进货渠道",type:"text",placeholder:"请输入进货渠道"}
      ],
      manager_topup:[
        {key:"date",label:"充值日期",type:"date"},
        {key:"orderNumber",label:"订单号（用于去重，可选）",type:"text",placeholder:"请输入订单号",required:false},
        {key:"city",label:"地市",type:"text",placeholder:"请输入地市"},
        {key:"manager",label:"客户经理",type:"text",placeholder:"请输入客户经理姓名"},
        {key:"amount",label:"充值金额（元）",type:"number",step:"0.01",min:"0"}
      ],
      rights_retention:[
        {key:"retentionMonth",label:"留存月份",type:"month"},
        {key:"phone",label:"留存手机号",type:"text",placeholder:"平台将自动匹配原办理月份和产品"}
      ]
    };
    manualFieldDefinitions.qinghai_topup=[
      {key:"date",label:"充值日期",type:"date"},
      {key:"orderNumber",label:"订单号（用于去重，可选）",type:"text",placeholder:"请输入订单号",required:false},
      {key:"distributor",label:"分销商",type:"text",placeholder:"请输入分销商名称"},
      {key:"amount",label:"充值金额（元）",type:"number",step:"0.01",min:"0"},
      {key:"faceValue",label:"面值（元）",type:"number",step:"0.01",min:"0.01"},
      {key:"purchaseChannel",label:"进货渠道",type:"text",placeholder:"请输入进货渠道"}
    ];
    function localToday(){var now=new Date();return new Date(now.getTime()-now.getTimezoneOffset()*60000).toISOString().slice(0,10);}
    function previousMonth(month){var parts=month.split("-").map(Number),date=new Date(parts[0],parts[1]-2,1);return date.getFullYear()+"-"+String(date.getMonth()+1).padStart(2,"0");}
    function renderManualEntryFields(){
      var type=$("manualBusinessType").value,today=localToday(),currentMonth=today.slice(0,7);
      $("manualEntryFields").innerHTML=(manualFieldDefinitions[type]||[]).map(function(field){
        var initial=field.type==="date"?today:field.key==="retentionMonth"?currentMonth:field.key==="cohortMonth"?previousMonth(currentMonth):"";
        return "<div class='field'><label for='manual_"+field.key+"'>"+escapeHtml(field.label)+"</label><input class='manual-input' id='manual_"+field.key+"' data-manual-key='"+field.key+"' type='"+field.type+"' value='"+initial+"' "+(field.placeholder?"placeholder='"+escapeHtml(field.placeholder)+"' ":"")+(field.step?"step='"+field.step+"' ":"")+(field.min?"min='"+field.min+"' ":"")+(field.required===false?"":"required")+"></div>";
      }).join("");
    }
    function openManualEntry(){
      state.modalReturnFocus=document.activeElement;
      var selected=state.schema&&state.schema.businessType;
      if(selected==="topup_total")selected=state.fixedType==="qinghai_topup"?"qinghai_topup":"micro_topup";
      if(!selected)selected=state.fixedType;
      $("manualBusinessType").value=selected&&manualFieldDefinitions[selected]?selected:"rights_product";
      renderManualEntryFields();
      $("manualEntryModal").classList.add("show");
      $("manualEntryModal").setAttribute("aria-hidden","false");
      requestAnimationFrame(function(){var first=$("manualEntryForm").querySelector("input,select,button");if(first)first.focus();});
    }
    function closeManualEntry(){
      $("manualEntryModal").classList.remove("show");
      $("manualEntryModal").setAttribute("aria-hidden","true");
      if(state.modalReturnFocus&&document.contains(state.modalReturnFocus))state.modalReturnFocus.focus();
      state.modalReturnFocus=null;
    }
    function openSourceDetails(){
      state.modalReturnFocus=document.activeElement;
      $("sourceDetailsContent").innerHTML=state.sourceDetailsHtml||"<p>暂无同步详情。</p>";
      $("sourceDetailsModal").classList.add("show");
      $("sourceDetailsModal").setAttribute("aria-hidden","false");
      requestAnimationFrame(function(){$("closeSourceDetailsBtn").focus();});
    }
    function closeSourceDetails(){
      $("sourceDetailsModal").classList.remove("show");
      $("sourceDetailsModal").setAttribute("aria-hidden","true");
      if(state.modalReturnFocus&&document.contains(state.modalReturnFocus))state.modalReturnFocus.focus();
      state.modalReturnFocus=null;
    }
    async function saveManualEntry(event){
      event.preventDefault();
      var payload={businessType:$("manualBusinessType").value};
      $("manualEntryFields").querySelectorAll("[data-manual-key]").forEach(function(input){payload[input.dataset.manualKey]=input.value;});
      var button=$("saveManualEntryBtn");button.disabled=true;showLoading(true);
      try{
        var data=await api("/api/manual-entry",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
        invalidateFixedDashboardCache();
        state.fixedType=data.businessType==="rights_retention"?"rights_product":data.businessType;
        state.fixedYear="";
        closeManualEntry();
        await Promise.all([refreshDatasets(),refreshHistory(),refreshFixedDashboards()]);
        toast("手动数据已保存" + channelScopeNote(data.channelScope));
      }catch(error){toast(error.message,true);}
      finally{button.disabled=false;showLoading(false);}
    }
    function selectedDimensions() {
      return Array.from($("dimensionList").querySelectorAll("input:checked")).map(function(input) { return input.value; });
    }
    function metricLabel(value) { return value === "__row_count__" ? "笔数" : value; }
    function syncMetricMode() {
      var isCount = $("metricColumn").value === "__row_count__";
      $("aggregation").disabled = isCount;
      if (isCount) $("aggregation").value = "count";
      else if ($("aggregation").value === "count") $("aggregation").value = "sum";
    }
    function switchView(name) {
      if(["home","analysis","business","history","configuration"].indexOf(name)<0)return;
      if(window.platformWorkspace){if(window.platformWorkspace.beforeNavigate)window.platformWorkspace.beforeNavigate();else window.platformWorkspace.capture();}
      document.body.dataset.view=name;
      ["home","analysis","business","history","configuration"].forEach(function(view) {
        $(view + "View").classList.toggle("active", view === name);
      });
      document.querySelectorAll(".nav-btn[data-view]").forEach(function(button) {
        button.classList.toggle("active", button.dataset.view === name);
      });
      if (name === "home") refreshHomeOverview();
      if (name === "history") { renderHistoryDatasets(); renderHistoryAnalyses(); refreshDatasets(); refreshHistory(); }
      if (name === "analysis") renderFixedDashboard();
      if (name === "business") refreshBusinessAnalysis();
      if (name === "configuration") {var frame=$("configurationFrame");if(!frame.getAttribute("src"))frame.src="/configuration?embed=1";}
      notifyWorkspace();
    }
    var workspaceBusinessStates={};
    var workspaceStateKeys=['fixedYear','fixedMonth','fixedSection','managerCityFilter','managerSearch','rightsDailyDistributorFilter','rightsDailyProductFilter','rightsDailyView','rightsExpandedDistributors','refundExpandedRows','retentionProductFilter','retentionStageRange','dailyDayRange','monthlyMonthRange','monthlyCellMode','rightsCohortMonth','refundAuditSearch','refundAuditPage','refundAuditOnlyOver','refundAuditShowResolved'];
    var workspaceDefaults=JSON.parse(JSON.stringify(state));
    async function navigateWorkspace(target){
      var view=target.view||'analysis',type=target.type||state.fixedType;
      if(type==='rights_product'&&target.section==='settlement'){if(window.parent!==window)window.parent.postMessage({kind:'next:navigate',path:'/finance',tab:'upstream'},location.origin);else location.assign('/next/#/finance?tab=upstream');return;}
      if(['rights_product','micro_topup','qinghai_topup','manager_topup'].indexOf(type)<0)return;
      if(type!==state.fixedType){
        var previous={};workspaceStateKeys.forEach(function(key){previous[key]=state[key];});
        workspaceBusinessStates[state.fixedType]=JSON.parse(JSON.stringify(previous));
        var remembered=workspaceBusinessStates[type]||workspaceDefaults;
        workspaceStateKeys.forEach(function(key){state[key]=remembered[key];});state.fixedType=type;
      }
      if(target.year!==undefined&&(!target.year||/^\d{4}$/.test(target.year))){if(target.year!==state.fixedYear)state.fixedMonth='';state.fixedYear=target.year;}
      if(target.month!==undefined&&/^\d{4}-(0[1-9]|1[0-2])$/.test(target.month)){state.fixedMonth=target.month;state.fixedYear=target.month.slice(0,4);state.rightsCohortMonth=target.month;}
      if(target.section&&fixedSectionItems(type).some(function(item){return item.value===target.section;}))state.fixedSection=target.section;
      switchView(view);
      if(view==='analysis')await refreshFixedDashboards();
      if(view==='configuration'&&target.tab){
        var frame=$('configurationFrame');
        var selectTab=function(){frame.contentWindow.postMessage({kind:'workspace:configuration-tab',tab:target.tab},location.origin);};
        if(frame.contentDocument&&frame.contentDocument.URL.indexOf('/configuration')>=0&&frame.contentDocument.readyState==='complete')selectTab();
        else frame.addEventListener('load',selectTab,{once:true});
      }
    }
    async function analyzeData() {
      if (!state.datasetId) return;
      var dateColumn = $("dateColumn").value;
      var metricColumn = $("metricColumn").value;
      if (!dateColumn || !metricColumn) { toast("请选择日期列和指标列", true); return; }
      showLoading(true);
      try {
        var dimensions = selectedDimensions().filter(function(name) { return name !== dateColumn && name !== metricColumn; });
        var result = await api("/api/analyze", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            datasetId: state.datasetId,
            dateColumn: dateColumn,
            metricColumn: metricColumn,
            dimensions: dimensions,
            grain: $("grain").value,
            aggregation: $("aggregation").value
          })
        });
        state.result = result;
        state.metric = metricColumn;
        state.dimensions = dimensions;
        renderDashboard();
        await refreshHistory();
      } catch (error) { toast(error.message, true); }
      finally { showLoading(false); }
    }
    function number(value, compact) {
      if (value === null || value === undefined) return "—";
      return (compact ? compactNumberFormat : standardNumberFormat).format(value);
    }
    function percent(value) {
      if (value === null || value === undefined) return "—";
      return signedPercentFormat.format(value);
    }
    function plainPercent(value) {
      if (value === null || value === undefined) return "—";
      return plainPercentFormat.format(value);
    }
    function rate(value) {
      if (value === null || value === undefined) return "—";
      return (value > 0 ? "↑ " : value < 0 ? "↓ " : "→ ") + plainPercent(Math.abs(value));
    }
    function trend(value) {
      if (value === null || value === undefined) return "<span class='trend na'>—</span>";
      var cls=value>0?"up":value<0?"down":"flat",arrow=value>0?"↑":value<0?"↓":"→";
      return "<span class='trend "+cls+"'>"+arrow+" "+plainPercent(Math.abs(value))+"</span>";
    }
    function profitHtml(value,label) {
      var prefix=label===undefined?"利润 ":label;
      if(value===null||value===undefined)return "<span class='profit-value na'>"+prefix+"—</span>";
      return "<span class='profit-value "+(value<0?"loss":"")+"'>"+prefix+number(value,false)+"</span>";
    }
    function trendTextHtml(text) {
      return escapeHtml(text)
        .replace(/↑\s*[+＋]?([\d,.]+(?:\.\d+)?%)/g,"<span class='trend up'>↑ $1</span>")
        .replace(/↓\s*[-−]?([\d,.]+(?:\.\d+)?%)/g,"<span class='trend down'>↓ $1</span>")
        .replace(/→\s*(0(?:\.0+)?%)/g,"<span class='trend flat'>→ $1</span>");
    }
    function setRate(id, value) {
      var node = $(id);
      node.textContent = rate(value);
      node.className = "kpi-value" + (value > 0 ? " positive" : value < 0 ? " negative" : "");
    }
    function renderDashboard() {
      var result = state.result;
      $("emptyState").style.display = "none";
      $("dashboard").style.display = "block";
      var displayMetric = metricLabel(state.metric);
      $("dashboardTitle").textContent = displayMetric + "分析";
      $("currentLabel").textContent = state.metric === "__row_count__" ? "本期笔数" : "本期值";
      $("previousLabel").textContent = state.metric === "__row_count__" ? "上期笔数" : "上期值";
      $("dashboardMeta").textContent = (state.dimensions.length ? "分项：" + state.dimensions.join(" / ") : "未选择分项字段") + " · 最新完整期间 " + result.summary.latestPeriod;
      $("currentValue").textContent = number(result.summary.value, true);
      $("currentPeriod").textContent = result.summary.latestPeriod;
      $("previousValue").textContent = number(result.summary.previousValue, true);
      setRate("momRate", result.summary.momRate);
      setRate("yoyRate", result.summary.yoyRate);
      drawLine($("trendChart"), result.trend);
      drawBars($("breakdownChart"), result.breakdown.slice(0, 10));
      renderTable(result.detail);
      var q = result.quality;
      $("qualityText").textContent = "共 " + q.totalRows.toLocaleString("zh-CN") + " 行，纳入计算 " + q.validRows.toLocaleString("zh-CN") + " 行，因日期或指标无效跳过 " + q.skippedRows.toLocaleString("zh-CN") + " 行" + (q.truncatedDetail ? "；页面明细仅展示前 5,000 行" : "") + "。基期为 0 或缺失时增长率显示为 —。";
      $("qualityText").textContent += channelScopeNote(q.channelScope);
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
    function setupCanvas(canvas) {
      var rect = canvas.getBoundingClientRect();
      var ratio = window.devicePixelRatio || 1;
      canvas.width = Math.max(1, rect.width * ratio);
      canvas.height = Math.max(1, rect.height * ratio);
      var ctx = canvas.getContext("2d");
      ctx.scale(ratio, ratio);
      return { ctx: ctx, width: rect.width, height: rect.height };
    }
    function uiColor(name, fallback) {
      var value=getComputedStyle(document.documentElement).getPropertyValue(name).trim();
      return value||fallback;
    }
    function niceChartScale(value){
      if(!isFinite(value)||value<=0)return {max:4,step:1,ticks:4};
      var padded=value*1.04,rough=padded/5,power=Math.pow(10,Math.floor(Math.log10(rough))),fraction=rough/power;
      var nice=fraction<=1?1:fraction<=2?2:fraction<=2.5?2.5:fraction<=5?5:10,step=Math.max(1,nice*power),max=Math.max(2,Math.ceil(padded/step))*step;
      return {max:max,step:step,ticks:Math.max(2,Math.round(max/step))};
    }
    function traceSmoothLine(ctx,points){
      ctx.beginPath();
      if(!points.length)return;
      ctx.moveTo(points[0].x,points[0].y);
      points.slice(1).forEach(function(point){ctx.lineTo(point.x,point.y);});
    }
    function bindChartTooltip(canvas){
      if(canvas._tooltipBound)return;
      canvas._tooltipBound=true;
      canvas.addEventListener("pointermove",function(event){
        var points=canvas._chartPoints||[],tooltip=canvas.parentElement.querySelector(".chart-tooltip"),dot=canvas.parentElement.querySelector(".chart-hover-dot");
        if(!points.length||!tooltip||!dot)return;
        var rect=canvas.getBoundingClientRect(),pointerX=event.clientX-rect.left,point=points.reduce(function(best,item){return Math.abs(item.x-pointerX)<Math.abs(best.x-pointerX)?item:best;},points[0]);
        var comparisonLabel=canvas.dataset.comparisonLabel||"较前一日";
        var rateText=point.row.rate==null?"暂无"+comparisonLabel+"数据":(comparisonLabel+" "+rate(point.row.rate));
        if(point.row.secondaryValue!==undefined){
          tooltip.innerHTML="<span>"+escapeHtml(point.row.fullPeriod||point.row.period)+"</span><strong>"+escapeHtml(canvas.dataset.primaryLabel||"办理量")+"："+number(point.row.value,false)+" 笔</strong><strong style='color:#fdba74'>"+escapeHtml(canvas.dataset.secondaryLabel||"退费笔数")+"："+number(point.row.secondaryValue,false)+" 笔</strong>";
        }else{
          tooltip.innerHTML="<span>"+escapeHtml(point.row.fullPeriod||point.row.period)+"</span><strong>"+number(point.row.value,false)+" "+escapeHtml(canvas.dataset.unit||"")+"</strong><span>"+rateText+"</span>";
        }
        tooltip.style.left=Math.max(82,Math.min(rect.width-82,point.x))+"px";
        tooltip.style.top=Math.max(64,point.y)+"px";
        tooltip.classList.add("show");
        dot.style.left=point.x+"px";dot.style.top=point.y+"px";dot.classList.add("show");
      });
      canvas.addEventListener("pointerleave",function(){var tooltip=canvas.parentElement.querySelector(".chart-tooltip"),dot=canvas.parentElement.querySelector(".chart-hover-dot");if(tooltip)tooltip.classList.remove("show");if(dot)dot.classList.remove("show");});
    }
    function retentionCohortSeries(rows){
      var cohorts={};
      (rows||[]).forEach(function(row){if(!(Number(row.baseCount)>0))return;var group=cohorts[row.cohortMonth]||(cohorts[row.cohortMonth]={products:0,stages:{}});group.products++;
        for(var stage=1;stage<=12;stage++){var item=(row.stages||{})['T'+stage];if(!item||item.retentionRate==null||item.retainedCount==null)continue;var bucket=group.stages[stage]||(group.stages[stage]={base:0,retained:0,products:0});bucket.base+=Number(row.baseCount);bucket.retained+=Number(item.retainedCount);bucket.products++;}
      });
      return Object.keys(cohorts).sort().map(function(month){var cohort=cohorts[month];return {month:month,points:Array.from({length:12},function(_,index){var bucket=cohort.stages[index+1];return bucket?{stage:index+1,value:bucket.retained/bucket.base*100,base:bucket.base,retained:bucket.retained,products:bucket.products,totalProducts:cohort.products}:null;})};});
    }
    function retentionCohortChart(rows){
      var series=retentionCohortSeries(rows),colors=['#397ea8','#9871a6','#3a8a78','#bf8546','#c25f74','#6075b6','#8b9344','#a66e56','#548f9f','#9e6590','#6f8460','#897eae'];
      var max=Math.max(100,Math.ceil(Math.max.apply(null,[0].concat(series.flatMap(function(s){return s.points.filter(Boolean).map(function(p){return p.value;});})))/20)*20),left=58,right=978,top=18,bottom=258;
      function x(stage){return left+(right-left)*(stage-1)/11;}function y(value){return bottom-(bottom-top)*value/max;}
      var svg='<svg class="retention-cohort-chart" viewBox="0 0 1000 300" role="img" aria-label="各办理月份 T1 至 T12 留存率对比"><title>各办理月份留存率对比，缺失周期不连接</title>';
      for(var tick=0;tick<=5;tick++){var value=max*tick/5,py=y(value);svg+='<line x1="'+left+'" x2="'+right+'" y1="'+py+'" y2="'+py+'" class="retention-grid"/><text x="46" y="'+(py+4)+'" text-anchor="end">'+number(value,false)+'%</text>';}
      for(var t=1;t<=12;t++)svg+='<text x="'+x(t)+'" y="282" text-anchor="middle">T'+t+'</text>';
      series.forEach(function(s,index){var color=colors[index%colors.length],path='',connected=false;s.points.forEach(function(p){if(!p){connected=false;return;}path+=(connected?' L':' M')+x(p.stage)+' '+y(p.value);connected=true;});svg+='<path d="'+path+'" fill="none" stroke="'+color+'" stroke-width="2.5"/>';
        s.points.forEach(function(p){if(!p)return;var text=s.month+' · T'+p.stage+'：'+number(p.value,false)+'%（'+number(p.retained,false)+' / '+number(p.base,false)+' 笔；已导入 '+p.products+'/'+p.totalProducts+' 个产品）';svg+='<circle tabindex="0" cx="'+x(p.stage)+'" cy="'+y(p.value)+'" r="4" fill="'+color+'" stroke="var(--paper)" stroke-width="1.5"><title>'+escapeHtml(text)+'</title></circle>';});
      });
      return '<div class="retention-cohort-legend">'+series.map(function(s,i){return '<span><i style="background:'+colors[i%colors.length]+'"></i>'+escapeHtml(s.month)+(s.points.some(Boolean)?'':' · 待数据')+'</span>';}).join('')+'</div><div class="retention-cohort-scroll">'+svg+'</svg></div>';
    }
    function drawLine(canvas, rows) {
      canvas._themeRedraw=function(){drawLine(canvas,rows);};
      var c=setupCanvas(canvas),ctx=c.ctx,w=c.width,h=c.height;
      var chartText=uiColor("--muted","#64748b"),chartGrid=uiColor("--chart-grid","#e2e8f0"),chartAccent=uiColor("--chart-line","#58739d");
      var pad={l:62,r:20,t:22,b:40},values=rows.map(function(row){return Number(row.value)||0;}),sorted=values.slice().sort(function(a,b){return b-a;}),rawMax=sorted[0]||1,secondMax=sorted[1]||rawMax,isOutlier=sorted.length>2&&secondMax>0&&rawMax>secondMax*4,focusMode=isOutlier&&canvas.dataset.scaleMode==="focus",scale=niceChartScale(focusMode?secondMax*1.25:rawMax),max=scale.max;
      ctx.clearRect(0,0,w,h);ctx.font=(getComputedStyle(document.documentElement).getPropertyValue("--text-meta").trim()||"12px")+" "+getComputedStyle(document.body).fontFamily;ctx.fillStyle=chartText;ctx.strokeStyle=chartGrid;ctx.lineWidth=1;
      for(var i=0;i<=scale.ticks;i++){
        var y=pad.t+(h-pad.t-pad.b)*i/scale.ticks,tick=max-i*scale.step;
        ctx.save();ctx.setLineDash([4,5]);ctx.beginPath();ctx.moveTo(pad.l,y);ctx.lineTo(w-pad.r,y);ctx.stroke();ctx.restore();
        ctx.textAlign="right";ctx.fillText(integerNumberFormat.format(Math.round(tick)),pad.l-10,y+4);
      }
      ctx.textAlign="left";ctx.fillText("单位："+(canvas.dataset.unit||""),pad.l,12);
      function xAt(index){return pad.l+(w-pad.l-pad.r)*(index+.5)/Math.max(1,rows.length);}
      function yAt(value){return pad.t+(max-Math.min(value,max))/max*(h-pad.t-pad.b);}
      var points=rows.map(function(row,index){return {x:xAt(index),y:yAt(Number(row.value)||0),row:row};});
      var gradient=ctx.createLinearGradient(0,pad.t,0,h-pad.b);gradient.addColorStop(0,uiColor("--chart-fill","rgba(23,107,77,.15)"));gradient.addColorStop(1,uiColor("--chart-fill-clear","rgba(23,107,77,0)"));
      traceSmoothLine(ctx,points);if(points.length){ctx.lineTo(points[points.length-1].x,h-pad.b);ctx.lineTo(points[0].x,h-pad.b);ctx.closePath();ctx.fillStyle=gradient;ctx.fill();}
      traceSmoothLine(ctx,points);ctx.strokeStyle=chartAccent;ctx.lineWidth=2.5;ctx.lineJoin="round";ctx.lineCap="round";ctx.stroke();
      points.forEach(function(point){ctx.beginPath();ctx.arc(point.x,point.y,3.2,0,Math.PI*2);ctx.fillStyle=chartAccent;ctx.fill();ctx.lineWidth=1.5;ctx.strokeStyle="#fff";ctx.stroke();});
      var labelEvery=Math.max(1,Math.ceil(rows.length/7));
      points.forEach(function(point,index){
        ctx.strokeStyle=chartGrid;ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(point.x,h-pad.b);ctx.lineTo(point.x,h-pad.b+4);ctx.stroke();
        if(index===0||index===rows.length-1||index%labelEvery===0){ctx.fillStyle=chartText;ctx.textAlign=index===0?"left":index===rows.length-1?"right":"center";ctx.fillText(point.row.period,point.x,h-13);}
      });
      var oldPeak=canvas.parentElement.querySelector(".chart-peak-label");if(oldPeak)oldPeak.remove();
      if(isOutlier){
        var peakIndex=values.indexOf(rawMax),peak=points[peakIndex],peakLabel=document.createElement("div");peakLabel.className="chart-peak-label";peakLabel.textContent=(focusMode?"峰值已折叠 · ":"峰值 · ")+number(rawMax,false)+" "+(canvas.dataset.unit||"");peakLabel.style.left=Math.max(86,Math.min(w-86,peak.x))+"px";peakLabel.style.top=Math.max(23,peak.y+5)+"px";canvas.parentElement.appendChild(peakLabel);
      }
      ctx.textAlign="left";canvas._chartPoints=points;bindChartTooltip(canvas);
    }
    function drawComparisonLine(canvas,rows){
      canvas._themeRedraw=function(){drawComparisonLine(canvas,rows);};
      var c=setupCanvas(canvas),ctx=c.ctx,w=c.width,h=c.height;
      var chartText=uiColor("--muted","#64748b"),chartGrid=uiColor("--chart-grid","#e2e8f0"),primaryColor=uiColor("--chart-line","#58739d"),secondaryColor=uiColor("--warning","#d97706");
      var pad={l:62,r:62,t:27,b:40},primaryValues=rows.map(function(row){return Number(row.value)||0;}),secondaryValues=rows.map(function(row){return Number(row.secondaryValue)||0;});
      var sorted=primaryValues.slice().sort(function(a,b){return b-a;}),rawMax=sorted[0]||1,secondMax=sorted[1]||rawMax,isOutlier=sorted.length>2&&secondMax>0&&rawMax>secondMax*4,focusMode=isOutlier&&canvas.dataset.scaleMode==="focus";
      var primaryMax=niceChartScale(focusMode?secondMax*1.25:rawMax).max,secondaryMax=niceChartScale(Math.max.apply(null,secondaryValues.concat([1]))).max,divisions=5;
      ctx.clearRect(0,0,w,h);ctx.font=(getComputedStyle(document.documentElement).getPropertyValue("--text-meta").trim()||"12px")+" "+getComputedStyle(document.body).fontFamily;ctx.fillStyle=chartText;ctx.strokeStyle=chartGrid;ctx.lineWidth=1;
      for(var i=0;i<=divisions;i++){
        var y=pad.t+(h-pad.t-pad.b)*i/divisions,leftTick=primaryMax*(divisions-i)/divisions,rightTick=secondaryMax*(divisions-i)/divisions;
        ctx.save();ctx.setLineDash([4,5]);ctx.beginPath();ctx.moveTo(pad.l,y);ctx.lineTo(w-pad.r,y);ctx.stroke();ctx.restore();
        ctx.fillStyle=chartText;ctx.textAlign="right";ctx.fillText(number(Math.round(leftTick),false),pad.l-10,y+4);
        ctx.textAlign="left";ctx.fillText(number(Math.round(rightTick),false),w-pad.r+10,y+4);
      }
      ctx.fillStyle=primaryColor;ctx.textAlign="left";ctx.fillText("办理量（笔）",pad.l,13);
      ctx.fillStyle=secondaryColor;ctx.textAlign="right";ctx.fillText("退费笔数（笔）",w-pad.r,13);
      function xAt(index){return pad.l+(w-pad.l-pad.r)*(index+.5)/Math.max(1,rows.length);}
      function yAt(value,max){return pad.t+(max-Math.min(value,max))/max*(h-pad.t-pad.b);}
      var primaryPoints=rows.map(function(row,index){return {x:xAt(index),y:yAt(Number(row.value)||0,primaryMax),row:row};});
      var secondaryPoints=rows.map(function(row,index){return {x:xAt(index),y:yAt(Number(row.secondaryValue)||0,secondaryMax),row:row};});
      var gradient=ctx.createLinearGradient(0,pad.t,0,h-pad.b);gradient.addColorStop(0,uiColor("--chart-fill","rgba(23,107,77,.15)"));gradient.addColorStop(1,uiColor("--chart-fill-clear","rgba(23,107,77,0)"));
      traceSmoothLine(ctx,primaryPoints);if(primaryPoints.length){ctx.lineTo(primaryPoints[primaryPoints.length-1].x,h-pad.b);ctx.lineTo(primaryPoints[0].x,h-pad.b);ctx.closePath();ctx.fillStyle=gradient;ctx.fill();}
      [[primaryPoints,primaryColor],[secondaryPoints,secondaryColor]].forEach(function(series){
        traceSmoothLine(ctx,series[0]);ctx.strokeStyle=series[1];ctx.lineWidth=2.5;ctx.lineJoin="round";ctx.lineCap="round";ctx.stroke();
        series[0].forEach(function(point){ctx.beginPath();ctx.arc(point.x,point.y,3.1,0,Math.PI*2);ctx.fillStyle=series[1];ctx.fill();ctx.lineWidth=1.4;ctx.strokeStyle="#fff";ctx.stroke();});
      });
      var labelEvery=Math.max(1,Math.ceil(rows.length/7));
      primaryPoints.forEach(function(point,index){
        ctx.strokeStyle=chartGrid;ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(point.x,h-pad.b);ctx.lineTo(point.x,h-pad.b+4);ctx.stroke();
        if(index===0||index===rows.length-1||index%labelEvery===0){ctx.fillStyle=chartText;ctx.textAlign=index===0?"left":index===rows.length-1?"right":"center";ctx.fillText(point.row.period,point.x,h-13);}
      });
      var oldPeak=canvas.parentElement.querySelector(".chart-peak-label");if(oldPeak)oldPeak.remove();
      if(isOutlier){var peakIndex=primaryValues.indexOf(rawMax),peak=primaryPoints[peakIndex],peakLabel=document.createElement("div");peakLabel.className="chart-peak-label";peakLabel.textContent=(focusMode?"办理峰值已折叠 · ":"办理峰值 · ")+number(rawMax,false)+" 笔";peakLabel.style.left=Math.max(86,Math.min(w-86,peak.x))+"px";peakLabel.style.top=Math.max(23,peak.y+5)+"px";canvas.parentElement.appendChild(peakLabel);}
      ctx.textAlign="left";canvas._chartPoints=primaryPoints;bindChartTooltip(canvas);
    }
    function rightsComparisonRows(data){
      var counts={},refunds={};
      (data.rightsDailyFilterRows||[]).forEach(function(row){
        if(String(row.product||'').trim().startsWith('山西'))counts[row.period]=(counts[row.period]||0)+Number(row.count||0);
      });
      ((data.refunds||{}).cohortDailyRows||[]).forEach(function(row){
        if(String(row.product||'').trim().startsWith('山西'))refunds[row.period]=(refunds[row.period]||0)+Number(row.refundCount||0);
      });
      var previous=null;
      return (data.currentMonthDailyRows||[]).slice().sort(function(a,b){return a.period.localeCompare(b.period);}).map(function(row){
        var count=counts[row.period]||0,rate=previous>0?(count-previous)/previous:null;previous=count;
        return Object.assign({},row,{count:count,countPeriodRate:rate,refundCount:refunds[row.period]||0});
      });
    }
    function drawFixedDailyTrend(){
      var canvas=$("fixedDailyTrendChart"),data=state.fixedDashboards[state.fixedType];
      if(!canvas||!data)return;
      var metric=canvas.dataset.metric||"amount",rateKey=metric==="count"?"countPeriodRate":metric==="profit"?"profitPeriodRate":"amountPeriodRate",rows=(state.fixedType==="rights_product"?rightsComparisonRows(data):(data.currentMonthDailyRows||[])).map(function(row){
        return {period:String(Number(row.period.slice(8,10)))+"日",fullPeriod:row.period,value:Number(row[metric])||0,rate:row[rateKey],secondaryValue:state.fixedType==="rights_product"?(Number(row.refundCount)||0):undefined};
      });
      if(!rows.length)return;
      if(state.fixedType==="rights_product")drawComparisonLine(canvas,rows);else drawLine(canvas,rows);
    }
    function drawQinghaiYearAmountTrend(){
      var canvas=$("qinghaiYearAmountChart"),data=state.fixedDashboards.qinghai_topup;
      if(!canvas||!data)return;
      var rows=(data.monthlyRows||[]).slice().sort(function(a,b){return a.period.localeCompare(b.period);}).map(function(row){
        return {period:String(Number(row.period.slice(5,7)))+"月",fullPeriod:row.period,value:Number(row.amount)||0,rate:row.amountPeriodRate};
      });
      if(rows.length)drawLine(canvas,rows);
    }
    function dimensionLabel(row) {
      if (!state.dimensions.length) return "全部";
      return state.dimensions.map(function(name) { return row[name]; }).join(" / ");
    }
    function drawBars(canvas, rows) {
      canvas._themeRedraw=function(){drawBars(canvas,rows);};
      var c=setupCanvas(canvas), ctx=c.ctx, w=c.width, h=c.height; ctx.clearRect(0,0,w,h); ctx.font=(getComputedStyle(document.documentElement).getPropertyValue("--text-meta").trim()||"12px")+" "+getComputedStyle(document.body).fontFamily;
      var chartText=uiColor("--muted","#8ea4a0"),chartInk=uiColor("--ink","#e9f7f2"),chartAccent=uiColor("--chart-line","#58739d"),chartTrack=uiColor("--chart-track","rgba(56,217,162,.09)");
      if (!rows.length) { ctx.fillStyle=chartText; ctx.fillText("暂无分项数据",18,28); return; }
      var max=Math.max.apply(null,rows.map(function(row){return Math.abs(row.value);})) || 1;
      var gap=8, rowH=(h-24-gap*(rows.length-1))/rows.length;
      rows.forEach(function(row,index){ var y=12+index*(rowH+gap); var label=dimensionLabel(row); var barW=Math.max(2,(w-20)*Math.abs(row.value)/max); ctx.fillStyle=chartTrack; ctx.fillRect(0,y,w-2,rowH); ctx.fillStyle=chartAccent; ctx.fillRect(0,y,barW,rowH); ctx.fillStyle=barW>90?uiColor("--on-chart","#ffffff"):chartInk; ctx.textBaseline="middle"; ctx.fillText(label.length>16?label.slice(0,15)+"…":label,8,y+rowH/2); ctx.textAlign="right"; ctx.fillText(number(row.value,true),w-8,y+rowH/2); ctx.textAlign="left"; });
    }
    function renderTable(rows) {
      var query=$("tableSearch").value.trim().toLowerCase();
      var filtered=query?rows.filter(function(row){return JSON.stringify(row).toLowerCase().indexOf(query)>=0;}):rows;
      var columns=["period"].concat(state.dimensions).concat(["value","previousValue","momRate","yoyValue","yoyRate"]);
      var countMode=state.metric==="__row_count__";
      var labels={period:"期间",value:countMode?"本期笔数":"本期值",previousValue:countMode?"上期笔数":"上期值",momRate:"环比",yoyValue:countMode?"去年同期笔数":"去年同期",yoyRate:"同比"};
      var html="<thead><tr>"+columns.map(function(column){var numeric=["value","previousValue","momRate","yoyValue","yoyRate"].indexOf(column)>=0;return "<th class='"+(numeric?"num":"")+"'>"+(labels[column]||escapeHtml(column))+"</th>";}).join("")+"</tr></thead><tbody>";
      html+=filtered.map(function(row){return "<tr>"+columns.map(function(column){var numeric=["value","previousValue","momRate","yoyValue","yoyRate"].indexOf(column)>=0;var value=column==="momRate"||column==="yoyRate"?trend(row[column]):numeric?number(row[column],false):escapeHtml(row[column]===undefined?"—":String(row[column]));return "<td class='"+(numeric?"num":"")+"'>"+value+"</td>";}).join("")+"</tr>";}).join("");
      $("detailTable").innerHTML=html+"</tbody>";
    }
    function escapeHtml(text) { return String(text==null?'':text).replace(/[&<>"']/g,function(character){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character];}); }
    function exportCsv() {
      if (!state.result) return;
      var columns=["period"].concat(state.dimensions).concat(["value","previousValue","momRate","yoyValue","yoyRate"]);
      var countMode=state.metric==="__row_count__";
      var labels={period:"期间",value:countMode?"本期笔数":"本期值",previousValue:countMode?"上期笔数":"上期值",momRate:"环比增长率",yoyValue:countMode?"去年同期笔数":"去年同期值",yoyRate:"同比增长率"};
      function cell(value){if(value===null||value===undefined)return "";return '"'+String(value).replace(/"/g,'""')+'"';}
      var lines=[columns.map(function(column){return cell(labels[column]||column);}).join(",")];
      state.result.detail.forEach(function(row){lines.push(columns.map(function(column){return cell(row[column]);}).join(","));});
      var blob=new Blob(["\ufeff"+lines.join("\n")],{type:"text/csv;charset=utf-8"}); var url=URL.createObjectURL(blob); var a=document.createElement("a"); a.href=url; a.download=metricLabel(state.metric)+"_同比环比明细.csv"; a.click(); URL.revokeObjectURL(url);
    }

    function businessLabel(type) {
      return {topup_total:"话费总表（自动分配）",rights_product:"权益产品",rights_refund:"权益产品退费登记",rights_retention:"权益产品留存数据",micro_topup:"小额话费",qinghai_topup:"青海话费",manager_topup:"客户经理话费"}[type] || type;
    }
    function isTopupType(type){return type==="micro_topup"||type==="qinghai_topup";}
    function showsProfit(type){return type==="micro_topup";}
    function channelScopeNote(scope){var dimension=scope&&scope.dimensionLabel||"渠道",label=scope&&scope.scopeLabel||"固定渠道白名单";return scope&&scope.enabled?" · "+label+" "+scope.channelCount+" 个 · 范围外未纳入 "+number(scope.unlistedChannelRows||0,false)+" 行 · "+dimension+"为空未纳入 "+number(scope.missingChannelRows||0,false)+" 行（原始数据保留）":"";}
    function fixedPrimary(summary,type){return type==="rights_product"?summary.count:summary.amount;}
    function fixedPeriodRate(summary,type){return type==="rights_product"?summary.countPeriodRate:summary.amountPeriodRate;}
    function fixedYoyRate(summary,type){return type==="rights_product"?summary.countYoyRate:summary.amountYoyRate;}
    function localInsight(data,type){
      var countMode=type==="rights_product",unit=countMode?"笔":"元";
      var dailyValue=countMode?data.daily.count:data.daily.amount,monthlyValue=countMode?data.monthly.count:data.monthly.amount;
      var profitText=showsProfit(type)?" 当天利润 "+number(data.daily.profit,false)+" 元，当月累计利润 "+number(data.monthly.profit,false)+" 元。":"";
      var comparisonText=countMode?"":"当天环比 "+rate(fixedPeriodRate(data.daily,type))+"，同比 "+rate(fixedYoyRate(data.daily,type))+"。";
      return businessLabel(type)+"最新业务日为 "+data.daily.latestPeriod+"，当天累计 "+number(dailyValue,false)+" "+unit+"；"+data.monthly.latestPeriod+"月累计 "+number(monthlyValue,false)+" "+unit+"。"+profitText+comparisonText;
    }
    function businessAnalysisPeriod(label,summary,type){
      var countMode=type==="rights_product",value=countMode?summary.count:summary.amount,unit=countMode?"笔":"元";
      var detail=countMode?summary.latestPeriod:summary.latestPeriod+" · "+number(summary.count,false)+" 笔";
      return "<div class='business-analysis-period metric-box'><span>"+label+"</span><strong class='metric-number'>"+number(value,false)+" <span class='unit'>"+unit+"</span></strong><small class='metric-subtext'>"+escapeHtml(detail)+"</small></div>";
    }
    function businessAnalysisTag(label,value){
      if(value==null)return "<span class='analysis-tag muted'>"+label+" 暂无数据</span>";
      var cls=value>0?"up":value<0?"down":"muted",arrow=value>0?" ↑":value<0?" ↓":"";
      return "<span class='analysis-tag "+cls+"'>"+label+" "+percent(value)+arrow+"</span>";
    }
    function businessAnalysisTags(data,type){
      return "<div class='analysis-tags'>"+
        businessAnalysisTag("日环比",fixedPeriodRate(data.daily,type))+
        businessAnalysisTag("日同比",fixedYoyRate(data.daily,type))+
        businessAnalysisTag("月环比",fixedPeriodRate(data.monthly,type))+
        businessAnalysisTag("月同比",fixedYoyRate(data.monthly,type))+
        businessAnalysisTag("年同比",fixedYoyRate(data.yearly,type))+"</div>";
    }
    function businessProfitBanner(data){
      if(!data||!showsProfit(data.businessType))return "";
      return "<div class='profit-banner' aria-label='小额话费利润'><div class='profit-item'><span>当日利润</span><strong>"+number(data.daily.profit,false)+" 元</strong></div><div class='profit-item'><span>当月利润</span><strong>"+number(data.monthly.profit,false)+" 元</strong></div><div class='profit-item'><span>当年利润</span><strong>"+number(data.yearly.profit,false)+" 元</strong></div></div>";
    }
    function renderBusinessAnalysis(){
      var dashboards=state.businessAnalysisDashboards||{},types=["rights_product","micro_topup","qinghai_topup","manager_topup"],loaded=0;
      $("businessAnalysisBody").innerHTML=types.map(function(type){
        var data=dashboards[type];
        if(!data)return "<article class='card business-analysis-card'><div class='business-analysis-title'><h3>"+businessLabel(type)+"</h3><span>暂无数据</span></div><p class='business-analysis-copy'>尚未导入该业务的数据，导入后将自动生成日、月、年分析。</p></article>";
        loaded+=1;
        return "<article class='card business-analysis-card'><div class='business-analysis-title'><h3>"+businessLabel(type)+"</h3><span>自动分析</span></div><div class='business-analysis-periods'>"+businessAnalysisPeriod("最新业务日",data.daily,type)+businessAnalysisPeriod("当月累计",data.monthly,type)+businessAnalysisPeriod("当年累计",data.yearly,type)+"</div>"+businessAnalysisTags(data,type)+businessProfitBanner(data)+"<p class=\'kpi-note\'>"+escapeHtml(data.completenessNote||"")+" </p>"+"</article>";
      }).join("");
      $("businessAnalysisMeta").textContent="已自动分析 "+loaded+" 类业务 · 月度与年度同比均按最新业务日同进度计算 · 数据来自本地累计数据库";
      $("businessAnalysisBody").setAttribute("aria-busy","false");
    }
    var homeOverviewRequest=0;
    async function refreshHomeOverview(){
      var root=$('homeOverviewBody'),request=++homeOverviewRequest;
      root.setAttribute('aria-busy','true');
      root.innerHTML="<article class='card empty'>正在读取当月业务概况…</article>";
      try{
        var result=await api('/api/business-analysis');
        if(request!==homeOverviewRequest)return;
        var dashboards=result.dashboards||{};
        root.innerHTML=['rights_product','qinghai_topup','micro_topup','manager_topup'].map(function(type){
          var data=dashboards[type],monthly=data&&data.monthly;
          var icons={rights_product:'rights',qinghai_topup:'qinghai',micro_topup:'micro',manager_topup:'manager'};
          function icon(name){return "<svg class='ui-icon' aria-hidden='true'><use href='/icons.svg#"+'icon-'+name+"'/></svg>";}
          var title="<span class='home-business-title'><span class='home-business-icon'>"+icon(icons[type])+"</span><span class='home-card-title'>"+businessLabel(type)+"</span></span>";
          if(!monthly)return "<button class='card home-business-card home-business-empty' data-home-business='"+type+"'>"+title+"<strong>尚未导入数据</strong><span>上传后自动展示当月概况</span></button>";
          var count=type==='rights_product',unit=count?'笔':'元',value=count?monthly.count:monthly.amount,daily=data.daily||{},yearly=data.yearly||{};
          function metric(label,value,unit){return "<span class='home-detail-metric'><span>"+label+"</span><strong>"+(value==null?'—':number(value,false))+" <small>"+unit+"</small></strong></span>";}
          var metrics=metric(count?'最新日办理':'最新日充值',count?daily.count:daily.amount,unit)+metric(count?'年度办理':'当月充值笔数',count?yearly.count:monthly.count,'笔');
          if(!count)metrics+=metric('年度充值金额',yearly.amount,'元')+metric('年度充值笔数',yearly.count,'笔');
          if(showsProfit(type))metrics+=metric('当月利润',monthly.profit,'元')+metric('年度利润',yearly.profit,'元');
          var comparison="<span class='home-comparison'>"+businessAnalysisTag('月环比',fixedPeriodRate(monthly,type))+businessAnalysisTag('月同比',fixedYoyRate(monthly,type))+"</span>";
          return "<button class='card home-business-card' data-home-business='"+type+"'><span class='home-card-top'>"+title+"<span class='home-detail-link'>查看详情 "+icon('arrow-right')+"</span></span><span class='home-card-period'>"+icon('calendar')+escapeHtml(monthly.latestPeriod||'—')+" · 月度累计</span><span class='home-metric-label'>"+(count?'当月办理量':'当月充值金额')+"</span><strong class='home-metric-number'>"+number(value,false)+" <small>"+unit+"</small></strong>"+comparison+"<span class='home-detail-grid'>"+metrics+"</span><span class='home-card-footer'>"+icon('refresh')+"最新业务日 "+escapeHtml(daily.latestPeriod||'—')+"<span>同比、环比按同进度比较</span></span></button>";
        }).join('');
      }catch(error){if(request===homeOverviewRequest)root.innerHTML="<article class='card empty' role='alert'>概况加载失败，请点击首页重试。</article>";}
      finally{if(request===homeOverviewRequest)root.setAttribute('aria-busy','false');}
    }
    async function refreshBusinessAnalysis(){
      var body=$("businessAnalysisBody");
      body.setAttribute("aria-busy","true");
      body.innerHTML="<article class='card empty' role='status'><p>正在自动分析四类业务的日、月、年数据…</p></article>";
      $("businessAnalysisMeta").textContent="正在读取最新业务数据…";
      try{
        var result=await api("/api/business-analysis");
        state.businessAnalysisDashboards=result.dashboards||{};
        renderBusinessAnalysis();
      }catch(error){
        body.setAttribute("aria-busy","false");
        body.innerHTML="<article class='card empty' role='alert'><p>数据分析加载失败，请重新点击“数据分析”。</p></article>";
        $("businessAnalysisMeta").textContent="读取失败："+error.message;
        toast("自动分析失败："+error.message,true);
      }
    }
    var fixedDashboardRequest=0;
    function syncGlobalYearFilter(data){
      var select=$("globalYearFilter");
      if(!select)return;
      var years=data?(data.availableYears||[data.displayYear]).slice().sort(function(a,b){return Number(b)-Number(a);}):[];
      select.innerHTML=years.length?years.map(function(year){return "<option value='"+escapeHtml(String(year))+"'>"+escapeHtml(String(year))+" 年</option>";}).join(""):"<option value=''>暂无数据</option>";
      select.disabled=!years.length;
      if(years.length)select.value=String(state.fixedYear||data.displayYear||years[0]);
    }
    async function refreshActiveData(){
      var button=$("globalRefreshBtn"),active=document.querySelector(".nav-btn.active[data-view]"),view=active?active.dataset.view:"analysis";
      button.disabled=true;button.classList.add("is-loading");$('refreshActionLabel').textContent="刷新中…";
      try{
        invalidateFixedDashboardCache();
        if(view==="home")await refreshHomeOverview();
        else if(view==="business")await refreshBusinessAnalysis();
        else if(view==="history")await Promise.all([refreshDatasets(),refreshHistory()]);
        else await refreshFixedDashboards();
        toast("数据已刷新");
      }catch(error){toast("刷新失败："+error.message,true);}
      finally{button.disabled=false;button.classList.remove("is-loading");$('refreshActionLabel').textContent="刷新数据";}
    }
    async function exportDashboardSummary(){
      var button=$("globalExportBtn");
      var data=state.fixedDashboards[state.fixedType];
      if(!data){toast("当前没有可导出的看板数据",true);return;}
      button.disabled=true;button.classList.add("is-loading");$('exportActionLabel').textContent="导出中…";
      try{
        await new Promise(function(resolve){requestAnimationFrame(resolve);});
        if(data.businessType==="micro_topup"||data.businessType==="manager_topup"){
          var exportYear=String(state.fixedYear||data.displayYear||data.distributorYear||"");
          var response=await fetch("/api/export-summary?businessType="+encodeURIComponent(data.businessType)+"&year="+encodeURIComponent(exportYear),{headers:{"X-Dashboard-Request":"1"}});
          if(!response.ok){var failure=await response.json().catch(function(){return {};});throw new Error(failure.error||"Excel 导出失败");}
          var workbook=await response.blob();
          await window.platformDownloadBlob(workbook,(data.businessType==="micro_topup"?"小额话费_月度渠道摘要_":"客户经理话费_月度摘要_")+exportYear+".xlsx");toast("月度 Excel 摘要已交给浏览器下载");return;
        }
        function csvCell(value){return '"'+String(value==null?"":value).replace(/"/g,'""')+'"';}
        var rows=[["业务","统计范围","期间","办理笔数","金额","利润","环比","同比"]];
        [["最新业务日",data.daily],["当月累计",data.monthly],["当年累计",data.yearly]].forEach(function(item){
          var summary=item[1],periodRate=data.businessType==="rights_product"?summary.countPeriodRate:summary.amountPeriodRate,yoyRate=data.businessType==="rights_product"?summary.countYoyRate:summary.amountYoyRate;
          rows.push([businessLabel(data.businessType),item[0],summary.latestPeriod,summary.count,summary.amount,summary.profit,periodRate==null?"":percent(periodRate),yoyRate==null?"":percent(yoyRate)]);
        });
        var blob=new Blob(["\ufeff"+rows.map(function(row){return row.map(csvCell).join(",");}).join("\n")],{type:"text/csv;charset=utf-8"});
        await window.platformDownloadBlob(blob,businessLabel(data.businessType)+"_看板摘要_"+data.daily.latestPeriod+".csv");toast("摘要已交给浏览器下载");
      }catch(error){toast("导出失败："+error.message,true);}
      finally{button.disabled=false;button.classList.remove("is-loading");$('exportActionLabel').textContent="导出摘要";}
    }
    async function refreshFixedDashboards(){
      var requestId=++fixedDashboardRequest,type=state.fixedType,year=state.fixedYear,month=state.fixedMonth;
      state.fixedDashboardCache=state.fixedDashboardCache||{};
      var cacheKey=type+"|"+(year||"latest")+"|"+(month||""),cached=state.fixedDashboardCache[cacheKey];
      document.querySelectorAll(".category-btn").forEach(function(button){button.classList.toggle("active",button.dataset.fixedType===type);});
      if(cached){
        state.fixedDashboards=cached.dashboards||{};
        renderFixedDashboard();
        $("fixedDashboardBody").setAttribute("aria-busy","false");
        return;
      }
      $("fixedYearFilter").disabled=true;
      $("fixedDashboardBody").hidden=false;
      $("fixedDashboardBody").setAttribute("aria-busy","true");
      $("fixedDashboardBody").innerHTML="<article class='card empty' role='status'><p>正在加载"+businessLabel(type)+"数据…</p></article>";
      try{
        var path="/api/fixed-dashboards?businessType="+encodeURIComponent(type)+(year?"&year="+encodeURIComponent(year):"")+(month?"&month="+encodeURIComponent(month):"");
        var data=await api(path);
        if(requestId!==fixedDashboardRequest)return;
        state.fixedDashboardCache[cacheKey]=data;
        var dashboard=data.dashboards&&data.dashboards[type];
        if(dashboard&&dashboard.displayYear)state.fixedDashboardCache[type+"|"+dashboard.displayYear+"|"+(month||"")]=data;
        state.fixedDashboards=data.dashboards||{};
        if(localStorage.getItem("dashboardSidebarCollapsed")===null&&Object.keys(state.fixedDashboards).length){setSidebarCollapsed(true,false);}
        renderFixedDashboard();
        // Calculate other businesses on demand instead of competing with this upload.
      }catch(error){
        if(requestId!==fixedDashboardRequest)return;
        state.fixedDashboards={};
        syncGlobalYearFilter(null);
        $("fixedDashboardBody").innerHTML="<article class='card empty' role='alert'><p>看板加载失败，请点击当前业务标签重试。</p></article>";
        toast("刷新固定看板失败："+error.message,true);
      }finally{if(requestId===fixedDashboardRequest)$("fixedDashboardBody").setAttribute("aria-busy","false");}
    }
    function rightsCohortSelection(data,mode){
      var all=(data.cohortOverview||{}).rows||[];
      if(mode==='refund')all=all.filter(function(row){return row.product.startsWith('山西');});
      var months=Array.from(new Set(all.map(function(row){return row.cohortMonth;}))).sort().reverse();
      if(months.indexOf(state.rightsCohortMonth)<0)state.rightsCohortMonth=months[0]||"";
      var monthRows=all.filter(function(row){return row.cohortMonth===state.rightsCohortMonth;});
      monthRows.sort(function(a,b){return (b.bookingCount-a.bookingCount)||a.product.localeCompare(b.product,"zh-CN");});
      return {months:months,rows:monthRows};
    }
    function notifyWorkspace(){
      if(typeof window!=="undefined"&&window.platformWorkspace){
        var data=state.fixedDashboards[state.fixedType];
        window.platformWorkspace.sync({view:document.body.dataset.view,type:state.fixedType,year:state.fixedYear,section:state.fixedSection,sections:fixedSectionItems(state.fixedType),ready:!!data,period:data&&data.currentMonthDailyPeriod||data&&data.monthly&&data.monthly.latestPeriod||""});
      }
    }
    function fixedSectionItems(type){
      var items=[{value:"overview",label:"本月概览"},{value:"month",label:"整月明细"},{value:"year",label:"全年趋势"}];
      if(type==="rights_product")items=items.concat([{value:"refund",label:"退费情况"},{value:"retention",label:"次月留存"}]);
      if(type==="micro_topup")items.push({value:"profit",label:"利润分析"});
      return items;
    }
    function renderFixedSubnav(data){
      var nav=$("fixedSubnavItems"),items=fixedSectionItems(state.fixedType);
      if(!items.some(function(item){return item.value===state.fixedSection;}))state.fixedSection="overview";
      var period=data&&data.currentMonthDailyPeriod||data&&data.monthly&&data.monthly.latestPeriod||"暂无数据";
      nav.innerHTML=items.map(function(item){return "<button class='fixed-subnav-btn "+(item.value===state.fixedSection?"active":"")+"' data-fixed-section='"+item.value+"'>"+item.label+"</button>";}).join("");
      $("fixedSubnavPeriod").textContent=period;
      if(new URLSearchParams(location.search).get('next')==='1'&&data){
        var picker=$('embeddedMonthFilter');
        if(!picker){var label=document.createElement('label');label.className='year-filter';var caption=document.createElement('span');caption.textContent='统计月份';label.appendChild(caption);picker=document.createElement('select');picker.id='embeddedMonthFilter';picker.setAttribute('aria-label','统计月份');label.appendChild(picker);$('fixedSubnavPeriod').parentElement.hidden=true;$('fixedSubnavPeriod').parentElement.after(label);picker.addEventListener('change',async function(){state.fixedMonth=this.value;state.rightsCohortMonth=this.value;await refreshFixedDashboards();});}
        picker.innerHTML=(data.availableMonths||[]).map(function(m){return '<option value="'+m+'"'+(m===period?' selected':'')+'>'+m+'</option>';}).join('');
      }
      var label=$("workspaceSectionLabel");if(label)label.textContent=(items.find(function(item){return item.value===state.fixedSection;})||items[0]).label;
      notifyWorkspace();
    }
    function rightsCohortOverview(data,mode){
      var selection=rightsCohortSelection(data,mode),rows=selection.rows;
      if(!rows.length)return "<article class='card quality'>"+(mode==='refund'?'暂无山西产品原办理数据，请先导入山西产品办理明细。':'暂无可匹配的产品月度办理数据')+"</article>";
      function options(values,selected){return values.map(function(value){return "<option value='"+escapeHtml(value)+"' "+(value===selected?"selected":"")+">"+escapeHtml(value)+"</option>";}).join("");}
      var observed=rows[0].retentionMonth,asOf=rows.map(function(row){return row.refundAsOf||"";}).sort().pop();
      var controls="<div class='retention-controls'><div class='field'><label for='rightsCohortMonth'>办理月份</label><select id='rightsCohortMonth'>"+options(selection.months,state.rightsCohortMonth)+"</select></div></div>";
      function retentionValue(row,key){return row[key]==null?"<span class='empty-value' title='尚未导入该周期数据'>—</span>":key==="retentionRate"?plainPercent(row[key]):number(row[key],false)+" 笔";}
      function refundValue(row,key){
        if(!row.product.startsWith("山西"))return "<span class='kpi-note'>不适用</span>";
        if(row[key]==null)return key==="refundRate"&&row.refundCount!=null?"待核对":"待导入";
        return key==="refundRate"?plainPercent(row[key]):number(row[key],false)+(key==="refundCount"?" 笔":"");
      }
      var refundMode=mode==="refund";
      var heading=refundMode?"山西产品退费情况":"全部产品次月留存";
      var note=refundMode?"原办理量固定为分母 · M1 为办理当月，M2 为次月 · 展开查看渠道及分月明细":"全部产品直接展示 · 暂无数据以 — 标示";
      var displayRows=refundMode?rows.filter(function(row){return row.product.startsWith("山西");}):rows;
      function refundRegistrationInfo(item){return item.refundPhoneCount==null?"":"<small class='muted'>涉及 "+number(item.refundPhoneCount,false)+" 个号码 · 追加登记 "+number(item.supplementRegistrationCount||0,false)+" 笔</small>";}
      function stageIssues(stage){return (stage.issues||[]).map(function(issue){return "<span class='warning-badge'>⚠ "+escapeHtml(issue)+"</span>";}).join("");}
      function stageDetail(row,index){
        var stages=row.refundStages||[],detailId="refundStageDetail"+index;
        var body=stages.map(function(stage){var pending=stage.status==="not_due";return "<tr><td><strong>"+stage.stage+"</strong></td><td>"+escapeHtml(stage.refundMonth)+"</td><td class='num'>"+(pending?"—":number(stage.refundCount,false)+" 笔"+refundRegistrationInfo(stage))+"</td><td class='num'>"+(pending?"—":plainPercent(stage.refundRate||0))+"</td><td class='num'>"+(pending?"—":number(stage.refundAmount||0,false)+" 元")+"</td><td class='num'>"+(pending?"—":plainPercent(stage.cumulativeRefundRate||0))+"</td><td>"+(pending?"<span class='stage-status pending'>未到期</span>":stage.issues&&stage.issues.length?stageIssues(stage):"<span class='stage-status'>已统计</span>")+"</td></tr>";}).join("");
        var channels=row.refundChannels||[],channelPending=row.refundCount==null;
        var channelBody=channels.length?channels.map(function(channel){var issueText=(channel.issues||[]).join("；"),status=issueText?"<span class='warning-badge' title='"+escapeHtml(issueText)+"'>⚠ 待核对</span>":channelPending?"<span class='stage-status pending'>未到期</span>":"<span class='stage-status'>已统计</span>";return "<tr><td>"+escapeHtml(channel.channel||"未填写渠道")+"</td><td class='num'>"+number(channel.bookingCount||0,false)+" 笔</td><td class='num'>"+(channelPending?"—":number(channel.refundCount||0,false)+" 笔"+refundRegistrationInfo(channel))+"</td><td class='num'>"+(channelPending?"—":channel.refundRate==null?"待核对":plainPercent(channel.refundRate))+"</td><td class='num'>"+(channelPending?"—":number(channel.refundAmount||0,false)+" 元")+"</td><td>"+status+"</td></tr>";}).join(""):"<tr><td colspan='6' class='quality'>原办理数据中暂无可匹配的渠道信息</td></tr>";
        var channelTable="<section class='refund-detail-section'><div class='refund-detail-heading'><strong>各渠道退费明细</strong><span>办理量按手机号去重；退费率按登记笔数计算。号码数单列，追加登记仍全部计入</span></div><div class='table-scroll'><table class='refund-channel-table'><thead><tr><th>渠道名称</th><th class='num'>原办理量</th><th class='num'>累计退费笔数</th><th class='num'>累计退费率</th><th class='num'>累计退费金额</th><th>状态</th></tr></thead><tbody>"+channelBody+"</tbody></table></div></section>";
        var stageTable="<section class='refund-detail-section'><div class='refund-detail-heading'><strong>M1–M12 分月退费明细</strong><span>M1＝办理当月，M2＝办理次月，各月均除以原办理量</span></div><div class='table-scroll'><table><thead><tr><th>月龄</th><th>退费月份</th><th class='num'>当月退费笔数</th><th class='num'>当月退费率</th><th class='num'>当月退费金额</th><th class='num'>累计退费率</th><th>状态</th></tr></thead><tbody>"+body+"</tbody></table></div></section>";
        return "<tr class='refund-detail-row' id='"+detailId+"' "+(state.refundExpandedRows[detailId]?"":"hidden")+"><td colspan='5'><div class='refund-stage-panel'>"+channelTable+stageTable+"</div></td></tr>";
      }
      function refundHeatmap(refundRows){
        var headers=Array.from({length:12},function(_,index){var caption=index===0?"<small>办理当月</small>":index===1?"<small>次月</small>":"";return "<th>M"+(index+1)+caption+"</th>";}).join("");
        var heatRows=refundRows.map(function(row){return "<tr><td>"+escapeHtml(String(row.product||"").trim()||"未知产品")+"</td>"+(row.refundStages||[]).map(function(stage){if(stage.status==="not_due")return "<td class='refund-heat-cell pending'><strong>未到期</strong><small>"+escapeHtml(stage.refundMonth)+"</small></td>";var intensity=Math.min(.32,.04+(stage.refundRate||0)*2.4),issueText=(stage.issues||[]).join("；");return "<td class='refund-heat-cell' style='--heat:"+intensity.toFixed(3)+"'><strong>"+plainPercent(stage.refundRate||0)+"</strong><small>"+escapeHtml(stage.refundMonth)+" · "+number(stage.refundAmount||0,false)+" 元</small>"+(issueText?"<span class='heat-warning' title='"+escapeHtml(issueText)+"' aria-label='"+escapeHtml(issueText)+"'>!</span>":"")+"</td>";}).join("")+"</tr>";}).join("");
        return "<section class='refund-heatmap'><div class='refund-heatmap-head'><strong>M1–M12 退费热力矩阵</strong><span>M1 为办理当月；每格退费率均使用该产品原办理量作为固定分母；未到期不等同于零退费</span></div><div class='table-scroll'><table><thead><tr><th>产品名称</th>"+headers+"</tr></thead><tbody>"+heatRows+"</tbody></table></div></section>";
      }
      var table;
      if(refundMode){
        var refundBody=displayRows.map(function(row,index){var detailId="refundStageDetail"+index,expanded=!!state.refundExpandedRows[detailId],amountText=row.refundAmount==null?"待导入":number(row.refundAmount,false)+" 元";return "<tr><td><button class='refund-row-toggle' type='button' data-refund-row='"+detailId+"' aria-controls='"+detailId+"' aria-expanded='"+expanded+"'>"+escapeHtml(String(row.product||"").trim()||"未知产品")+"</button></td><td>"+escapeHtml(row.cohortMonth)+"</td><td class='num'>"+number(row.bookingCount,false)+" 笔</td><td class='num'>"+refundValue(row,"refundRate")+"</td><td class='num'>"+amountText+"</td></tr>"+stageDetail(row,index);}).join("");
        table="<div class='table-scroll'><table class='cohort-table'><thead><tr><th>产品名称</th><th>办理月份</th><th class='num'>原办理量</th><th class='num'>累计退费率</th><th class='num'>累计退费金额</th></tr></thead><tbody>"+refundBody+"</tbody></table></div>"+refundHeatmap(displayRows);
      }else{
        table="<div class='table-scroll'><table class='cohort-table'><thead><tr><th>分省产品</th><th class='num'>"+escapeHtml(state.rightsCohortMonth)+" 办理量</th><th class='num'>"+escapeHtml(observed)+" 次月留存量</th><th class='num'>次月留存率</th></tr></thead><tbody>"+displayRows.map(function(row){return "<tr><td>"+escapeHtml(String(row.product||"").trim()||"未知产品")+"</td><td class='num'>"+number(row.bookingCount,false)+" 笔</td><td class='num'>"+retentionValue(row,"retainedCount")+"</td><td class='num'>"+retentionValue(row,"retentionRate")+"</td></tr>";}).join("")+"</tbody></table></div>";
      }
      var issues=rows.filter(function(row){return row.issues.length;}).map(function(row){return "<span class='warning-badge'>⚠ "+escapeHtml(String(row.product||"").trim()||"未知产品")+"："+escapeHtml(row.issues.join("；"))+"</span>";}).join("");
      var definition=String(refundMode?(data.cohortOverview.definition||""):((data.retention||{}).definition||""));
      var infoButton=!refundMode&&definition?"<button class='info-tip' type='button' aria-label='查看留存计算说明' data-tooltip='"+escapeHtml(definition)+"'>i</button>":"";
      var definitionFooter=refundMode?"<div class='cohort-definition'>"+escapeHtml(definition)+(asOf?"<br>山西退费最新登记日："+escapeHtml(asOf):"")+"</div>":"";
      return "<article class='card table-card report-section "+(refundMode?"":"retention-card")+"'><div class='table-toolbar'><div><h3>"+heading+infoButton+"</h3><span class='kpi-note'>"+note+"</span></div>"+controls+"</div>"+table+(issues?"<div class='cohort-issues'>"+issues+"</div>":"")+definitionFooter+"</article>";
    }
    var fixedPartialView=null;
    function renderFixedDashboard(){
      fixedPartialView=null;
      document.querySelectorAll(".category-btn").forEach(function(button){button.classList.toggle("active",button.dataset.fixedType===state.fixedType);});
      $("mobileBusinessSelect").value=state.fixedType;
      var data=state.fixedDashboards[state.fixedType], body=$("fixedDashboardBody");
      if(!data){
        renderFixedSubnav(null);
        syncGlobalYearFilter(null);
        $("fixedYearFilter").innerHTML="<option>暂无年份</option>";$("fixedYearFilter").disabled=true;
        body.innerHTML="<article class='card empty'><div class='empty-mark'><svg class='ui-icon' aria-hidden='true' focusable='false'><use href='/icons.svg#icon-upload'/></svg></div><h2>尚未导入"+businessLabel(state.fixedType)+"数据</h2><p>上传包含对应固定表头的 Excel 或 CSV 后，这个看板会自动生成并保留历史数据。</p></article>";
        return;
      }
      state.fixedYear=String(data.displayYear||data.daily.latestPeriod.slice(0,4));
      syncGlobalYearFilter(data);
      renderFixedSubnav(data);
      var yearSelect=$("fixedYearFilter"),availableYears=(data.availableYears||[state.fixedYear]).slice().sort(function(a,b){return Number(b)-Number(a);});
      yearSelect.innerHTML="";
      availableYears.forEach(function(year){var option=document.createElement("option");option.value=String(year);option.textContent=year+" 年";option.selected=String(year)===state.fixedYear;yearSelect.appendChild(option);});
      yearSelect.disabled=availableYears.length<2;
      var type=data.businessType,daily=data.daily,monthly=data.monthly,isCount=type==="rights_product";
      $("fixedYearFilter").closest(".year-filter").style.display="grid";
      function allPivotMonths(){return Array.from({length:12},function(_,index){return String(index+1).padStart(2,"0");});}
      function selectedPivotMonths(){
        var all=allPivotMonths();
        if(state.monthlyMonthRange===12)return all;
        var latestMonth=Number((monthly.latestPeriod||daily.latestPeriod).slice(5,7));
        return all.slice(Math.max(0,latestMonth-state.monthlyMonthRange),latestMonth);
      }
      function segmentedControl(items,activeValue,dataAttribute,ariaLabel){
        return "<div class='range-switch' aria-label='"+escapeHtml(ariaLabel)+"'>"+items.map(function(item){return "<button class='range-btn "+(String(activeValue)===String(item.value)?"active":"")+"' data-"+dataAttribute+"='"+escapeHtml(String(item.value))+"'>"+escapeHtml(item.label)+"</button>";}).join("")+"</div>";
      }
      function monthRangeControl(){return segmentedControl([{value:3,label:"近3个月"},{value:6,label:"近6个月"},{value:12,label:"整年"}],state.monthlyMonthRange,"monthly-range","月度数据范围");}
      function monthTableControls(){return "<div class='month-table-controls'>"+monthRangeControl()+(isCount?"":segmentedControl([{value:"compact",label:"精简"},{value:"full",label:"完整信息"}],state.monthlyCellMode,"monthly-cell-mode","单元格显示内容"))+"</div>";}
      function monthPivotClass(){return "month-pivot range-"+state.monthlyMonthRange;}
      function monthRangeNote(){return state.monthlyMonthRange===12?"年度累计":"近"+state.monthlyMonthRange+"个月累计";}
      function trendTag(label,value){var cls=value>0?"up":value<0?"down":"flat",arrow=value>0?"↑":value<0?"↓":"→";return "<span class='kpi-trend-tag "+cls+"'>"+label+" "+(value==null?"—":arrow+" "+percent(value))+"</span>";}
      function card(label,value,note,trends,valueTone){
        var cls=valueTone>0?" positive":valueTone<0?" negative":"",trendHtml=(trends||[]).length?"<div class='kpi-trends'>"+trends.map(function(item){return trendTag(item.label,item.value);}).join("")+"</div>":"";
        return "<article class='card kpi'><div class='kpi-label'>"+label+"</div><div class='kpi-value"+cls+"'>"+value+"</div>"+trendHtml+"<div class='kpi-note'>"+note+"</div></article>";
      }
      function periodKpiStrip(summary,label){
        var items=[];
        if(isCount)items.push({label:label+"总办理量",value:number(summary.count,false)+" 笔"});
        else{items.push({label:label+"总充值额",value:number(summary.amount,false)+" 元"});items.push({label:label+"办理笔数",value:number(summary.count,false)+" 笔"});if(showsProfit(type))items.push({label:label+"累计利润",value:number(summary.profit,false)+" 元"});}
        items.push({label:label+"环比",value:rate(fixedPeriodRate(summary,type)),trend:true});items.push({label:label+"同比",value:rate(fixedYoyRate(summary,type)),trend:true});
        return "<div class='table-kpi-strip' aria-label='"+label+"核心指标'>"+items.map(function(item){var tone=item.value.indexOf("↑")===0?"up":item.value.indexOf("↓")===0?"down":"flat";return "<div class='table-kpi-item'><span>"+item.label+"</span><strong"+(item.trend?" class='trend "+tone+"'":"")+">"+item.value+"</strong></div>";}).join("")+"</div>";
      }
      function rightsProductCards(){
        var rows=data.rightsProductKpis||[];
        if(!rows.length)return card("产品办理量","—",daily.latestPeriod+" · 暂无产品明细");
        return rows.map(function(row){
          return "<article class='card kpi product-kpi'><div class='kpi-label' title=\""+escapeHtml(row.product)+"\">"+escapeHtml(row.product)+"</div><div class='product-kpi-values'><div class='product-kpi-metric'><span>当天办理</span><strong>"+number(row.dailyCount,false)+" 笔</strong></div><div class='product-kpi-metric'><span>当月办理</span><strong>"+number(row.monthlyCount,false)+" 笔</strong></div></div><div class='kpi-note'>统计截止："+escapeHtml(daily.latestPeriod)+" · "+escapeHtml(monthly.latestPeriod)+" 累计</div></article>";
        }).join("");
      }
      var metricName=isCount?"产品笔数":"充值金额";
      var cards="";
      if(isCount){
        cards=rightsProductCards();
      }else{
        cards+=card(isTopupType(type)?"最新业务日充值金额":"最新业务日"+metricName,number(fixedPrimary(daily,type),false)+" 元",daily.latestPeriod+" · "+number(daily.count,false)+" 笔",[{label:"环比",value:fixedPeriodRate(daily,type)},{label:"同比",value:fixedYoyRate(daily,type)}]);
        cards+=card("当月累计"+metricName,number(fixedPrimary(monthly,type),false)+" 元",monthly.latestPeriod+" · "+number(monthly.count,false)+" 笔",[{label:"环比",value:fixedPeriodRate(monthly,type)},{label:"同比",value:fixedYoyRate(monthly,type)}]);
        if(showsProfit(type)){
          cards+=card("最新业务日利润",number(daily.profit,false)+" 元",daily.latestPeriod+" · 有效利润汇总",[{label:"环比",value:daily.profitPeriodRate},{label:"同比",value:daily.profitYoyRate}],daily.profit);
          cards+=card("当月累计利润",number(monthly.profit,false)+" 元",monthly.latestPeriod+" · 有效利润汇总",[{label:"环比",value:monthly.profitPeriodRate},{label:"同比",value:monthly.profitYoyRate}],monthly.profit);
        }else{
          cards+=card("最新业务日办理笔数",number(daily.count,false)+" 笔",daily.latestPeriod+" · 全部有效记录",[{label:"环比",value:daily.countPeriodRate},{label:"同比",value:daily.countYoyRate}]);
          cards+=card("当月累计办理笔数",number(monthly.count,false)+" 笔",monthly.latestPeriod+" · 截至最新业务日",[{label:"环比",value:monthly.countPeriodRate},{label:"同比",value:monthly.countYoyRate}]);
        }
      }
      function metricMeta(metric){
        return metric==="count"?{label:isCount?"山西每日办理量":"每日办理笔数",unit:"笔"}:metric==="profit"?{label:"每日利润",unit:"元"}:{label:"每日充值金额",unit:"元"};
      }
      function dailyTrendSection(forcedMetric){
        var rows=isCount?rightsComparisonRows(data):(data.currentMonthDailyRows||[]),metric=forcedMetric||state.fixedTrendMetricByType[type]||(isCount?"count":"amount"),meta=metricMeta(metric);
        if(metric==="profit"&&!showsProfit(type))metric=isCount?"count":"amount";
        var controls="",values=rows.map(function(row){return Number(row[metric])||0;}).sort(function(a,b){return b-a;}),hasOutlier=values.length>2&&values[1]>0&&values[0]>values[1]*4;
        if(!forcedMetric&&!isCount)controls+=segmentedControl([{value:"amount",label:"金额"},{value:"count",label:"笔数"}],metric,"trend-metric","每日曲线指标");
        if(hasOutlier){if(!state.fixedChartScaleModeByType[type])state.fixedChartScaleModeByType[type]="focus";controls+=segmentedControl([{value:"focus",label:"聚焦日常"},{value:"full",label:"完整范围"}],state.fixedChartScaleModeByType[type],"chart-scale","趋势图范围");}
        if(!rows.length)return "<article class='card trend-card'><div class='trend-card-head'><div><h3>"+escapeHtml(monthly.latestPeriod)+" "+meta.label+"曲线</h3><span class='kpi-note'>当前月份暂无有效逐日数据</span></div>"+controls+"</div><div class='trend-empty'>上传本月明细后自动生成曲线</div></article>";
        var comparisonNote=isCount?(" · 仅山西两个产品 · 退费按原办理日回溯"+(data.refundDailyAsOf?"，截至 "+escapeHtml(data.refundDailyAsOf):"")):"";
        var legend=isCount?"<div class='chart-legend' aria-label='曲线图例'><span><i></i>山西每日办理量</span><span><i class='refund-line'></i>对应办理日退费笔数</span></div>":"";
        return "<article class='card trend-card'><div class='trend-card-head'><div><h3>"+escapeHtml(monthly.latestPeriod)+" "+(isCount?"山西办理量与退费笔数趋势":meta.label+"曲线")+"</h3><span class='kpi-note'>统计截止 "+escapeHtml(daily.latestPeriod)+(hasOutlier?" · 检测到峰值，可切换查看范围":" · 仅展示当月已纳入数据")+comparisonNote+"</span>"+legend+"</div><div class='daily-toolbar-controls'>"+controls+"</div></div><div class='trend-chart-wrap'><canvas id='fixedDailyTrendChart' data-metric='"+metric+"' data-unit='"+meta.unit+"' data-primary-label='山西每日办理量' data-secondary-label='对应办理日退费笔数' data-scale-mode='"+(state.fixedChartScaleModeByType[type]||"full")+"' aria-label='"+escapeHtml(isCount?"山西每日办理量与退费笔数趋势":meta.label+"曲线")+"'></canvas><div class='chart-hover-dot' aria-hidden='true'></div><div class='chart-tooltip' id='fixedChartTooltip' role='status'></div></div></article>";
      }
      function currentMonthDailyTable(){
        var rows=(data.currentMonthDailyRows||[]).slice().sort(function(a,b){return b.period.localeCompare(a.period);});
        var amountHead=isCount?"":"<th class='num'>充值金额</th>",profitHead=showsProfit(type)?"<th class='num'>利润</th>":"";
        var html="<thead><tr><th>日期</th>"+amountHead+"<th class='num'>办理笔数</th>"+profitHead+"<th class='num'>较前一业务日</th><th class='num'>月累计</th></tr></thead><tbody>";
        html+=rows.length?rows.map(function(row){
          var rateValue=isCount?row.countPeriodRate:row.amountPeriodRate,cumulative=isCount?number(row.cumulativeCount,false)+" 笔":number(row.cumulativeAmount,false)+" 元";
          return "<tr><td>"+escapeHtml(row.period)+"</td>"+(isCount?"":"<td class='num'><strong>"+number(row.amount,false)+"</strong></td>")+"<td class='num'>"+number(row.count,false)+" 笔</td>"+(showsProfit(type)?"<td class='num'>"+number(row.profit,false)+"</td>":"")+"<td class='num'>"+trend(rateValue)+"</td><td class='num'><strong>"+cumulative+"</strong></td></tr>";
        }).join(""):"<tr><td colspan='6' class='quality'>当前月份暂无有效逐日数据</td></tr>";
        return "<details class='card table-card report-section current-month-table daily-detail-panel'><summary><div class='table-toolbar'><div><h3>"+escapeHtml(monthly.latestPeriod)+" 整月逐日明细</h3><span class='kpi-note'>默认收起 · 最新日期在前 · 按系统去重规则累计</span></div></div></summary><div class='table-scroll'><table>"+html+"</tbody></table></div></details>";
      }
      function currentMonthRanking(){
        var rows,label,metricLabelText;
        if(isTopupType(type)){rows=(data.distributorMonthlyRows||[]).filter(function(row){return row.period===monthly.latestPeriod;}).map(function(row){return {name:row.distributor,amount:row.amount,count:row.count,profit:row.profit};});label="分销商";metricLabelText="充值金额";}
        else {rows=(data.entityMonthlyRows||[]).filter(function(row){return row.period===monthly.latestPeriod;}).map(function(row){return {name:row.entity,city:row.city||"",amount:row.primary,count:row.count};});label=type==="manager_topup"?"地市 / 客户经理":"产品";metricLabelText=isCount?"办理量":"充值金额";}
        var rankingControls="";
        if(type==="manager_topup"){
          if(state.managerCityFilter)rows=rows.filter(function(row){return row.city===state.managerCityFilter;});
          if(state.managerSearch)rows=rows.filter(function(row){return String(row.name).toLowerCase().indexOf(state.managerSearch.toLowerCase())>=0;});
          rankingControls="<div class='daily-toolbar-controls'><label class='compact-filter'><span class='visually-hidden'>按地市筛选</span><select id='managerRankingCityFilter'><option value=''>全部地市</option>"+(data.managerCities||[]).map(function(city){return "<option value='"+escapeHtml(city)+"' "+(city===state.managerCityFilter?"selected":"")+">"+escapeHtml(city)+"</option>";}).join("")+"</select></label><input class='search' id='managerRankingSearch' value='"+escapeHtml(state.managerSearch)+"' placeholder='搜索地市或客户经理' aria-label='搜索地市或客户经理'></div>";
        }
        rows.sort(function(a,b){return (Number(b.amount||b.count)-Number(a.amount||a.count))||String(a.name).localeCompare(String(b.name),"zh-CN");});
        var rankingMax=Math.max.apply(null,rows.map(function(row){return Number(isCount?row.count:row.amount)||0;}).concat([1]));
        var html="<thead><tr><th>排名</th><th>"+label+"</th><th class='num'>"+metricLabelText+"</th>"+(!isCount?"<th class='num'>笔数</th>":"")+(showsProfit(type)?"<th class='num'>利润</th>":"")+"</tr></thead><tbody>";
        html+=rows.length?rows.slice(0,10).map(function(row,index){var metricValue=Number(isCount?row.count:row.amount)||0,barWidth=Math.max(3,metricValue/rankingMax*100);return "<tr><td>"+(index+1)+"</td><td>"+escapeHtml(row.name)+"</td><td class='num data-bar-cell'><span class='data-bar' style='width:"+barWidth.toFixed(1)+"%'></span><strong>"+number(metricValue,false)+(isCount?" 笔":"")+"</strong></td>"+(!isCount?"<td class='num'>"+number(row.count,false)+" 笔</td>":"")+(showsProfit(type)?"<td class='num'>"+number(row.profit,false)+"</td>":"")+"</tr>";}).join(""):"<tr><td colspan='5' class='quality'>没有符合筛选条件的排行数据</td></tr>";
        return "<article class='card table-card report-section overview-ranking'><div class='table-toolbar'><div><h3>"+escapeHtml(monthly.latestPeriod)+" "+label+"排名</h3><span class='kpi-note'>按"+metricLabelText+"降序 · 展示前 10 名</span></div>"+rankingControls+"</div><div class='table-scroll'><table>"+html+"</tbody></table></div></article>";
      }
      function distributorTable(rows){
        var grouped={},order=[],months=selectedPivotMonths(),yearMonths=allPivotMonths();
        (rows||[]).forEach(function(row){if(!grouped[row.distributor]){grouped[row.distributor]={};order.push(row.distributor);}grouped[row.distributor][row.period.slice(5,7)]=row;});
        function emptyTotal(){return {amount:0,count:0,profit:0,hasProfit:false};}
        function addRow(total,row){row=row||{};total.amount+=row.amount||0;total.count+=row.count||0;if(row.profit!==null&&row.profit!==undefined){total.profit+=row.profit;total.hasProfit=true;}return total;}
        function entityTotal(distributor,selectedMonths){return selectedMonths.reduce(function(total,month){return addRow(total,grouped[distributor][month]);},emptyTotal());}
        function columnTotal(selectedMonths){return order.reduce(function(total,distributor){selectedMonths.forEach(function(month){addRow(total,grouped[distributor][month]);});return total;},emptyTotal());}
        function totalCell(total,note,className){return "<td class='month-cell "+className+"'><strong>金额 "+number(total.amount,false)+"</strong>"+(state.monthlyCellMode==="full"?"<span>"+number(total.count,false)+" 笔</span>":"")+(showsProfit(type)?profitHtml(total.hasProfit?total.profit:null,"利润 "):"")+"<small>"+note+"</small></td>";}
        var latestVisibleMonth=months[months.length-1];
        order.sort(function(a,b){var aRow=grouped[a][latestVisibleMonth]||{amount:0,count:0},bRow=grouped[b][latestVisibleMonth]||{amount:0,count:0};return (bRow.amount-aRow.amount)||(bRow.count-aRow.count)||a.localeCompare(b,"zh-CN");});
        var pivot="<thead><tr><th>分销商</th>"+months.map(function(month){return "<th>"+Number(month)+"月</th>";}).join("")+(state.monthlyMonthRange<12?"<th class='range-total-head'>区间合计</th>":"")+"<th>年合计</th></tr></thead><tbody>";
        pivot+=order.map(function(distributor){return "<tr><td>"+escapeHtml(distributor)+"</td>"+months.map(function(month){var row=grouped[distributor][month]||{amount:0,count:0,profit:null,amountPeriodRate:null,amountYoyRate:null},samePeriod=row.period===monthly.latestPeriod,scope=samePeriod?"（同期） ":" ",change=Math.abs(row.amountPeriodRate||0)>=.2?(row.amountPeriodRate>0?" change-up":" change-down"):"",tooltip="办理笔数："+number(row.count,false)+" 笔；环比："+rate(row.amountPeriodRate)+"；同比："+rate(row.amountYoyRate),extra=state.monthlyCellMode==="full"?"<span>"+number(row.count,false)+" 笔</span><small>环比"+scope+trend(row.amountPeriodRate)+" · 同比"+scope+trend(row.amountYoyRate)+"</small>":"";return "<td class='month-cell"+change+"' title='"+escapeHtml(tooltip)+"'><strong>金额 "+number(row.amount,false)+"</strong>"+(showsProfit(type)?profitHtml(row.profit,"利润 "):"")+extra+"</td>";}).join("")+(state.monthlyMonthRange<12?totalCell(entityTotal(distributor,months),monthRangeNote(),"range-total-cell"):"")+totalCell(entityTotal(distributor,yearMonths),"年度累计","total-cell")+"</tr>";}).join("");
        pivot+="<tr class='summary-row'><td>每月合计</td>"+months.map(function(month){return totalCell(columnTotal([month]),Number(month)+"月合计","");}).join("")+(state.monthlyMonthRange<12?totalCell(columnTotal(months),monthRangeNote(),"range-total-cell"):"")+totalCell(columnTotal(yearMonths),"年度累计","total-cell")+"</tr></tbody>";
        return pivot;
      }
      function qinghaiDailySection(){
        if(type!=="qinghai_topup")return "";
        var rows=(data.currentMonthDailyRows||[]).slice().sort(function(a,b){return b.period.localeCompare(a.period);});
        var month=data.currentMonthDailyPeriod||monthly.latestPeriod;
        if(!rows.length)return "<article class='card table-card report-section'><div class='table-toolbar'><div><h3>青海话费 "+escapeHtml(month)+" 每日统计</h3><span class='kpi-note'>当前月份暂无有效数据</span></div></div></article>";
        var last=rows.slice().sort(function(a,b){return a.period.localeCompare(b.period);}).pop();
        var html="<thead><tr><th>日期</th><th class='num'>充值金额</th><th class='num'>办理笔数</th><th class='num'>较前一业务日</th><th class='num'>月累计金额</th><th class='num'>月累计笔数</th></tr></thead><tbody>";
        html+=rows.map(function(row){return "<tr><td>"+escapeHtml(row.period)+"</td><td class='num'><strong>"+number(row.amount,false)+"</strong></td><td class='num'>"+number(row.count,false)+" 笔</td><td class='num'>"+trend(row.amountPeriodRate)+"</td><td class='num'>"+number(row.cumulativeAmount,false)+"</td><td class='num'>"+number(row.cumulativeCount,false)+" 笔</td></tr>";}).join("");
        html+="<tr class='summary-row'><td>当月合计</td><td class='num'><strong>"+number(last.cumulativeAmount,false)+"</strong></td><td class='num'>"+number(last.cumulativeCount,false)+" 笔</td><td class='num'>—</td><td class='num'>"+number(last.cumulativeAmount,false)+"</td><td class='num'>"+number(last.cumulativeCount,false)+" 笔</td></tr></tbody>";
        return "<article class='card table-card report-section'><div class='table-toolbar'><div><h3>青海话费 "+escapeHtml(month)+" 每日统计</h3><span class='kpi-note'>最新日期在前 · 金额和笔数均为订单号去重后数据 · 日环比与前一业务日比较</span></div></div><div class='table-scroll'><table class='cohort-table'>"+html+"</table></div></article>";
      }
      function rightsDailyFilterControls(){
        if(!Array.isArray(data.rightsDailyDistributors)||!Array.isArray(data.rightsDailyProducts))return "<span class='kpi-note negative'>后台版本未更新，请重新启动统计网站</span>";
        function options(values,selected,allLabel){return "<option value=''>"+allLabel+"</option>"+(values||[]).map(function(value){return "<option value='"+escapeHtml(value)+"' "+(value===selected?"selected":"")+">"+escapeHtml(value)+"</option>";}).join("");}
        return "<label class='compact-filter'><span>分销商</span><select id='rightsDailyDistributorFilter'>"+options(data.rightsDailyDistributors,state.rightsDailyDistributorFilter,"全部分销商")+"</select></label>"+
          "<label class='compact-filter'><span>产品</span><select id='rightsDailyProductFilter'>"+options(rightsAvailableProducts(),state.rightsDailyProductFilter,"全部产品")+"</select></label>";
      }
      function rightsAvailableProducts(){
        if(!state.rightsDailyDistributorFilter)return data.rightsDailyProducts||[];
        return Array.from(new Set((data.rightsDailyFilterRows||[]).filter(function(row){return row.distributor===state.rightsDailyDistributorFilter;}).map(function(row){return row.product;}))).sort(function(a,b){return a.localeCompare(b,"zh-CN");});
      }
      function filteredRightsDailyRows(){
        var grouped={};
        (data.rightsDailyFilterRows||[]).forEach(function(row){
          if(state.rightsDailyDistributorFilter&&row.distributor!==state.rightsDailyDistributorFilter)return;
          if(state.rightsDailyProductFilter&&row.product!==state.rightsDailyProductFilter)return;
          var entity=state.rightsDailyDistributorFilter?row.product:row.distributor;
          var key=row.period+"\u0000"+entity;
          if(!grouped[key])grouped[key]={period:row.period,entity:entity,primary:0,count:0};
          grouped[key].primary+=row.count||0;grouped[key].count+=row.count||0;
        });
        function previousDay(period){var parts=period.split("-").map(Number),date=new Date(Date.UTC(parts[0],parts[1]-1,parts[2]));date.setUTCDate(date.getUTCDate()-1);return date.toISOString().slice(0,10);}
        function yearAgo(period){var parts=period.split("-").map(Number),day=parts[2];if(parts[1]===2&&day===29)day=28;return String(parts[0]-1).padStart(4,"0")+"-"+String(parts[1]).padStart(2,"0")+"-"+String(day).padStart(2,"0");}
        var rows=Object.keys(grouped).map(function(key){var current=grouped[key],previous=grouped[previousDay(current.period)+"\u0000"+current.entity],yoy=grouped[yearAgo(current.period)+"\u0000"+current.entity];current.periodRate=previous&&previous.primary?_growthRate(current.primary,previous.primary):null;current.yoyRate=yoy&&yoy.primary?_growthRate(current.primary,yoy.primary):null;return current;});
        var totals={};rows.forEach(function(row){totals[row.entity]=(totals[row.entity]||0)+row.primary;});
        rows.sort(function(a,b){return (totals[b.entity]-totals[a.entity])||a.entity.localeCompare(b.entity,"zh-CN")||a.period.localeCompare(b.period);});
        return rows;
      }
      function _growthRate(current,base){return base?(current-base)/Math.abs(base):null;}
      function entityDailyTable(rows){
        var latest=data.daily.latestPeriod,monthPrefix=latest.slice(0,7),latestDay=Number(latest.slice(8,10));
        var days=Array.from({length:latestDay},function(_,index){return String(index+1).padStart(2,"0");}),grouped={},order=[];
        if(state.dailyDayRange>0)days=days.slice(-state.dailyDayRange);
        (rows||[]).filter(function(row){return row.period.slice(0,7)===monthPrefix;}).forEach(function(row){if(!grouped[row.entity]){grouped[row.entity]={};order.push(row.entity);}grouped[row.entity][row.period.slice(8,10)]=row;});
        var latestVisibleDay=days[days.length-1];
        order.sort(function(a,b){var aRow=grouped[a][latestVisibleDay]||{primary:0},bRow=grouped[b][latestVisibleDay]||{primary:0};return (bRow.primary-aRow.primary)||a.localeCompare(b,"zh-CN");});
        var entityHeader=type==="rights_product"&&state.rightsDailyDistributorFilter?"产品":(data.entityDailyLabel||data.entityLabel);
        var html="<thead><tr><th>"+escapeHtml(entityHeader)+"</th>"+days.map(function(day){return "<th>"+Number(day)+"日</th>";}).join("")+"<th>月合计</th></tr></thead><tbody>";
        html+=order.length?order.map(function(entity){var monthTotal=Object.keys(grouped[entity]).reduce(function(sum,day){return sum+(grouped[entity][day].primary||0);},0);return "<tr><td>"+escapeHtml(entity)+"</td>"+days.map(function(day){var row=grouped[entity][day]||{primary:0,count:0},isZero=!row.primary;var main=isZero?"—":number(row.primary,false);var count=isZero||data.entityCountMode?"":"<span>"+number(row.count,false)+" 笔</span>";return "<td class='month-cell "+(isZero?"zero-cell":"")+"'><strong>"+main+"</strong>"+count+"</td>";}).join("")+"<td class='month-cell total-cell'><strong>"+number(monthTotal,false)+"</strong></td></tr>";}).join(""):"<tr><td colspan='"+(days.length+2)+"' class='quality'>当前筛选条件下没有办理数据</td></tr>";
        return html+"</tbody>";
      }
      function rightsChannelProductTable(){
        var latest=data.daily.latestPeriod,monthPrefix=latest.slice(0,7),latestDay=Number(latest.slice(8,10));
        var days=Array.from({length:latestDay},function(_,index){return String(index+1).padStart(2,"0");});
        if(state.dailyDayRange>0)days=days.slice(-state.dailyDayRange);
        var channelMap={},productMap={},channelProducts={};
        (data.rightsDailyFilterRows||[]).forEach(function(row){
          if(state.rightsDailyDistributorFilter&&row.distributor!==state.rightsDailyDistributorFilter)return;
          if(state.rightsDailyProductFilter&&row.product!==state.rightsDailyProductFilter)return;
          var channelKey=row.period+"\u0000"+row.distributor,productKey=channelKey+"\u0000"+row.product;
          channelMap[channelKey]=(channelMap[channelKey]||0)+(row.count||0);
          productMap[productKey]=(productMap[productKey]||0)+(row.count||0);
          if(row.period.slice(0,7)===monthPrefix){if(!channelProducts[row.distributor])channelProducts[row.distributor]={};channelProducts[row.distributor][row.product]=true;}
        });
        function channelValue(period,channel){return channelMap[period+"\u0000"+channel]||0;}
        function productValue(period,channel,product){return productMap[period+"\u0000"+channel+"\u0000"+product]||0;}
        function monthTotal(channel,product){var total=0;for(var day=1;day<=latestDay;day++){var period=monthPrefix+"-"+String(day).padStart(2,"0");total+=product===null?channelValue(period,channel):productValue(period,channel,product);}return total;}
        function metricCell(value){var isZero=!value;return "<td class='month-cell "+(isZero?"zero-cell":"")+"'><strong>"+(isZero?"—":number(value,false))+"</strong></td>";}
        var channels=Object.keys(channelProducts).sort(function(a,b){return (monthTotal(b,null)-monthTotal(a,null))||a.localeCompare(b,"zh-CN");});
        var html="<thead><tr><th>渠道 / 产品</th>"+days.map(function(day){return "<th>"+Number(day)+"日</th>";}).join("")+"<th>月合计</th></tr></thead><tbody>";
        channels.forEach(function(channel,index){
          var hasChoice=Object.prototype.hasOwnProperty.call(state.rightsExpandedDistributors,channel),expanded=hasChoice?state.rightsExpandedDistributors[channel]:false;
          html+="<tr class='channel-total-row'><td><button class='channel-toggle' type='button' data-rights-channel='"+encodeURIComponent(channel)+"' aria-expanded='"+expanded+"'><span class='channel-caret' aria-hidden='true'>"+(expanded?"▾":"▸")+"</span><span>"+escapeHtml(channel)+"</span></button></td>";
          days.forEach(function(day){var period=monthPrefix+"-"+day;html+=metricCell(channelValue(period,channel));});
          html+="<td class='month-cell total-cell'><strong>"+number(monthTotal(channel,null),false)+"</strong></td></tr>";
          if(expanded){
            Object.keys(channelProducts[channel]).sort(function(a,b){return (monthTotal(channel,b)-monthTotal(channel,a))||a.localeCompare(b,"zh-CN");}).forEach(function(product){
              html+="<tr class='channel-product-row'><td class='product-name' title='"+escapeHtml(product)+"'><span>"+escapeHtml(product)+"</span></td>";
              days.forEach(function(day){var period=monthPrefix+"-"+day;html+=metricCell(productValue(period,channel,product));});
              html+="<td class='month-cell total-cell'><strong>"+number(monthTotal(channel,product),false)+"</strong></td></tr>";
            });
          }
        });
        if(!channels.length)html+="<tr><td colspan='"+(days.length+2)+"' class='quality'>当前筛选条件下没有渠道产品办理数据</td></tr>";
        return html+"</tbody>";
      }
      function entityMonthPivot(rows,label){
        var grouped={},order=[],months=selectedPivotMonths(),yearMonths=allPivotMonths();
        (rows||[]).forEach(function(row){if(!grouped[row.entity]){grouped[row.entity]={};order.push(row.entity);}grouped[row.entity][row.period.slice(5,7)]=row;});
        function emptyTotal(){return {primary:0,count:0};}
        function addRow(total,row){row=row||{};total.primary+=row.primary||0;total.count+=row.count||0;return total;}
        function entityTotal(entity,selectedMonths){return selectedMonths.reduce(function(total,month){return addRow(total,grouped[entity][month]);},emptyTotal());}
        function columnTotal(selectedMonths){return order.reduce(function(total,entity){selectedMonths.forEach(function(month){addRow(total,grouped[entity][month]);});return total;},emptyTotal());}
        function totalCell(total,note,className){var main=data.entityCountMode?"办理 "+number(total.primary,false)+" 笔":"金额 "+number(total.primary,false);var count=data.entityCountMode||state.monthlyCellMode!=="full"?"":"<span>"+number(total.count,false)+" 笔</span>";return "<td class='month-cell "+className+"'><strong>"+main+"</strong>"+count+"<small>"+note+"</small></td>";}
        var latestVisibleMonth=months[months.length-1];
        order.sort(function(a,b){var aRow=grouped[a][latestVisibleMonth]||{primary:0,count:0},bRow=grouped[b][latestVisibleMonth]||{primary:0,count:0};return (bRow.primary-aRow.primary)||(bRow.count-aRow.count)||a.localeCompare(b,"zh-CN");});
        var html="<thead><tr><th>"+escapeHtml(label||data.entityLabel)+"</th>"+months.map(function(month){return "<th>"+Number(month)+"月</th>";}).join("")+(state.monthlyMonthRange<12?"<th class='range-total-head'>区间合计</th>":"")+"<th>年合计</th></tr></thead><tbody>";
        html+=order.map(function(entity){return "<tr><td>"+escapeHtml(entity)+"</td>"+months.map(function(month){var row=grouped[entity][month]||{primary:0,count:0,periodRate:null,yoyRate:null};var main=data.entityCountMode?"办理 "+number(row.primary,false)+" 笔":"金额 "+number(row.primary,false);var samePeriod=row.period===monthly.latestPeriod,scope=samePeriod?"（同期） ":" ",change=Math.abs(row.periodRate||0)>=.2?(row.periodRate>0?" change-up":" change-down"):"",tooltip=data.entityCountMode?"":("办理笔数："+number(row.count,false)+" 笔；环比："+rate(row.periodRate)+"；同比："+rate(row.yoyRate)),extra=!data.entityCountMode&&state.monthlyCellMode==="full"?"<span>"+number(row.count,false)+" 笔</span><small>环比"+scope+trend(row.periodRate)+" · 同比"+scope+trend(row.yoyRate)+"</small>":"";return "<td class='month-cell"+change+"'"+(tooltip?" title='"+escapeHtml(tooltip)+"'":"")+"><strong>"+main+"</strong>"+extra+"</td>";}).join("")+(state.monthlyMonthRange<12?totalCell(entityTotal(entity,months),monthRangeNote(),"range-total-cell"):"")+totalCell(entityTotal(entity,yearMonths),"年度累计","total-cell")+"</tr>";}).join("");
        html+="<tr class='summary-row'><td>每月合计</td>"+months.map(function(month){return totalCell(columnTotal([month]),Number(month)+"月合计","");}).join("")+(state.monthlyMonthRange<12?totalCell(columnTotal(months),monthRangeNote(),"range-total-cell"):"")+totalCell(columnTotal(yearMonths),"年度累计","total-cell")+"</tr></tbody>";
        return html;
      }
      function retentionSection(){
        var retention=data.retention||{rows:[],products:[],quality:{}},products=retention.products||[];
        if(state.retentionProductFilter&&products.indexOf(state.retentionProductFilter)<0)state.retentionProductFilter="";
        var rows=(retention.rows||[]).filter(function(row){return !state.retentionProductFilter||row.product===state.retentionProductFilter;});
        var stageCount=state.retentionStageRange||3,stages=Array.from({length:stageCount},function(_,index){return "T"+(index+1);});
        var options="<option value=''>全部产品</option>"+products.map(function(product){return "<option value='"+escapeHtml(product)+"' "+(product===state.retentionProductFilter?"selected":"")+">"+escapeHtml(product)+"</option>";}).join("");
        var controls="<div class='retention-controls'><div class='field'><label for='retentionProductFilter'>产品筛选</label><select id='retentionProductFilter'>"+options+"</select></div>"+segmentedControl([{value:3,label:"T1–T3"},{value:6,label:"T1–T6"},{value:12,label:"T1–T12"}],stageCount,"retention-range","留存周期范围")+"</div>";
        var html="<thead><tr><th>办理月份</th><th>产品名称</th><th>原办理量</th>"+stages.map(function(stage){return "<th>"+stage+"</th>";}).join("")+"</tr></thead><tbody>";
        html+=rows.length?rows.map(function(row){return "<tr><td>"+escapeHtml(row.cohortMonth)+"</td><td>"+escapeHtml(String(row.product||"").trim()||"未知产品")+"</td><td class='retention-cell' title='该产品在对应办理月份的原始办理量'><strong>"+(row.baseCount==null?"<span class='empty-value'>—</span>":number(row.baseCount,false)+" 笔")+"</strong><small>留存基数</small></td>"+stages.map(function(stage){var item=(row.stages||{})[stage];return item?"<td class='retention-cell'><strong>"+number(item.retainedCount,false)+" 笔</strong><small>留存率 "+plainPercent(item.retentionRate)+"</small></td>":"<td class='retention-cell pending' title='尚未导入该周期数据'><span class='pending-tag'>—</span></td>";}).join("")+"</tr>";}).join(""):"<tr><td colspan='"+(stageCount+3)+"' class='quality'>当前年份没有可用于留存计算的权益产品办理数据</td></tr>";
        var quality=retention.quality||{},source=(retention.sourceFiles||[]).length?"已载入留存文件："+escapeHtml(retention.sourceFiles.join("、")):"尚未导入留存文件；上传包含手机号且文件名含“留存”的次月明细后，T1 会自动生成。";
        if((retention.sourceSheets||[]).length)source+=" · 已读取 "+number(retention.sourceSheets.length,false)+" 个工作表："+escapeHtml(retention.sourceSheets.join("、"));
        var phoneQuality=quality.phoneDetailRows?(" · 手机号明细 "+number(quality.phoneDetailRows,false)+" 行，匹配 "+number(quality.matchedPhoneRows||0,false)+" 行，重复 "+number(quality.duplicatePhoneRows||0,false)+" 行，未匹配 "+number(quality.unmatchedPhoneRows||0,false)+" 行，号码缺失/无效 "+number(quality.missingPhoneRows||0,false)+" 行，办理冲突 "+number(quality.ambiguousPhoneRows||0,false)+" 行"):"";
        var retentionDefinition=escapeHtml(retention.definition||"T1 为次月留存");
        return "<article id='retentionStagesPanel' class='card table-card report-section retention-card'><div class='table-toolbar'><div><h3>各产品次月留存率看板<button class='info-tip' type='button' aria-label='查看留存周期说明' data-tooltip='"+retentionDefinition+"'>i</button></h3><span class='kpi-note'>按办理月份与产品查看各留存周期</span></div>"+controls+"</div><div class='table-scroll'><table class='retention-pivot range-"+stageCount+"'>"+html+"</tbody></table></div><div class='quality'>"+source+" · 有效 "+number(quality.validRows||0,false)+" 行，异常 "+number(quality.invalidRows||0,false)+" 行"+phoneQuality+"</div></article>";
      }
      var sourceNote="统计截止北京时间 "+escapeHtml(data.statisticsCutoffDate||"昨天")+"；今天上传的数据仅保存，次日自动纳入 · 数据来源："+escapeHtml(data.fileName)+" · "+number(data.rowCount,false)+" 行 · 纳入统计 "+number(data.quality.validRows,false)+" 行"+(data.cutoffExcludedRows?" · 今天及未来日期暂缓 "+number(data.cutoffExcludedRows,false)+" 行":"")+(data.uploadFileCount>1?" · 已累计 "+number(data.uploadFileCount,false)+" 份上传文件":"")+(data.skippedDuplicateFileCount?" · 已忽略 "+number(data.skippedDuplicateFileCount,false)+" 份重复文件":"")+(data.skippedDuplicateRowCount?" · 已剔除 "+number(data.skippedDuplicateRowCount,false)+" 行重复明细":"")+(showsProfit(type)?" · 利润有效 "+number(data.quality.profitValidRows,false)+" 行，价格缺失 "+number(data.quality.invalidProfitRows,false)+" 行，渠道缺失 "+number(data.quality.missingProfitChannelRows,false)+" 行":"");
      sourceNote+=channelScopeNote(data.channelScope)+(data.channelScope&&data.channelScope.enabled?" · 筛除行数按本业务全部历史上传记录计算":"");
      if(data.channelOverlapNote)sourceNote+=" · "+escapeHtml(data.channelOverlapNote);
      var distributorSections=state.fixedSection==="year"&&isTopupType(type)?
        "<article class='card table-card report-section'><div class='table-toolbar'><div><h3>各分销商 "+escapeHtml(data.distributorYear)+" 年月度充值统计</h3><span class='kpi-note'>按最新月份充值金额降序 · 默认精简显示 · 悬浮单元格查看笔数及同比环比</span></div>"+monthTableControls()+"</div><div class='table-scroll'><table class='"+monthPivotClass()+"'>"+distributorTable(data.distributorMonthlyRows)+"</table></div></article>":"";
      var selectedCity=type==="manager_topup"?state.managerCityFilter:"";
      if(selectedCity&&(data.managerCities||[]).indexOf(selectedCity)<0){selectedCity="";state.managerCityFilter="";}
      function filterManagerRows(rows){
        if(type!=="manager_topup"||!selectedCity)return rows||[];
        return (rows||[]).filter(function(row){return row.city===selectedCity;});
      }
      if(type==="rights_product"&&state.rightsDailyProductFilter&&rightsAvailableProducts().indexOf(state.rightsDailyProductFilter)<0)state.rightsDailyProductFilter="";
      var filteredDailyRows=state.fixedSection==="month"?(type==="rights_product"&&data.rightsDailyFilterRows?filteredRightsDailyRows():filterManagerRows(data.entityDailyRows)):[];
      var filteredMonthlyRows=state.fixedSection==="year"?filterManagerRows(data.entityMonthlyRows):[];
      var filteredCityMonthlyRows=state.fixedSection==="year"?filterManagerRows(data.cityMonthlyRows):[];
      var managerFilter=state.fixedSection==="year"&&type==="manager_topup"?
        "<article class='card report-section manager-filter'><div class='field'><label for='managerCityFilter'>地市筛选</label><select id='managerCityFilter'><option value=''>全部地市</option></select></div><div class='kpi-note'>同步筛选客户经理与地市月度看板，年合计随筛选更新</div></article>":"";
      var rightsDailyDetail=state.rightsDailyView==="detail";
      var rightsDailyTitle=rightsDailyDetail?
        (state.rightsDailyDistributorFilter?escapeHtml(state.rightsDailyDistributorFilter)+" 各产品 ":"下游渠道各产品 ")+escapeHtml(data.daily.latestPeriod.slice(0,7))+" 每日发展量":
        (state.rightsDailyDistributorFilter?escapeHtml(state.rightsDailyDistributorFilter)+" 各产品":("各"+escapeHtml(data.entityDailyLabel||data.entityLabel)))+" "+escapeHtml(data.daily.latestPeriod.slice(0,7))+" 每日"+escapeHtml(data.entityPrimaryLabel)+"统计";
      var rightsDailyNote=rightsDailyDetail?"单位：笔 · 按月合计降序 · 点击渠道行展开产品":"按最新业务日办理笔数降序";
      var rightsDailyViewControl="<div class='control-cluster view-mode-control'><span>查看模式</span>"+segmentedControl([{value:"summary",label:"渠道汇总"},{value:"detail",label:"渠道产品明细"}],state.rightsDailyView,"rights-daily-view","每日展示维度")+"</div>";
      var rightsDailyRangeControl="<div class='control-cluster time-range-control'><span>时间范围</span>"+segmentedControl([{value:7,label:"近7天"},{value:15,label:"近15天"},{value:0,label:"整月"}],state.dailyDayRange,"daily-range","每日数据范围")+"</div>";
      var rightsMonthlyOverview=state.fixedSection==="year"&&type==="rights_product"&&data.entityMonthlyRows?
        "<article class='card table-card report-section'><div class='table-toolbar'><div><h3>各产品 "+escapeHtml(data.entityYear)+" 年每月办理量</h3><span class='kpi-note'>按最新月份办理笔数降序 · 含每月合计与年合计</span></div>"+monthTableControls()+"</div><div class='table-scroll'><table class='"+monthPivotClass()+"'>"+entityMonthPivot(filteredMonthlyRows,data.entityLabel)+"</table></div></article>":"";
      function supplementalTrendCard(id,title,note,unit){return "<article class='card trend-card report-section'><div class='trend-card-head'><div><h3>"+title+"</h3><span class='kpi-note'>"+note+"</span></div></div><div class='trend-chart-wrap'><canvas id='"+id+"' data-unit='"+unit+"' aria-label='"+title+"'></canvas><div class='chart-hover-dot' aria-hidden='true'></div><div class='chart-tooltip' role='status'></div></div></article>";}
      function qinghaiYearSummarySection(){
        if(type!=="qinghai_topup"||state.fixedSection!=="year")return "";
        var rows=(data.monthlyRows||[]).slice().sort(function(a,b){return a.period.localeCompare(b.period);});
        var chart="<article class='card trend-card report-section'><div class='trend-card-head'><div><h3>"+escapeHtml(data.displayYear)+" 年每月总金额趋势</h3><span class='kpi-note'>充值金额按配置中心口径统计 · 悬浮数据点查看月度金额及环比</span></div></div><div class='trend-chart-wrap'><canvas id='qinghaiYearAmountChart' data-unit='元' data-comparison-label='月环比' aria-label='全年每月总金额趋势'></canvas><div class='chart-hover-dot' aria-hidden='true'></div><div class='chart-tooltip' role='status'></div></div></article>";
        var tableRows=rows.length?rows.map(function(row){return "<tr><td>"+escapeHtml(row.period)+"</td><td class='num'><strong>"+number(row.amount,false)+" 元</strong></td><td class='num'>"+number(row.count,false)+" 笔</td><td class='num'>"+trend(row.amountPeriodRate)+"</td><td class='num'>"+trend(row.amountYoyRate)+"</td></tr>";}).join(""):"<tr><td colspan='5' class='quality'>所选年份暂无月度数据</td></tr>";
        var table="<article class='card table-card report-section'><div class='table-toolbar'><div><h3>"+escapeHtml(data.displayYear)+" 年每月总金额统计</h3><span class='kpi-note'>金额按配置中心口径汇总 · 最新统计月按相同日期进度计算环比和同比</span></div></div><div class='table-scroll'><table><thead><tr><th>月份</th><th class='num'>总金额</th><th class='num'>办理笔数</th><th class='num'>月环比</th><th class='num'>月同比</th></tr></thead><tbody>"+tableRows+"</tbody></table></div></article>";
        return chart+"<details class='report-section'><summary>查看每月金额、笔数及同比环比明细</summary>"+table+"</details>";
      }
      function refundTrendSection(){return data.refunds&&data.refunds.rows&&data.refunds.rows.length?supplementalTrendCard("refundTrendChart","退费登记金额趋势","按退费登记月份汇总 · 单位为元","元"):"";}
      function refundAuditSection(){
        var audit=(data.refunds||{}).audit;if(type!=='rights_product'||!audit)return '';
        var query=(state.refundAuditSearch||'').trim().toLowerCase(),onlyOver=state.refundAuditOnlyOver||false;
        var filtered=(audit.rows||[]).filter(function(row){return (!!(row.review&&row.review.resolved)===!!state.refundAuditResolved)&&(!onlyOver||row.overRefund)&&(!query||(String(row.phone||'')+' '+row.product).toLowerCase().includes(query));});
        var pages=Math.max(1,Math.ceil(filtered.length/50)),page=Math.max(1,Math.min(pages,state.refundAuditPage||1));
        state.refundAuditPage=page;
        var rows=filtered.slice((page-1)*50,page*50).map(function(row){var current=Number(row.excessAmount)||0,peak=Number(row.maxExcessAmount)||0;
          var status=row.review&&row.review.resolved?'<span class="warning-badge">已核实</span><br>'+escapeHtml(row.review.note)+'<br><small>'+escapeHtml(row.review.created_at)+'</small>':row.overRefund?'<strong>⚠ '+(current>0?'超退 '+number(current,false)+' 元':'曾超退 '+number(peak,false)+' 元')+' · 请人工核实</strong>':'<span class="warning-badge">待核对</span>';
          var monthly=row.months.map(function(m){return '<tr><td>'+escapeHtml(m.month||'日期待核对')+'</td><td class="num">'+number(m.registrationCount,false)+'</td><td class="num">'+number(m.refundAmount,false)+'</td><td class="num">'+number(m.cumulativeAmount,false)+'</td><td class="num">'+(m.allowance==null?'—':number(m.allowance,false))+'</td><td class="num">'+(m.excessAmount==null?'待核对':number(m.excessAmount,false))+'</td></tr>';}).join('');
          return '<tr class="'+(row.overRefund?'refund-audit-over':'')+'"><td>'+escapeHtml(row.product)+'<br><strong>'+escapeHtml(row.phone||'号码无效')+'</strong></td><td>'+escapeHtml(row.cohortMonth||'待核对')+'<br><small>'+escapeHtml(row.bookingDates.join('、')||'未填写')+'</small></td><td>'+escapeHtml(row.refundMonth||'待核对')+'<br><small>共 '+number(row.registrationCount,false)+' 条登记（含补退）</small></td><td class="num">'+number(row.totalAmount,false)+'</td><td class="num">'+(row.allowance==null?'待核对':number(row.allowance,false))+'</td><td>'+status+(row.issues.length?'<br><small>'+escapeHtml(row.issues.join('；'))+'</small>':'')+'</td><td><button type="button" data-refund-process="'+row.auditKey+'">'+(row.review&&row.review.resolved?'撤销处理':'处理')+'</button><details><summary>逐月核对</summary><table><thead><tr><th>退费月</th><th>登记条数</th><th>本月退费</th><th>已退累计</th><th>可退累计</th><th>超退</th></tr></thead><tbody>'+monthly+'</tbody></table></details></td></tr>';
        }).join('');
        return '<article id="refundAuditPanel" class="card table-card report-section"><div class="table-toolbar"><div><h3>退费及补退金额核对</h3><span class="kpi-note">每月30元 · 办理当月30元，次月累计60元，第三个月累计90元 · 同号补退全部累计，不去重</span></div></div><p style="padding:0 20px">已核对 '+number(audit.checkedGroups,false)+' 组号码/产品/办理月 · <strong style="color:var(--danger-strong)">超退 '+number(audit.overRefundGroups,false)+' 组</strong> · 资料待核对 '+number(audit.pendingGroups,false)+' 组。金额按原始值精确到分，红字仅提醒人工核实。</p><div class="refund-audit-controls"><input id="refundAuditSearch" aria-label="搜索退费核对号码或产品" placeholder="搜索手机号或产品" value="'+escapeHtml(state.refundAuditSearch||'')+'"><label><input id="refundAuditOnlyOver" type="checkbox" '+(onlyOver?'checked':'')+'>仅看超退</label><label><input id="refundAuditResolved" type="checkbox" '+(state.refundAuditResolved?'checked':'')+'>查看已处理</label></div><div class="table-scroll"><table><thead><tr><th>产品 / 手机号</th><th>原办理月 / 日期</th><th>最后退费月 / 登记条数</th><th class="num">已退累计（元）</th><th class="num">可退累计（元）</th><th>核对结果</th><th>明细</th></tr></thead><tbody>'+(rows||'<tr><td colspan="7">'+(audit.checkedGroups?'当前筛选下没有超退或待核对记录':'导入退费明细后自动核对，原办理明细需先上传')+'</td></tr>')+'</tbody></table></div><div class="refund-audit-controls"><button type="button" data-refund-audit-page="'+(page-1)+'" '+(page===1?'disabled':'')+'>上一页</button><span>第 '+page+' / '+pages+' 页 · '+filtered.length+' 组待核对 · 每页50组</span><button type="button" data-refund-audit-page="'+(page+1)+'" '+(page===pages?'disabled':'')+'>下一页</button></div><p class="kpi-note" style="padding:0 20px 16px">'+escapeHtml(audit.definition)+'</p></article>';
      }
      function retentionTrendSection(){var rows=((data.retention||{}).rows||[]).filter(function(row){return !state.retentionProductFilter||row.product===state.retentionProductFilter;});return '<article class="card report-section retention-cohort-card"><div class="table-toolbar"><div><h3>各办理月份留存率对比</h3><span class="kpi-note">横轴为办理后的 T1–T12 月 · 按已导入产品的办理基数加权 · 未到期或未导入周期留空</span></div></div>'+retentionCohortChart(rows)+'</article>';}

      function refundSection(){
        var refunds=data.refunds;
        if(type!=="rights_product"||!refunds||!refunds.sources.length)return "";
        var q=refunds.quality,html="<thead><tr><th>退费登记月份</th><th>省份</th><th>产品</th><th class='num'>登记条数</th><th class='num'>已匹配办理记录</th><th class='num'>已识别登记金额（元，逐笔取整）</th><th class='num'>金额待核对</th></tr></thead><tbody>";
        html+=refunds.rows.map(function(row){return "<tr><td>"+escapeHtml(row.month)+"</td><td>"+escapeHtml(String(row.province||"").trim()||"未知省份")+"</td><td>"+escapeHtml(String(row.product||"").trim()||"未知产品")+"</td><td class='num'>"+number(row.registrationCount,false)+"</td><td class='num'>"+number(row.matchedCount,false)+"</td><td class='num'>"+number(row.amount,false)+"</td><td class='num'>"+(row.invalidAmountCount?"<span class='warning-badge'>⚠ "+number(row.invalidAmountCount,false)+" 条</span>":"0 条")+"</td></tr>";}).join("");
        if(!refunds.rows.length)html+="<tr><td colspan='7'>所选年份暂无退费登记</td></tr>";
        var sources=refunds.sources.map(function(source){return escapeHtml(source.fileName)+" · "+number(source.rowCount,false)+" 条 · 同步时间 "+escapeHtml(source.syncedAt||"未知");}).join("；");
        var exceptions="<div class='exception-summary'>"+(q.unmatchedRows?"<span class='warning-badge'>⚠ 未匹配 "+number(q.unmatchedRows,false)+" 条</span>":"")+(q.invalidAmountRows?"<span class='warning-badge'>⚠ 金额待核对 "+number(q.invalidAmountRows,false)+" 条</span>":"")+(q.repeatedPhoneRows?"<span class='warning-badge'>重复号码 "+number(q.repeatedPhoneRows,false)+" 条（全部计入）</span>":"")+"</div>";
        return "<article class='card table-card report-section'><div class='table-toolbar'><div><h3>分省产品退费登记</h3><span class='kpi-note'>一次性快照同步 · 尚未启用后台自动同步</span></div></div>"+exceptions+"<div class='table-scroll'><table>"+html+"</tbody></table></div><div class='cohort-definition'>"+escapeHtml(refunds.definition)+"</div><details class='sync-log-panel'><summary>数据同步记录 · "+number(refunds.sources.length,false)+" 份文件</summary><div class='sync-log-content'>"+sources+"</div></details></article>";
      }
      var rightsEntitySections=state.fixedSection==="month"&&type==="rights_product"&&data.entityMonthlyRows?
        "<article class='card table-card report-section'><div class='table-toolbar'><div><h3>"+rightsDailyTitle+"</h3><span class='kpi-note'>"+rightsDailyNote+"</span></div><div class='daily-toolbar-controls'>"+rightsDailyFilterControls()+rightsDailyViewControl+rightsDailyRangeControl+"</div></div><div class='table-scroll'><table class='daily-pivot "+(rightsDailyDetail?"channel-product-pivot":"")+"'>"+(rightsDailyDetail?rightsChannelProductTable():entityDailyTable(filteredDailyRows))+"</table></div></article>":"";
      var managerEntitySections=state.fixedSection==="year"&&type==="manager_topup"&&data.entityMonthlyRows?
        "<article class='card table-card report-section'><div class='table-toolbar'><div><h3>各客户经理 "+escapeHtml(data.entityYear)+" 年月度充值统计</h3><span class='kpi-note'>按最新月份充值金额降序 · 默认精简显示 · 悬浮单元格查看笔数及同比环比</span></div>"+monthTableControls()+"</div><div class='table-scroll'><table class='"+monthPivotClass()+"'>"+entityMonthPivot(filteredMonthlyRows,"地市 / 客户经理")+"</table></div></article>"+
        "<article class='card table-card report-section'><div class='table-toolbar'><div><h3>各地市 "+escapeHtml(data.entityYear)+" 年月度充值统计</h3><span class='kpi-note'>按最新月份充值金额降序 · 默认精简显示 · 悬浮单元格查看笔数及同比环比</span></div>"+monthTableControls()+"</div><div class='table-scroll'><table class='"+monthPivotClass()+"'>"+entityMonthPivot(filteredCityMonthlyRows,"地市")+"</table></div></article>":"";
      function distributorFacesSection(){
        if(!isTopupType(type)||state.fixedSection!=='month')return '';
        var groups=data.distributorMonthlyFaces||[];
        var rows=groups.map(function(group){return '<details class="face-distributor"><summary><span class="face-distributor-name">'+escapeHtml(group.distributor)+'</span><span class="face-distributor-total"><span>本月 '+number(group.count,false)+' 笔</span><strong>'+number(group.amount,false)+' 元</strong></span></summary><div class="table-scroll"><table><thead><tr><th>充值面值</th><th class="num">充值笔数</th><th class="num">充值金额（元）</th><th class="num">占该分销商月充值额</th></tr></thead><tbody>'+group.faces.map(function(face){var pct=face.amountShare==null?null:Math.max(0,Math.min(100,face.amountShare*100));return '<tr><td>'+escapeHtml(face.label)+(face.faceValue==null?'':' 元')+'</td><td class="num">'+number(face.count,false)+' 笔</td><td class="num">'+number(face.amount,false)+'</td><td class="num">'+(pct==null?'—':'<span class="face-share-bar" aria-hidden="true"><i style="width:'+pct.toFixed(2)+'%"></i></span>'+(pct>0&&pct<0.01?'&lt;0.01%':pct.toFixed(2)+'%'))+'</td></tr>';}).join('')+'<tr class="channel-total-row"><td>合计</td><td class="num">'+number(group.count,false)+' 笔</td><td class="num">'+number(group.amount,false)+'</td><td class="num">'+(group.amount>0?'100.00%':'—')+'</td></tr></tbody></table></div></details>';}).join('');
        return '<article class="card table-card report-section"><div class="table-toolbar"><div><h3>'+escapeHtml(data.currentMonthDailyPeriod)+' 分销商充值面值统计</h3><span class="kpi-note">点击分销商展开 · 面值明细按充值笔数降序 · 金额按'+(type==='micro_topup'?'销售价':'配置口径')+'统计 · 占比＝该面值充值金额÷该分销商整月充值金额</span></div></div>'+(rows||'<div class="quality">本月暂无分销商充值数据</div>')+'</article>';
      }
      fixedPartialView={type:type,section:state.fixedSection,data:data,update:function(kind){
        var selector,html;
        if(kind==='audit'&&state.fixedSection==='refund'){selector='#refundAuditPanel';html=refundAuditSection();}
        else if(kind==='ranking'&&state.fixedSection==='overview'&&type==='manager_topup'){selector='.overview-ranking';html=currentMonthRanking();}
        else if(kind==='retention'&&state.fixedSection==='retention'){selector='#retentionStagesPanel';html=retentionSection();}
        else return false;
        var panel=body.querySelector(selector);if(!panel)return false;
        var template=document.createElement('template');template.innerHTML=html;
        var fresh=template.content.querySelector(selector),oldTable=panel.querySelector('.table-scroll'),newTable=fresh&&fresh.querySelector('.table-scroll');
        if(!oldTable||!newTable)return false;
        oldTable.replaceChildren(...newTable.childNodes);
        if(kind==='audit'){
          var oldPages=panel.querySelectorAll('.refund-audit-controls')[1],newPages=fresh.querySelectorAll('.refund-audit-controls')[1];
          if(oldPages&&newPages)oldPages.replaceChildren(...newPages.childNodes);
        }
        if(kind==='retention')panel.querySelectorAll('[data-retention-range]').forEach(function(button){button.classList.toggle('active',Number(button.dataset.retentionRange)===state.retentionStageRange);});
        return true;
      }};
      var section=state.fixedSection,sectionContent="";
      if(section==="overview"){
        sectionContent="<div class='kpis fixed-kpis "+(isCount?"rights-product-kpis":showsProfit(type)?"micro-profit-kpis":"")+"'>"+cards+"</div>"+dailyTrendSection()+(isCount?"":currentMonthRanking());
      }else if(section==="month"){
        sectionContent=distributorFacesSection()+currentMonthDailyTable()+(type==="rights_product"?rightsEntitySections:"");
      }else if(section==="year"){
        sectionContent=periodKpiStrip(data.yearly,"本年")+qinghaiYearSummarySection()+(type==="rights_product"?rightsMonthlyOverview:type==="manager_topup"?managerFilter+managerEntitySections:distributorSections);
      }else if(section==="refund"){
        sectionContent=refundAuditSection()+refundTrendSection()+rightsCohortOverview(data,"refund")+refundSection();
      }else if(section==="retention"){
        sectionContent=retentionTrendSection()+rightsCohortOverview(data,"retention")+"<details class='card report-section'><summary>查看各产品 T1–T12 留存明细</summary>"+retentionSection()+"</details>";
      }else if(section==="profit"&&showsProfit(type)){
        sectionContent="<div class='kpis fixed-kpis'><article class='card kpi'><div class='kpi-label'>最新日期总利润</div><div class='kpi-value "+(daily.profit<0?"negative":"positive")+"'>"+number(daily.profit,false)+"</div><div class='kpi-note'>"+escapeHtml(daily.latestPeriod)+" · 全部有效渠道</div></article><article class='card kpi'><div class='kpi-label'>当月累计利润</div><div class='kpi-value "+(monthly.profit<0?"negative":"positive")+"'>"+number(monthly.profit,false)+"</div><div class='kpi-note'>"+escapeHtml(monthly.latestPeriod)+" · 有效利润明细汇总</div></article></div>"+dailyTrendSection("profit")+currentMonthDailyTable();
      }
      function syncTimeLabel(value){if(!value)return daily.latestPeriod;var parsed=new Date(value);if(Number.isNaN(parsed.getTime()))return value.replace("T"," ").slice(0,19);return syncTimeFormat.format(parsed).replace(/\//g,"-");}
      var sourceSummary="数据更新至 "+escapeHtml(syncTimeLabel(data.syncUpdatedAt))+" · 已加载 "+number(data.uploadFileCount||1,false)+" 份文件";
      var duplicateText=data.skippedDuplicateRowCount?"，已剔除 "+number(data.skippedDuplicateRowCount,false)+" 行重复":"，未发现重复明细";
      var scope=data.channelScope||{},filterText=scope.enabled?"白名单 "+number(scope.channelCount||0,false)+" 个，未纳入 "+number((scope.unlistedChannelRows||0)+(scope.missingChannelRows||0),false)+" 行":"未启用额外渠道过滤";
      var deferredText=data.cutoffExcludedRows?"今天及未来日期暂缓 "+number(data.cutoffExcludedRows,false)+" 行":"无待处理的未来日期数据";
      var detailGrid="<div class='footer-details-grid'><div class='footer-detail-item'><strong>纳入统计</strong>"+number(data.quality.validRows,false)+" 行"+duplicateText+"</div><div class='footer-detail-item'><strong>规则过滤</strong>"+filterText+"</div><div class='footer-detail-item'><strong>暂缓说明</strong>"+deferredText+"</div></div><div class='footer-detail-note'>"+sourceNote+"</div>";
      state.sourceDetailsHtml=detailGrid;
      var amountWarning=data.quality.amountSourceWarning||'';
      if(data.quality.invalidAmountRows)amountWarning+=' 有 '+number(data.quality.invalidAmountRows,false)+' 条金额缺失或无效，当前金额汇总不完整。';
      var retentionQuality=(data.retention||{}).quality||{},retentionWarning=retentionQuality.monthConflictRows?'<article class="card" role="alert"><strong style="color:#b45309">'+number(retentionQuality.monthConflictRows,false)+' 条留存月份待核对，未计入留存率</strong><p>原始数据已保存，正常新增和留存照常统计。</p><details><summary>查看具体工作表和办理时间（最多20条）</summary>'+rightsImportIssuesTable(retentionQuality.monthConflictSamples)+'</details></article>':'';
      body.innerHTML=retentionWarning+(amountWarning?"<div class='card warning-badge' role='alert'>"+escapeHtml(amountWarning)+"</div>":"")+sectionContent+"<div class='source-status-bar'><span class='source-sync-copy'><span class='source-status'></span><strong>"+sourceSummary+"</strong></span><button class='source-details-btn' type='button' data-open-source-details>查看同步详情 →</button></div>";
      if($("sourceDetailsModal").classList.contains("show"))$("sourceDetailsContent").innerHTML=state.sourceDetailsHtml;
      if(type==="manager_topup"){
        var citySelect=$("managerCityFilter");
        if(citySelect)(data.managerCities||[]).forEach(function(city){var option=document.createElement('option');option.value=city;option.textContent=city;option.selected=city===selectedCity;citySelect.appendChild(option);});
      }
      requestAnimationFrame(function(){
        drawFixedDailyTrend();
        drawQinghaiYearAmountTrend();
        var refundCanvas=document.getElementById("refundTrendChart");
        if(refundCanvas){var refundByMonth={};(data.refunds.rows||[]).forEach(function(row){refundByMonth[row.month]=(refundByMonth[row.month]||0)+(Number(row.amount)||0);});var refundRows=Object.keys(refundByMonth).sort().map(function(month,index,months){var previous=index?refundByMonth[months[index-1]]:null,value=refundByMonth[month];return {period:month,fullPeriod:month,value:value,rate:previous?((value-previous)/Math.abs(previous)):null};});drawLine(refundCanvas,refundRows);}

      });
    }
    function processRefundReview(button){
          var data=state.fixedDashboards[state.fixedType];var row=((data.refunds||{}).audit.rows||[]).find(function(r){return r.auditKey===button.dataset.refundProcess;}),resolved=!!(row.review&&row.review.resolved);
          var dialog=document.createElement('dialog');dialog.className='manual-dialog';
          dialog.innerHTML='<h3>'+(resolved?'撤销核对处理':'处理待核对记录')+'</h3><p>'+escapeHtml(row.product)+' · '+escapeHtml(row.phone||'号码无效')+'</p><p>仅更新核对状态，不更改退费金额或匹配结果。明细变化后需要重新核对。</p><form><label>核对备注<textarea required maxlength="1000" rows="4" style="width:100%" placeholder="填写核实依据或撤销原因"></textarea></label><p class="review-error" style="color:var(--danger-strong)"></p><div class="manual-actions"><button type="button" class="review-cancel">取消</button><button type="submit">'+(resolved?'撤销处理':'确认已核实')+'</button></div></form>';
          document.body.appendChild(dialog);dialog.showModal();dialog.querySelector('.review-cancel').onclick=function(){dialog.close();};dialog.addEventListener('close',function(){dialog.remove();},{once:true});
          dialog.querySelector('form').onsubmit=async function(event){event.preventDefault();var submit=dialog.querySelector('[type=submit]');submit.disabled=true;try{
            await api('/api/refund-review',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({auditKey:row.auditKey,resolved:!resolved,note:dialog.querySelector('textarea').value})});
            invalidateFixedDashboardCache();await refreshFixedDashboards();dialog.close();toast(resolved?'已恢复为待核对':'已标记为已核实');
          }catch(error){dialog.querySelector('.review-error').textContent=error.message;}finally{submit.disabled=false;}};

    }
    async function refreshDatasets() {
      try {
        var results=await Promise.all([api("/api/datasets"),api("/api/monthly-datasets")]);
        state.datasets=results[0].datasets;
        state.monthlyGroups=results[1].groups||[];
        var existing={};state.monthlyGroups.forEach(function(group){existing[group.groupId]=true;});
        Object.keys(state.historySelectedGroups).forEach(function(key){if(!existing[key])delete state.historySelectedGroups[key];});
        renderHistoryDatasets();
      } catch (error) { toast("读取保存记录失败：" + error.message, true); }
    }
    async function loadSavedDataset(selectedId) {
      var datasetId = typeof selectedId === "string" ? selectedId : "";
      if (!datasetId) { toast("请选择一份已保存的数据", true); return; }
      showLoading(true);
      try { loadDataset(await api("/api/dataset?id=" + encodeURIComponent(datasetId))); }
      catch (error) { toast(error.message, true); }
      finally { showLoading(false); }
    }
    async function refreshHistory() {
      try {
        var data = await api("/api/history");
        state.history=data.history;
        var list = $("historyList");
        if (!data.history.length) { list.innerHTML = "<div class='quality'>还没有统计记录</div>"; renderHistoryAnalyses(); return; }
        list.innerHTML = data.history.slice(0, 12).map(function(item) {
          var grainName = {day:"按天",month:"按月",quarter:"按季度",year:"按年"}[item.config.grain] || item.config.grain;
          var itemLabel=item.config.businessType?businessLabel(item.config.businessType)+"报表":metricLabel(item.config.metricColumn)+"统计";
          return "<div class='history-item'><div><strong>" + escapeHtml(item.fileName) + " · " + escapeHtml(itemLabel) + "</strong><span>" + grainName + " · " + escapeHtml(item.summary.latestPeriod) + " · " + escapeHtml(item.createdAt.replace("T", " ").slice(0, 16)) + "</span></div><div class='history-value'>" + number(item.summary.value, true) + "<br><span>同比 " + trend(item.summary.yoyRate) + "</span></div></div>";
        }).join("");
        renderHistoryAnalyses();
      } catch (error) { toast("读取统计记录失败：" + error.message, true); }
    }
    function renderHistoryDatasets(){
      if(!$("historyDatasetTable"))return;
      function matches(group){
        var query=state.historySearch.trim().toLowerCase(),date=(group.latestCreatedAt||"").slice(0,10);
        var names=(group.originalFileNames||[]).concat(group.storageNames||[]).join(" ").toLowerCase();
        if(query&&names.indexOf(query)<0&&businessLabel(group.businessType).toLowerCase().indexOf(query)<0&&group.month.indexOf(query)<0)return false;
        if(state.historyDateFrom&&date<state.historyDateFrom)return false;
        if(state.historyDateTo&&date>state.historyDateTo)return false;
        if(state.historyFormat&&(group.formats||[]).indexOf(state.historyFormat)<0)return false;
        return true;
      }
      function bytes(value){if(!value)return "旧数据未记录";var units=["B","KB","MB","GB"],size=Number(value),index=0;while(size>=1024&&index<units.length-1){size/=1024;index++;}return size.toFixed(index?1:0)+" "+units[index];}
      function namesCell(names,fallback){names=names||[];var first=names[0]||fallback,rest=names.length>1?" +"+(names.length-1)+" 个":"";return "<span title='"+escapeHtml(names.join("\n"))+"'>"+escapeHtml(first)+escapeHtml(rest)+"</span>";}
      var filtered=(state.monthlyGroups||[]).filter(matches),pages=Math.max(1,Math.ceil(filtered.length/state.historyPageSize));state.historyPage=Math.min(state.historyPage,pages);
      var start=(state.historyPage-1)*state.historyPageSize,pageRows=filtered.slice(start,start+state.historyPageSize),allChecked=pageRows.length&&pageRows.every(function(group){return state.historySelectedGroups[group.groupId];});
      var html="<thead><tr><th><input id='historySelectAll' type='checkbox' aria-label='全选当前页' "+(allChecked?"checked":"")+"></th><th>数据月份</th><th>业务类型</th><th>原始文件名</th><th>解析文件名</th><th class='num'>文件大小</th><th class='num'>合并行数</th><th>最后保存</th><th>状态</th><th>操作</th></tr></thead><tbody>";
      html+=pageRows.length?pageRows.map(function(group){var current=state.activeMonthlyGroup===group.groupId||(group.datasetIds||[]).indexOf(state.datasetId)>=0;return "<tr><td><input type='checkbox' data-monthly-select='"+escapeHtml(group.groupId)+"' "+(state.historySelectedGroups[group.groupId]?"checked":"")+" aria-label='选择 "+escapeHtml(group.month)+"'></td><td><strong>"+escapeHtml(group.month)+"</strong>"+(current?"<span class='current-tag'>当前加载</span>":"")+"</td><td>"+escapeHtml(businessLabel(group.businessType))+"</td><td><div class='dataset-name'>"+namesCell(group.originalFileNames,"未命名")+"<span>共 "+number(group.sourceFileCount,false)+" 份每日文件</span></div></td><td><div class='dataset-name'>"+namesCell(group.storageNames,"—")+"</div></td><td class='num'>"+bytes(group.fileSize)+"</td><td class='num'>"+number(group.rowCount,false)+"</td><td>"+escapeHtml((group.latestCreatedAt||"").replace("T"," ").slice(0,16))+"</td><td><span class='status-tag "+group.status+"'>"+(group.status==="archived"?"历史数据":"可用")+"</span></td><td><div class='inline-actions'><button class='inline-btn' data-open-monthly='"+escapeHtml(group.groupId)+"'>▣ 查看月度看板</button><button class='inline-btn danger' data-confirm-group-delete='"+escapeHtml(group.groupId)+"'>删除</button></div></td></tr>";}).join(""):"<tr><td colspan='10'><div class='history-empty'><strong>没有符合条件的月度数据</strong><span>调整搜索或筛选条件，或先导入前一天的业务文件。</span></div></td></tr>";
      $("historyDatasetTable").innerHTML=html+"</tbody>";
      $("historyBulkDeleteBtn").disabled=!Object.keys(state.historySelectedGroups).some(function(key){return state.historySelectedGroups[key];});
      $("historyPagination").innerHTML="<span>共 "+filtered.length+" 个月度包 · 第 "+state.historyPage+" / "+pages+" 页</span><select id='historyPageSize' aria-label='每页条数'><option value='10' "+(state.historyPageSize===10?"selected":"")+">10 条/页</option><option value='20' "+(state.historyPageSize===20?"selected":"")+">20 条/页</option></select><button data-history-page='"+(state.historyPage-1)+"' "+(state.historyPage<=1?"disabled":"")+" aria-label='上一页'>‹</button><button data-history-page='"+(state.historyPage+1)+"' "+(state.historyPage>=pages?"disabled":"")+" aria-label='下一页'>›</button>";
    }
    async function openMonthlyGroup(groupId){
      var group=(state.monthlyGroups||[]).find(function(item){return item.groupId===groupId;});if(!group)return;
      state.activeMonthlyGroup=groupId;state.fixedType=group.businessType==="topup_total"?"micro_topup":["rights_retention","rights_refund"].includes(group.businessType)?"rights_product":group.businessType;state.fixedYear=group.month.slice(0,4);state.fixedSection="month";switchView("analysis");await refreshFixedDashboards();
    }
    async function deleteMonthlyGroups(groupIds){
      var groups=(state.monthlyGroups||[]).filter(function(group){return groupIds.indexOf(group.groupId)>=0;}),ids=Array.from(new Set(groups.flatMap(function(group){return group.datasetIds||[];})));if(!ids.length)return;
      var affected=(state.monthlyGroups||[]).filter(function(group){return groupIds.indexOf(group.groupId)<0&&(group.datasetIds||[]).some(function(id){return ids.indexOf(id)>=0;});});
      if(affected.length&&!window.confirm("这些文件还包含："+affected.map(function(group){return group.month+" "+businessLabel(group.businessType);}).join("、")+"。继续会一并删除这些文件中的其他月份数据，是否继续？"))return;
      showLoading(true);
      try{
        await api("/api/datasets/delete",{method:"POST",body:JSON.stringify({datasetIds:ids})});
        invalidateFixedDashboardCache();
        if(ids.indexOf(state.datasetId)>=0){state.datasetId=null;state.schema=null;state.result=null;$("datasetPill").style.display="none";$("config").style.display="none";}
        groupIds.forEach(function(key){delete state.historySelectedGroups[key];});
        await Promise.all([refreshDatasets(),refreshHistory(),refreshFixedDashboards()]);
        toast("已删除 "+ids.length+" 份原始文件，删除前备份已保存");
      }catch(error){toast("删除失败："+error.message,true);}
      finally{showLoading(false);}
    }
    function renderHistoryAnalyses(){
      if(!$("historyAnalysisTable"))return;
      var html="<thead><tr><th>数据来源</th><th>统计类型</th><th>周期</th><th>最新期间</th><th class='num'>统计值</th><th>生成时间</th></tr></thead><tbody>";
      html+=(state.history||[]).length?(state.history||[]).map(function(item){var type=item.config.businessType?businessLabel(item.config.businessType)+"报表":metricLabel(item.config.metricColumn)+"统计";var grain={day:"按天",month:"按月",quarter:"季度",year:"年度"}[item.config.grain]||item.config.grain;return "<tr><td>"+escapeHtml(item.fileName)+"</td><td>"+escapeHtml(type)+"</td><td>"+escapeHtml(grain)+"</td><td>"+escapeHtml(item.summary.latestPeriod)+"</td><td class='num'>"+number(item.summary.value,false)+"</td><td>"+escapeHtml(item.createdAt.replace("T"," ").slice(0,16))+"</td></tr>";}).join(""):"<tr><td colspan='6'><div class='history-empty'><strong>暂无统计与报表记录</strong><span>生成一次分析后，记录会自动保存在这里。</span></div></td></tr>";
      $("historyAnalysisTable").innerHTML=html+"</tbody>";
    }

    var savedSidebarState=localStorage.getItem("dashboardSidebarCollapsed");
    updateSystemClock();
    setInterval(updateSystemClock,1000);
    if(savedSidebarState!==null)setSidebarCollapsed(savedSidebarState==="1",false);
    function updateFixedRegion(kind){
      var view=fixedPartialView;
      if(view&&view.type===state.fixedType&&view.section===state.fixedSection&&view.data===state.fixedDashboards[state.fixedType]&&view.update(kind))return;
      renderFixedDashboard();
    }
    function bindFixedDashboardEvents(){
      var body=$('fixedDashboardBody');
      body.addEventListener('click',function(event){
        var channelRow=event.target.closest('.channel-total-row');
        if(channelRow&&!event.target.closest('button,a,input,select')){var toggle=channelRow.querySelector('[data-rights-channel]');if(toggle){toggle.click();return;}}
        var button=event.target.closest('button');if(!button||!body.contains(button)||button.disabled)return;
        if(button.hasAttribute('data-open-source-details')){openSourceDetails();return;}
        if(button.hasAttribute('data-refund-process')){processRefundReview(button);return;}
        if(button.hasAttribute('data-refund-row')){
          var detail=$(button.dataset.refundRow),expanded=button.getAttribute('aria-expanded')==='true';
          if(detail){button.setAttribute('aria-expanded',String(!expanded));detail.hidden=expanded;state.refundExpandedRows[button.dataset.refundRow]=!expanded;}return;
        }
        if(button.hasAttribute('data-refund-audit-page')){state.refundAuditPage=Number(button.dataset.refundAuditPage);updateFixedRegion('audit');return;}
        if(button.hasAttribute('data-rights-channel')){var channel=decodeURIComponent(button.dataset.rightsChannel);state.rightsExpandedDistributors[channel]=button.getAttribute('aria-expanded')!=='true';renderFixedDashboard();return;}
        var controls=[['dailyRange','dailyDayRange',Number],['monthlyRange','monthlyMonthRange',Number],['monthlyCellMode','monthlyCellMode',String],['retentionRange','retentionStageRange',Number],['rightsDailyView','rightsDailyView',String]];
        for(var item of controls){if(button.dataset[item[0]]!==undefined){state[item[1]]=item[2](button.dataset[item[0]]);updateFixedRegion(item[0]==='retentionRange'?'retention':null);return;}}
        if(button.dataset.trendMetric!==undefined){state.fixedTrendMetricByType[state.fixedType]=button.dataset.trendMetric;renderFixedDashboard();return;}
        if(button.dataset.chartScale!==undefined){state.fixedChartScaleModeByType[state.fixedType]=button.dataset.chartScale;renderFixedDashboard();}
      });
      body.addEventListener('change',function(event){
        var input=event.target;
        if(input.id==='refundAuditOnlyOver'||input.id==='refundAuditResolved'){
          state[input.id==='refundAuditOnlyOver'?'refundAuditOnlyOver':'refundAuditResolved']=input.checked;
          state.refundAuditPage=1;updateFixedRegion('audit');return;
        }
        var fields={managerCityFilter:'managerCityFilter',managerRankingCityFilter:'managerCityFilter',rightsCohortMonth:'rightsCohortMonth',rightsDailyDistributorFilter:'rightsDailyDistributorFilter',rightsDailyProductFilter:'rightsDailyProductFilter',retentionProductFilter:'retentionProductFilter'};
        if(fields[input.id]){state[fields[input.id]]=input.value;updateFixedRegion(input.id==='managerRankingCityFilter'?'ranking':input.id==='retentionProductFilter'?'retention':null);}
      });
      var timers={};
      body.addEventListener('input',function(event){
        var input=event.target,kind=input.id==='refundAuditSearch'?'audit':input.id==='managerRankingSearch'?'ranking':null;
        if(!kind)return;
        state[kind==='audit'?'refundAuditSearch':'managerSearch']=input.value;
        if(kind==='audit')state.refundAuditPage=1;
        clearTimeout(timers[kind]);
        var type=state.fixedType,section=state.fixedSection;
        timers[kind]=setTimeout(function(){if(type===state.fixedType&&section===state.fixedSection&&input.isConnected)updateFixedRegion(kind);},180);
      });
      $('fixedSubnavItems').addEventListener('click',function(event){var button=event.target.closest('[data-fixed-section]');if(button){if(window.platformWorkspace)window.platformWorkspace.beforeNavigate();state.fixedSection=button.dataset.fixedSection;renderFixedDashboard();}});
    }
    bindFixedDashboardEvents();
    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change',function(){requestAnimationFrame(function(){
      document.querySelectorAll('canvas').forEach(function(canvas){if(canvas.getClientRects().length&&canvas._themeRedraw)canvas._themeRedraw();});
    });});
    $('homeOverviewBody').addEventListener('click',function(event){var button=event.target.closest('[data-home-business]');if(button)navigateWorkspace({view:'analysis',type:button.dataset.homeBusiness,section:'overview'});});
    $('homeAnalysisBtn').addEventListener('click',function(){navigateWorkspace({view:'business'});});
    $("sidebarToggle").addEventListener("click",function(){setSidebarCollapsed(!$("analysisView").classList.contains("sidebar-collapsed"),true);});
    $("metricColumn").addEventListener("change", syncMetricMode);
    $("fileInput").addEventListener("change", function(event) { uploadFile(event.target.files[0]); });
    $("openManualEntryBtn").addEventListener("click",openManualEntry);
    $("closeManualEntryBtn").addEventListener("click",closeManualEntry);
    $("cancelManualEntryBtn").addEventListener("click",closeManualEntry);
    $("manualBusinessType").addEventListener("change",renderManualEntryFields);
    $("manualEntryForm").addEventListener("submit",saveManualEntry);
    $("manualEntryModal").addEventListener("click",function(event){if(event.target===this)closeManualEntry();});
    $("closeSourceDetailsBtn").addEventListener("click",closeSourceDetails);
    $("sourceDetailsModal").addEventListener("click",function(event){if(event.target===this)closeSourceDetails();});
    document.addEventListener("keydown",function(event){
      var manualModal=$("manualEntryModal"),sourceModal=$("sourceDetailsModal"),modal=manualModal.classList.contains("show")?manualModal:sourceModal.classList.contains("show")?sourceModal:null;
      if(!modal)return;
      if(event.key==="Escape"){manualModal.classList.contains("show")?closeManualEntry():closeSourceDetails();return;}
      if(event.key!=="Tab")return;
      var focusable=Array.from(modal.querySelectorAll("button,input,select,[tabindex]:not([tabindex='-1'])")).filter(function(node){return !node.disabled&&!node.hidden;});
      if(!focusable.length)return;
      var first=focusable[0],last=focusable[focusable.length-1];
      if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus();}
      else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus();}
    });
    function enhanceTableHeaders(root){
      if(root&&root.matches&&root.matches("th:not([scope])"))root.setAttribute("scope","col");
      (root||document).querySelectorAll("th:not([scope])").forEach(function(header){header.setAttribute("scope","col");});
    }
    enhanceTableHeaders(document);
    if(document.body)new MutationObserver(function(records){records.forEach(function(record){record.addedNodes.forEach(function(node){if(node.nodeType===1)enhanceTableHeaders(node);});});}).observe(document.body,{childList:true,subtree:true});
    $("analyzeBtn").addEventListener("click", analyzeData);
    $("exportBtn").addEventListener("click", exportCsv);
    $("globalRefreshBtn").addEventListener("click",refreshActiveData);
    $("businessGenerateBtn").addEventListener("click",async function(){this.disabled=true;this.classList.add("is-loading");try{await refreshBusinessAnalysis();}finally{this.disabled=false;this.classList.remove("is-loading");}});
    $("globalExportBtn").addEventListener("click",exportDashboardSummary);
    $("globalYearFilter").addEventListener("change",async function(){state.fixedYear=this.value;state.fixedSection="year";await refreshFixedDashboards();});
    $("tableSearch").addEventListener("input", function(){ if(state.result) renderTable(state.result.detail); });
    document.querySelectorAll(".nav-btn[data-view]").forEach(function(button){button.addEventListener("click",function(){navigateWorkspace({view:button.dataset.view});});});
    var uploadOptions=document.createElement('dialog');uploadOptions.id='uploadOptions';
    uploadOptions.style.cssText='width:min(560px,94vw);max-height:90vh;overflow:auto;padding:24px;border:1px solid #e2e8f0;border-radius:var(--radius-lg);color:var(--ink);background:var(--paper);box-shadow:0 20px 70px #0f172a33';
    uploadOptions.innerHTML='<h2 style="margin:0 0 14px">导入业务数据</h2><p style="line-height:1.7;color:var(--muted)">权益表先按状态读取：新增按时间计入当月；留存按同产品、同号码匹配此前的新增月份。留存行的时间用于确定观察月份，无时间时才使用下方选择。全部权益渠道均纳入统计。</p><div id="uploadMonthSlot" style="margin:18px 0"></div><p style="font-size:12px;color:var(--muted)">支持 CSV / TSV / XLSX，文件最大100MB；Excel逐行读取，合计最多50万条有效记录。</p><div style="display:flex;gap:10px;margin-top:20px"><button type="button" id="selectUploadFile" class="btn btn-primary">选择文件</button><button type="button" id="cancelUploadOptions" class="btn btn-secondary">取消</button></div>';
    document.body.append(uploadOptions);$('uploadMonthSlot').append($('retentionUploadMonth').closest('label'));
    $('selectUploadFile').onclick=function(){var input=$('fileInput');input.value='';input.click();};
    $('cancelUploadOptions').onclick=function(){uploadOptions.close();};
    $("topUploadBtn").addEventListener("click",function(){uploadOptions.showModal();});
    document.querySelectorAll(".category-btn").forEach(function(button){button.addEventListener("click",function(){navigateWorkspace({view:"analysis",type:button.dataset.fixedType});});});
    $("fixedYearFilter").addEventListener("change",async function(){state.fixedYear=this.value;state.fixedMonth="";await refreshFixedDashboards();});
    $("mobileBusinessSelect").addEventListener("change",function(){navigateWorkspace({view:"analysis",type:this.value});});
    var historySearchTimer;
    function applyHistoryFilters(){clearTimeout(historySearchTimer);state.historyPage=1;renderHistoryDatasets();}
    $('historyFileSearch').addEventListener('input',function(){state.historySearch=this.value;clearTimeout(historySearchTimer);historySearchTimer=setTimeout(applyHistoryFilters,180);});
    ['historyDateFrom','historyDateTo'].forEach(function(id){$(id).addEventListener('change',function(){state[id]=this.value;applyHistoryFilters();});});
    $("historyFormatFilter").addEventListener("change",function(){state.historyFormat=this.value;applyHistoryFilters();});
    async function chooseRecovery(items){
      var dialog=document.createElement("dialog");
      dialog.className="manual-dialog";
      dialog.innerHTML="<h3>恢复已删除数据</h3><p>选择删除记录，恢复关联的文件和分析记录。</p><form method='dialog'><label>删除记录<select name='backup'>"+items.map(function(item){return "<option value='"+escapeHtml(item.id)+"'>"+escapeHtml(item.created_at)+" · "+item.file_count+" 份文件</option>";}).join("")+"</select></label><div class='manual-actions'><button class='btn' value='cancel'>取消</button><button class='btn' value='restore'>确认恢复</button></div></form>";
      document.body.appendChild(dialog);dialog.showModal();
      return new Promise(function(resolve){dialog.addEventListener("close",function(){var value=dialog.returnValue==="restore"?dialog.querySelector("select").value:null;dialog.remove();resolve(value);},{once:true});});
    }
    $("restoreDeletedBtn").addEventListener("click",async function(){
      try{
        var result=await api("/api/deletion-backups"),items=result.backups||[];
        if(!items.length){toast("暂无可恢复的删除记录");return;}
        var backupId=await chooseRecovery(items);if(!backupId)return;
        var chosen=items.find(function(item){return item.id===backupId;});
        await api("/api/deletion-backups/restore",{method:"POST",body:JSON.stringify({backupId:chosen.id})});
        invalidateFixedDashboardCache();await Promise.all([refreshDatasets(),refreshHistory(),refreshFixedDashboards()]);toast("数据及分析记录已恢复");
      }catch(error){toast("恢复失败："+error.message,true);}
    });
    $("historyBulkDeleteBtn").addEventListener("click",async function(){var groupIds=Object.keys(state.historySelectedGroups).filter(function(key){return state.historySelectedGroups[key];});if(!groupIds.length)return;if(window.confirm("确定删除已选择的 "+groupIds.length+" 个月度数据包及其关联原始文件吗？删除前将保存可恢复记录。"))await deleteMonthlyGroups(groupIds);});
    $("historyView").addEventListener("change",function(event){
      if(event.target.id==="historySelectAll"){var checked=event.target.checked;$("historyDatasetTable").querySelectorAll("[data-monthly-select]").forEach(function(input){state.historySelectedGroups[input.dataset.monthlySelect]=checked;});renderHistoryDatasets();}
      else if(event.target.matches("[data-monthly-select]")){state.historySelectedGroups[event.target.dataset.monthlySelect]=event.target.checked;renderHistoryDatasets();}
      else if(event.target.id==="historyPageSize"){state.historyPageSize=Number(event.target.value);state.historyPage=1;renderHistoryDatasets();}
    });
    $("historyView").addEventListener("click",async function(event){
      var openId=event.target.dataset.openMonthly,confirmId=event.target.dataset.confirmGroupDelete,page=event.target.dataset.historyPage;
      if(openId){await openMonthlyGroup(openId);return;}
      if(confirmId){var group=(state.monthlyGroups||[]).find(function(item){return item.groupId===confirmId;}),label=group?group.month+" "+businessLabel(group.businessType):"该月度数据";if(window.confirm("确定删除“"+label+"”及其关联原始文件吗？删除前将保存可恢复记录。"))await deleteMonthlyGroups([confirmId]);return;}
      if(page){state.historyPage=Math.max(1,Number(page));renderHistoryDatasets();}
    });
    var dropzone=$("dropzone");
    ["dragenter","dragover"].forEach(function(name){dropzone.addEventListener(name,function(event){event.preventDefault();dropzone.classList.add("drag");});});
    ["dragleave","drop"].forEach(function(name){dropzone.addEventListener(name,function(event){event.preventDefault();dropzone.classList.remove("drag");});});
    dropzone.addEventListener("drop",function(event){uploadFile(event.dataTransfer.files[0]);});
    window.addEventListener("resize",function(){clearTimeout(window.resizeTimer);window.resizeTimer=setTimeout(function(){if(state.result){drawLine($("trendChart"),state.result.trend);drawBars($("breakdownChart"),state.result.breakdown.slice(0,10));}drawFixedDailyTrend();drawQinghaiYearAmountTrend();},120);});
    if (window.location.protocol === "file:") {
      toast("请双击“启动统计网站.command”启动程序，不要直接打开 index.html", true);
    } else {
      if(window.platformWorkspace)window.platformWorkspace.bind({navigate:navigateWorkspace,upload:function(){uploadOptions.showModal();}});
      else refreshFixedDashboards();
    }
