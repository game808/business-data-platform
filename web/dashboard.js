var state = {dimensions: [], fixedDashboards: {}, fixedDashboardCache: {}, fixedDashboardCacheGeneration: 0, fixedType: "rights_product", fixedYear: "", fixedMonth: "", fixedSection: "overview", fixedTrendMetricByType: {rights_product:"count",micro_topup:"amount",qinghai_topup:"amount",manager_topup:"amount"}, fixedChartScaleModeByType:{}, monthlyCellMode:"compact", managerCityFilter: "", managerSearch:"", rightsDailyDistributorFilter: "", rightsDailyProductFilter: "", rightsDailyView: "detail", rightsExpandedDistributors: {}, refundExpandedRows:{},heatmapMonthFilter:"", retentionProductFilter: "", retentionChartMonthFilter: "", retentionMonthFilter: "", retentionStageRange: 3, dailyDayRange: 7, monthlyMonthRange: 3, modalReturnFocus: null, sourceDetailsHtml:""};

    const standardNumberFormat = new Intl.NumberFormat('zh-CN', {maximumFractionDigits:2, notation:'standard'});

    const compactNumberFormat = new Intl.NumberFormat('zh-CN', {maximumFractionDigits:2, notation:'compact'});

    const signedPercentFormat = new Intl.NumberFormat('zh-CN', {style:'percent', maximumFractionDigits:2, signDisplay:'exceptZero'});

    const plainPercentFormat = new Intl.NumberFormat('zh-CN', {style:'percent', maximumFractionDigits:2});

    const integerNumberFormat = new Intl.NumberFormat('zh-CN', {maximumFractionDigits:0});

    const syncTimeFormat = new Intl.DateTimeFormat('zh-CN', {timeZone:'Asia/Shanghai', year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', second:'2-digit', hour12:false});

    function invalidateFixedDashboardCache(){
      state.fixedDashboardCache={};
      state.fixedDashboardCacheGeneration=(state.fixedDashboardCacheGeneration||0)+1;
    }

    var $ = function(id) { return document.getElementById(id); };

    function toast(message, isError) {
      var node = $("toast");
      node.textContent = message;
      node.className = "toast show" + (isError ? " error" : "");
      clearTimeout(toast.timer);
      toast.timer = setTimeout(function() { node.className = "toast"; }, 3000);
    }

    async function api(path, options) {
      if (window.location.protocol === "file:") {
        throw new Error("打开方式不正确：请双击程序目录中的“启动网页版.command”，不要直接打开网页 HTML 文件");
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

    function rightsImportIssuesTable(samples){return '<div style="overflow:auto"><table><thead><tr><th>工作表</th><th>产品</th><th>原办理时间</th><th>观察月份</th><th>待核对原因</th></tr></thead><tbody>'+(samples||[]).map(function(row){return '<tr><td>'+escapeHtml(row.sheet)+'</td><td>'+escapeHtml(row.product)+'</td><td>'+escapeHtml(row.originalTime)+'</td><td>'+escapeHtml(row.observationMonth||'未选择')+'</td><td>'+escapeHtml(row.reason)+'</td></tr>';}).join('')+'</tbody></table></div>';}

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

        async function navigateWorkspace(target){
 if(target.view&&target.view!=='analysis'){window.parent.postMessage({kind:'next:navigate',path:target.view==='configuration'?'/configuration':'/',tab:target.tab},location.origin);return;}
 if(target.year!==undefined&&(!target.year||/^\d{4}$/.test(target.year))){if(target.year!==state.fixedYear)state.fixedMonth='';state.fixedYear=target.year;}
 if(target.month===''){state.fixedMonth='';state.rightsCohortMonth='';}
 if(target.month!==undefined&&/^\d{4}-(0[1-9]|1[0-2])$/.test(target.month)){state.fixedMonth=target.month;state.fixedYear=target.month.slice(0,4);state.rightsCohortMonth=target.month;}
 if(target.section&&fixedSectionItems(state.fixedType).some(item=>item.value===target.section))state.fixedSection=target.section;
 if(typeof target.entity==='string'&&state.fixedSection==='month'){
  state.rightsDailyDistributorFilter=target.entity.slice(0,200);
  state.rightsDailyProductFilter='';
 }
 if(state.fixedSection==='refund'&&['pending','over'].includes(target.entity)){
  state.refundAuditStatus=target.entity==='over'?'over':'pending';
  state.refundAuditSearch='';
  state.refundAuditPage=1;
 }
 await refreshFixedDashboards();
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

    function setupCanvas(canvas) {
      var rect = canvas.getBoundingClientRect();
      var ratio = window.devicePixelRatio || 1;
      canvas.width = Math.max(1, rect.width * ratio);
      canvas.height = Math.max(1, rect.height * ratio);
      var ctx = canvas.getContext("2d");
      ctx.scale(ratio, ratio);
      return { ctx: ctx, width: rect.width, height: rect.height };
    }

    var dashboardSeriesColors=[
      'var(--chart-line)','var(--chart-accent)','var(--series-green)','var(--warning)',
      'color-mix(in srgb,var(--chart-line) 70%,var(--ink))',
      'color-mix(in srgb,var(--chart-accent) 70%,var(--ink))',
      'color-mix(in srgb,var(--series-green) 65%,var(--ink))',
      'color-mix(in srgb,var(--warning) 65%,var(--ink))',
      'color-mix(in srgb,var(--chart-line) 60%,var(--paper))',
      'color-mix(in srgb,var(--chart-accent) 60%,var(--paper))',
      'color-mix(in srgb,var(--series-green) 60%,var(--paper))',
      'color-mix(in srgb,var(--warning) 60%,var(--paper))'
    ];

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
      var products={};
      (rows||[]).forEach(function(row){if(!(Number(row.baseCount)>0))return;var product=String(row.product||"").trim()||"未知产品";var group=products[product]||(products[product]={base:0,stages:{}});
        for(var stage=1;stage<=12;stage++){var item=(row.stages||{})['T'+stage];if(!item||item.retentionRate==null||item.retainedCount==null)continue;group.base+=Number(row.baseCount);group.stages[stage]={base:Number(row.baseCount),retained:Number(item.retainedCount)};}
      });
      return Object.keys(products).sort().map(function(product){var group=products[product];return {product:product,points:Array.from({length:12},function(_,index){var item=group.stages[index+1];return item?{stage:index+1,value:item.retained/item.base*100,base:item.base,retained:item.retained}:null;})};});
    }

    function retentionCohortChart(rows,duration){
      var series=retentionCohortSeries(rows),colors=dashboardSeriesColors;
      var max=Math.max(100,Math.ceil(Math.max.apply(null,[0].concat(series.flatMap(function(s){return s.points.filter(Boolean).map(function(p){return p.value;});})))/20)*20),left=58,right=978,top=18,bottom=258;
      function x(stage){return left+(right-left)*(stage-1)/11;}function y(value){return bottom-(bottom-top)*value/max;}
      var svg='<svg class="retention-cohort-chart" style="--retention-duration:'+(duration===800?800:1200)+'ms" viewBox="0 0 1000 300" role="img" aria-label="各产品 T1 至 T12 留存率对比"><title>各产品留存率对比，缺失周期不连接</title>';
      for(var tick=0;tick<=5;tick++){var value=max*tick/5,py=y(value);svg+='<line x1="'+left+'" x2="'+right+'" y1="'+py+'" y2="'+py+'" class="retention-grid"/><text x="46" y="'+(py+4)+'" text-anchor="end">'+number(value,false)+'%</text>';}
      for(var t=1;t<=12;t++)svg+='<text x="'+x(t)+'" y="282" text-anchor="middle">T'+t+'</text>';
      series.forEach(function(s,index){var color=colors[index%colors.length],path='',connected=false;s.points.forEach(function(p){if(!p){connected=false;return;}path+=(connected?' L':' M')+x(p.stage)+' '+y(p.value);connected=true;});svg+='<path class="retention-animated-line" pathLength="1" d="'+path+'" fill="none" stroke="'+color+'" stroke-width="2.5"/>';
        s.points.forEach(function(p){if(!p)return;var text=s.product+' · T'+p.stage+'：'+number(p.value,false)+'%（'+number(p.retained,false)+' / '+number(p.base,false)+' 笔）';svg+='<circle class="retention-animated-point" style="--point-progress:'+((p.stage-1)/11).toFixed(4)+'" tabindex="0" cx="'+x(p.stage)+'" cy="'+y(p.value)+'" r="4" fill="'+color+'" stroke="var(--paper)" stroke-width="1.5"><title>'+escapeHtml(text)+'</title></circle>';});
      });
      return '<div class="retention-cohort-legend">'+series.map(function(s,i){return '<span><i style="background:'+colors[i%colors.length]+'"></i>'+escapeHtml(s.product)+(s.points.some(Boolean)?'':' · 待数据')+'</span>';}).join('')+'</div><div class="retention-cohort-scroll">'+svg+'</svg></div>';
    }

    var retentionMotionObserver=null;
    function startRetentionMotion(){
      if(retentionMotionObserver){retentionMotionObserver.disconnect();retentionMotionObserver=null;}
      var chart=document.querySelector('.retention-cohort-chart');
      if(!chart||window.matchMedia('(prefers-reduced-motion: reduce)').matches)return;
      chart.classList.add('retention-motion-pending');
      function play(){requestAnimationFrame(function(){requestAnimationFrame(function(){
        if(!chart.isConnected)return;
        chart.classList.remove('retention-motion-pending');chart.classList.add('retention-motion-play');
      });});}
      if(typeof IntersectionObserver==='undefined'){play();return;}
      retentionMotionObserver=new IntersectionObserver(function(entries){
        if(entries.some(function(entry){return entry.isIntersecting;})){
          retentionMotionObserver.disconnect();retentionMotionObserver=null;play();
        }
      },{threshold:.05});
      retentionMotionObserver.observe(chart);
    }

    var canvasMotionPending=new Set();
    function queueCanvasMotion(canvas,rows,draw){
      canvasMotionPending.forEach(function(item){if(!item.canvas.isConnected){item.observer.disconnect();canvasMotionPending.delete(item);}});
      if(canvas._motionFrame)cancelAnimationFrame(canvas._motionFrame);
      if(canvas._motionObserver){canvas._motionObserver.disconnect();canvasMotionPending.delete(canvas._motionObserverEntry);}
      var key=JSON.stringify([rows,canvas.dataset.metric,canvas.dataset.scaleMode]);
      if(canvas._motionKey===key||window.matchMedia('(prefers-reduced-motion: reduce)').matches){canvas._motionKey=key;draw(1);return;}
      var duration=canvas._motionKey?800:1200;canvas._motionKey=key;draw(0);
      function play(){var start;
        function tick(now){if(!canvas.isConnected)return;if(start===undefined)start=now;var progress=Math.min(1,(now-start)/duration);draw(1-Math.pow(1-progress,3));if(progress<1)canvas._motionFrame=requestAnimationFrame(tick);}
        canvas._motionFrame=requestAnimationFrame(tick);
      }
      if(typeof IntersectionObserver==='undefined'){play();return;}
      var observer=new IntersectionObserver(function(entries){if(entries.some(function(e){return e.isIntersecting;})){observer.disconnect();canvasMotionPending.delete(entry);play();}},{threshold:.05});
      var entry={canvas:canvas,observer:observer};canvas._motionObserver=observer;canvas._motionObserverEntry=entry;canvasMotionPending.add(entry);observer.observe(canvas);
    }

    function drawLine(canvas, rows) {
      var progress=arguments[2];if(progress===undefined){queueCanvasMotion(canvas,rows,function(p){drawLine(canvas,rows,p);});return;}
      canvas._themeRedraw=function(){drawLine(canvas,rows,1);};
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
      ctx.save();ctx.beginPath();ctx.rect(pad.l-5,pad.t-5,(w-pad.l-pad.r+10)*progress,h-pad.t-pad.b+10);ctx.clip();
      traceSmoothLine(ctx,points);if(points.length){ctx.lineTo(points[points.length-1].x,h-pad.b);ctx.lineTo(points[0].x,h-pad.b);ctx.closePath();ctx.fillStyle=gradient;ctx.fill();}
      traceSmoothLine(ctx,points);ctx.strokeStyle=chartAccent;ctx.lineWidth=2.5;ctx.lineJoin="round";ctx.lineCap="round";ctx.stroke();
      points.forEach(function(point){ctx.beginPath();ctx.arc(point.x,point.y,3.2,0,Math.PI*2);ctx.fillStyle=chartAccent;ctx.fill();ctx.lineWidth=1.5;ctx.strokeStyle="#fff";ctx.stroke();});
      ctx.restore();
      var labelEvery=Math.max(1,Math.ceil(rows.length/7));
      points.forEach(function(point,index){
        ctx.strokeStyle=chartGrid;ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(point.x,h-pad.b);ctx.lineTo(point.x,h-pad.b+4);ctx.stroke();
        if(index===0||index===rows.length-1||index%labelEvery===0){ctx.fillStyle=chartText;ctx.textAlign=index===0?"left":index===rows.length-1?"right":"center";ctx.fillText(point.row.period,point.x,h-13);}
      });
      var oldPeak=canvas.parentElement.querySelector(".chart-peak-label");if(oldPeak)oldPeak.remove();
      if(isOutlier&&progress===1){
        var peakIndex=values.indexOf(rawMax),peak=points[peakIndex],peakLabel=document.createElement("div");peakLabel.className="chart-peak-label";peakLabel.textContent=(focusMode?"峰值已折叠 · ":"峰值 · ")+number(rawMax,false)+" "+(canvas.dataset.unit||"");peakLabel.style.left=Math.max(86,Math.min(w-86,peak.x))+"px";peakLabel.style.top=Math.max(23,peak.y+5)+"px";canvas.parentElement.appendChild(peakLabel);
      }
      ctx.textAlign="left";canvas._chartPoints=points;bindChartTooltip(canvas);
    }

    function drawComparisonLine(canvas,rows){
      var progress=arguments[2];if(progress===undefined){queueCanvasMotion(canvas,rows,function(p){drawComparisonLine(canvas,rows,p);});return;}
      canvas._themeRedraw=function(){drawComparisonLine(canvas,rows,1);};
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
      ctx.save();ctx.beginPath();ctx.rect(pad.l-5,pad.t-5,(w-pad.l-pad.r+10)*progress,h-pad.t-pad.b+10);ctx.clip();
      traceSmoothLine(ctx,primaryPoints);if(primaryPoints.length){ctx.lineTo(primaryPoints[primaryPoints.length-1].x,h-pad.b);ctx.lineTo(primaryPoints[0].x,h-pad.b);ctx.closePath();ctx.fillStyle=gradient;ctx.fill();}
      [[primaryPoints,primaryColor],[secondaryPoints,secondaryColor]].forEach(function(series){
        traceSmoothLine(ctx,series[0]);ctx.strokeStyle=series[1];ctx.lineWidth=2.5;ctx.lineJoin="round";ctx.lineCap="round";ctx.stroke();
        series[0].forEach(function(point){ctx.beginPath();ctx.arc(point.x,point.y,3.1,0,Math.PI*2);ctx.fillStyle=series[1];ctx.fill();ctx.lineWidth=1.4;ctx.strokeStyle="#fff";ctx.stroke();});
      });
      ctx.restore();
      var labelEvery=Math.max(1,Math.ceil(rows.length/7));
      primaryPoints.forEach(function(point,index){
        ctx.strokeStyle=chartGrid;ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(point.x,h-pad.b);ctx.lineTo(point.x,h-pad.b+4);ctx.stroke();
        if(index===0||index===rows.length-1||index%labelEvery===0){ctx.fillStyle=chartText;ctx.textAlign=index===0?"left":index===rows.length-1?"right":"center";ctx.fillText(point.row.period,point.x,h-13);}
      });
      var oldPeak=canvas.parentElement.querySelector(".chart-peak-label");if(oldPeak)oldPeak.remove();
      if(isOutlier&&progress===1){var peakIndex=primaryValues.indexOf(rawMax),peak=primaryPoints[peakIndex],peakLabel=document.createElement("div");peakLabel.className="chart-peak-label";peakLabel.textContent=(focusMode?"办理峰值已折叠 · ":"办理峰值 · ")+number(rawMax,false)+" 笔";peakLabel.style.left=Math.max(86,Math.min(w-86,peak.x))+"px";peakLabel.style.top=Math.max(23,peak.y+5)+"px";canvas.parentElement.appendChild(peakLabel);}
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

    function escapeHtml(text) { return String(text==null?'':text).replace(/[&<>"']/g,function(character){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character];}); }


    function businessLabel(type) {
      return {topup_total:"话费总表（自动分配）",rights_product:"权益产品",rights_refund:"权益产品退费登记",rights_retention:"权益产品留存数据",micro_topup:"小额话费",qinghai_topup:"青海话费",manager_topup:"客户经理话费"}[type] || type;
    }

    function isTopupType(type){return type==="micro_topup"||type==="qinghai_topup";}

    function showsProfit(type){return type==="micro_topup";}

    function channelScopeNote(scope){var dimension=scope&&scope.dimensionLabel||"渠道",label=scope&&scope.scopeLabel||"固定渠道白名单";return scope&&scope.enabled?" · "+label+" "+scope.channelCount+" 个 · 范围外未纳入 "+number(scope.unlistedChannelRows||0,false)+" 行 · "+dimension+"为空未纳入 "+number(scope.missingChannelRows||0,false)+" 行（原始数据保留）":"";}

    function fixedPrimary(summary,type){return type==="rights_product"?summary.count:summary.amount;}

    function fixedPeriodRate(summary,type){return type==="rights_product"?summary.countPeriodRate:summary.amountPeriodRate;}

    function fixedYoyRate(summary,type){return type==="rights_product"?summary.countYoyRate:summary.amountYoyRate;}

    var fixedDashboardRequest=0;

    function syncGlobalYearFilter(data){
      var select=$("globalYearFilter");
      if(!select)return;
      var years=data?(data.availableYears||[data.displayYear]).slice().sort(function(a,b){return Number(b)-Number(a);}):[];
      select.innerHTML=years.length?years.map(function(year){return "<option value='"+escapeHtml(String(year))+"'>"+escapeHtml(String(year))+" 年</option>";}).join(""):"<option value=''>暂无数据</option>";
      select.disabled=!years.length;
      if(years.length)select.value=String(state.fixedYear||data.displayYear||years[0]);
    }

        async function refreshActiveData(){var button=$('globalRefreshBtn');button.disabled=true;try{invalidateFixedDashboardCache();await refreshFixedDashboards();}catch(error){toast('刷新失败：'+error.message,true);}finally{button.disabled=false;}}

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
        var annual=state.fixedSection==='year';
        var summaries=annual?[["当年累计",data.yearly]]:[["最新业务日",data.daily],["当月累计",data.monthly]];
        summaries.forEach(function(item){
          var summary=item[1],periodRate=data.businessType==="rights_product"?summary.countPeriodRate:summary.amountPeriodRate,yoyRate=data.businessType==="rights_product"?summary.countYoyRate:summary.amountYoyRate;
          rows.push([businessLabel(data.businessType),item[0],summary.latestPeriod,summary.count,summary.amount,summary.profit,periodRate==null?"":percent(periodRate),yoyRate==null?"":percent(yoyRate)]);
        });
        var blob=new Blob(["\ufeff"+rows.map(function(row){return row.map(csvCell).join(",");}).join("\n")],{type:"text/csv;charset=utf-8"});
        await window.platformDownloadBlob(blob,businessLabel(data.businessType)+"_看板摘要_"+(annual?data.yearly.latestPeriod:data.monthly.latestPeriod)+".csv");toast("摘要已交给浏览器下载");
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
        renderFixedDashboard();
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
       if(type!=="rights_product")return [{value:"month",label:"月度明细"},{value:"year",label:"年度趋势"}];
       return [{value:"overview",label:"月度概览"},{value:"month",label:"月度明细"},{value:"year",label:"年度趋势"},{value:"refund",label:"退费核对"},{value:"retention",label:"留存分析"},{value:"profit",label:"利润预估"}];
     }

    function renderFixedSubnav(data){
      var nav=$("fixedSubnavItems"),items=fixedSectionItems(state.fixedType);
      if(!items.some(function(item){return item.value===state.fixedSection;}))state.fixedSection=items[0].value;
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
      var heading=refundMode?"山西产品退费情况":"全部产品留存";
      var note=refundMode?"原办理量固定为分母 · M1 为办理当月、M2 为次月 · M1–M12 分月退费率直接列出，便于横向对比月度变化 · 展开查看渠道及分月明细":"全部产品直接展示 · 暂无数据以 — 标示";
      var displayRows=refundMode?rows.filter(function(row){return row.product.startsWith("山西");}):rows;
      var stageColumns=[];
      displayRows.forEach(function(row){(row.refundStages||[]).forEach(function(stage){var seq=parseInt(String(stage.stage||"").replace(/[^0-9]/g,""),10);if(!isNaN(seq)&&seq>0&&stage.status!=="not_due"&&stageColumns.indexOf(seq)<0)stageColumns.push(seq);});});
      stageColumns.sort(function(left,right){return left-right;});
      var detailColspan=5+stageColumns.length;
      function stageSeq(stage){return parseInt(String(stage&&stage.stage||"").replace(/[^0-9]/g,""),10);}
      function stageRateCell(row,seq){
        var stage=(row.refundStages||[]).find(function(item){return stageSeq(item)===seq;});
        if(!stage)return "<td class='num'><span class='empty-value' title='该月龄暂无办理周期'>—</span></td>";
        if(stage.status==="not_due")return "<td class='num'><span class='empty-value' title='该月龄尚未到期'>—</span></td>";
        if(stage.refundRate==null)return "<td class='num'>待核对</td>";
        var issueText=(stage.issues||[]).join("；");
        return "<td class='num' title='"+escapeHtml(String(stage.refundMonth||"")+(issueText?" · "+issueText:""))+"'>"+plainPercent(stage.refundRate)+"</td>";
      }
      function refundRegistrationInfo(item){return item.refundPhoneCount==null?"":"<small class='muted'>涉及 "+number(item.refundPhoneCount,false)+" 个号码 · 追加登记 "+number(item.supplementRegistrationCount||0,false)+" 笔</small>";}
      function stageIssues(stage){return (stage.issues||[]).map(function(issue){return "<span class='warning-badge'>⚠ "+escapeHtml(issue)+"</span>";}).join("");}
      function stageDetail(row,index){
        var stages=row.refundStages||[],detailId="refundStageDetail"+index;
        var body=stages.map(function(stage){var pending=stage.status==="not_due";return "<tr><td><strong>"+stage.stage+"</strong></td><td>"+escapeHtml(stage.refundMonth)+"</td><td class='num'>"+(pending?"—":number(stage.refundCount,false)+" 笔"+refundRegistrationInfo(stage))+"</td><td class='num'>"+(pending?"—":plainPercent(stage.refundRate||0))+"</td><td class='num'>"+(pending?"—":number(stage.refundAmount||0,false)+" 元")+"</td><td class='num'>"+(pending?"—":plainPercent(stage.cumulativeRefundRate||0))+"</td><td>"+(pending?"<span class='stage-status pending'>未到期</span>":stage.issues&&stage.issues.length?stageIssues(stage):"<span class='stage-status'>已统计</span>")+"</td></tr>";}).join("");
        var channels=row.refundChannels||[],channelPending=row.refundCount==null;
        var channelBody=channels.length?channels.map(function(channel){var issueText=(channel.issues||[]).join("；"),status=issueText?"<span class='warning-badge' title='"+escapeHtml(issueText)+"'>⚠ 待核对</span>":channelPending?"<span class='stage-status pending'>未到期</span>":"<span class='stage-status'>已统计</span>";return "<tr><td>"+escapeHtml(channel.channel||"未填写渠道")+"</td><td class='num'>"+number(channel.bookingCount||0,false)+" 笔</td><td class='num'>"+(channelPending?"—":number(channel.refundCount||0,false)+" 笔"+refundRegistrationInfo(channel))+"</td><td class='num'>"+(channelPending?"—":channel.refundRate==null?"待核对":plainPercent(channel.refundRate))+"</td><td class='num'>"+(channelPending?"—":number(channel.refundAmount||0,false)+" 元")+"</td><td>"+status+"</td></tr>";}).join(""):"<tr><td colspan='6' class='quality'>原办理数据中暂无可匹配的渠道信息</td></tr>";
        var channelTable="<section class='refund-detail-section'><div class='refund-detail-heading'><strong>各渠道退费明细</strong><span>办理量按手机号去重；退费率按登记笔数计算。号码数单列，追加登记仍全部计入</span></div><div class='table-scroll'><table class='refund-channel-table'><thead><tr><th>渠道名称</th><th class='num'>原办理量</th><th class='num'>累计退费笔数</th><th class='num'>累计退费率</th><th class='num'>累计退费金额</th><th>状态</th></tr></thead><tbody>"+channelBody+"</tbody></table></div></section>";
        var stageTable="<section class='refund-detail-section'><div class='refund-detail-heading'><strong>M1–M12 分月退费明细</strong><span>M1＝办理当月，M2＝办理次月，各月均除以原办理量</span></div><div class='table-scroll'><table><thead><tr><th>月龄</th><th>退费月份</th><th class='num'>当月退费笔数</th><th class='num'>当月退费率</th><th class='num'>当月退费金额</th><th class='num'>累计退费率</th><th>状态</th></tr></thead><tbody>"+body+"</tbody></table></div></section>";
        return "<tr class='refund-detail-row' id='"+detailId+"' "+(state.refundExpandedRows[detailId]?"":"hidden")+"><td colspan='"+detailColspan+"'><div class='refund-stage-panel'>"+channelTable+stageTable+"</div></td></tr>";
      }
      function refundHeatmap(refundRows){
        var headers=Array.from({length:12},function(_,index){var caption=index===0?"<small>办理当月</small>":index===1?"<small>次月</small>":"";return "<th>M"+(index+1)+caption+"</th>";}).join("");
        var cohorts=Array.from(new Set(refundRows.map(function(row){return row.cohortMonth;}).filter(Boolean))).sort().reverse();
        var active=state.heatmapMonthFilter&&cohorts.indexOf(state.heatmapMonthFilter)>=0?state.heatmapMonthFilter:"";
        var visible=active?refundRows.filter(function(row){return row.cohortMonth===active;}):refundRows;
        var filter="<label class='refund-heatmap-filter'><span>办理月份</span><select id='heatmapMonthFilter' aria-label='热力矩阵办理月份筛选'><option value=''>全部</option>"+cohorts.map(function(month){return "<option value='"+escapeHtml(month)+"' "+(month===active?"selected":"")+">"+escapeHtml(month)+"</option>";}).join("")+"</select></label>";
        var heatRows=visible.length?visible.map(function(row){return "<tr><td><strong>"+escapeHtml(String(row.product||"").trim()||"未知产品")+"</strong><small>"+escapeHtml(row.cohortMonth||"")+"</small></td>"+(row.refundStages||[]).map(function(stage){if(stage.status==="not_due")return "<td class='refund-heat-cell pending'><strong>未到期</strong><small>"+escapeHtml(stage.refundMonth)+"</small></td>";var intensity=Math.min(.32,.04+(stage.refundRate||0)*2.4),issueText=(stage.issues||[]).join("；");return "<td class='refund-heat-cell' style='--heat:"+intensity.toFixed(3)+"'><strong>"+plainPercent(stage.refundRate||0)+"</strong><small>"+escapeHtml(stage.refundMonth)+"</small><small class='refund-heat-amount'>"+number(stage.refundAmount||0,false)+" 元</small>"+(issueText?"<span class='heat-warning' title='"+escapeHtml(issueText)+"' aria-label='"+escapeHtml(issueText)+"'>!</span>":"")+"</td>";}).join("")+"</tr>";}).join(""):"<tr><td colspan='13' class='quality'>该办理月份暂无退费周期数据</td></tr>";
        return "<section class='refund-heatmap'><div class='refund-heatmap-head'><div class='refund-heatmap-title'><strong>M1–M12 退费热力矩阵</strong><span>M1 为办理当月；每格退费率均使用该产品原办理量作为固定分母；未到期不等同于零退费</span></div>"+filter+"</div><div class='table-scroll'><table><thead><tr><th>产品名称 / 办理月份</th>"+headers+"</tr></thead><tbody>"+heatRows+"</tbody></table></div></section>";
      }
      var table;
      if(refundMode){
        var stageHeaders=stageColumns.map(function(seq){return "<th class='num' title='M"+seq+"退费率＝该月龄退费笔数÷原办理量'>M"+seq+"</th>";}).join("");
        var refundBody=displayRows.map(function(row,index){var detailId="refundStageDetail"+index,expanded=!!state.refundExpandedRows[detailId],amountText=row.refundAmount==null?"待导入":number(row.refundAmount,false)+" 元";return "<tr><td><button class='refund-row-toggle' type='button' data-refund-row='"+detailId+"' aria-controls='"+detailId+"' aria-expanded='"+expanded+"'>"+escapeHtml(String(row.product||"").trim()||"未知产品")+"</button></td><td>"+escapeHtml(row.cohortMonth)+"</td><td class='num'>"+number(row.bookingCount,false)+" 笔</td>"+stageColumns.map(function(seq){return stageRateCell(row,seq);}).join("")+"<td class='num'>"+refundValue(row,"refundRate")+"</td><td class='num'>"+amountText+"</td></tr>"+stageDetail(row,index);}).join("");
        table="<div class='table-scroll'><table class='cohort-table'><thead><tr><th>产品名称</th><th>办理月份</th><th class='num'>原办理量</th>"+stageHeaders+"<th class='num'>累计退费率</th><th class='num'>累计退费金额</th></tr></thead><tbody>"+refundBody+"</tbody></table></div>"+refundHeatmap(displayRows);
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

    function rightsProductComparison(data){
      var rows=data.entityMonthlyRows||[],names=Array.from(new Set(rows.map(function(r){return r.entity;}))).sort(),colors=dashboardSeriesColors;
      var selected=(state.rightsYearProducts||names.slice(0,3)).filter(function(n){return names.includes(n);}),year=data.displayYear||data.monthly.latestPeriod.slice(0,4),valid=new Set((data.monthlyRows||[]).map(function(r){return r.period;}));
      var series=selected.map(function(n){return {name:n,color:colors[names.indexOf(n)%colors.length],values:Array.from({length:12},function(_,i){var period=year+'-'+String(i+1).padStart(2,'0'),r=rows.find(function(r){return r.entity===n&&r.period===period;});return valid.has(period)&&r?Number(r.count==null?r.primary:r.count):null;})};});
      var max=Math.max.apply(null,[1].concat(series.flatMap(function(s){return s.values.filter(function(v){return v!=null;});})));
      var chart='<svg viewBox="0 0 900 200" style="width:100%;height:200px" role="img" aria-label="各产品月办理量对比">';
      [20,90,160].forEach(function(y){chart+='<line x1="32" x2="868" y1="'+y+'" y2="'+y+'" stroke="var(--line)" stroke-dasharray="3 5"/>';});
      series.forEach(function(s){var path='',connected=false,points='';s.values.forEach(function(v,i){if(v==null){connected=false;return;}var x=32+i*76,y=160-v/max*140;path+=(connected?' L':' M')+x+' '+y;connected=true;points+='<circle cx="'+x+'" cy="'+y+'" r="4" fill="'+s.color+'"><title>'+escapeHtml(s.name)+' · '+(i+1)+'月：'+number(v,false)+' 笔</title></circle>';});chart+='<path d="'+path+'" fill="none" stroke="'+s.color+'" stroke-width="2"/>'+points;});
      for(var i=0;i<12;i++)chart+='<text x="'+(32+i*76)+'" y="190" text-anchor="middle" fill="var(--muted)" font-size="12">'+(i+1)+'月</text>';
      chart+='</svg>';
      var options=names.map(function(name,i){
        var checked=selected.includes(name);
        return '<label><input type="checkbox" data-rights-year-product="'+escapeHtml(name)+'" '+(checked?'checked':'')+' '+(!checked&&selected.length>=3?'disabled':'')+'><span class="rights-year-color" style="background:'+colors[i%colors.length]+'" aria-hidden="true"></span><span>'+escapeHtml(name)+'</span></label>';
      }).join('');
      var filter=names.length?'<details class="rights-year-filter"><summary>筛选产品 ('+names.length+')</summary><div class="rights-year-legend"><p>已选 '+selected.length+' 项 · 最多选择 3 项</p>'+options+'</div></details>':'';
      return '<article class="card report-section rights-year-chart"><div class="rights-year-chart-header"><h3>产品月办理量对比</h3>'+filter+'</div>'+chart+'</article>';
    }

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
      function periodKpiStrip(summary,label,coreOnly){
        var items=[];
        items.push({label:label+"总充值额",value:number(summary.amount,false)+" 元"});
        items.push({label:label+"办理笔数",value:number(summary.count,false)+" 笔"});
        if(showsProfit(type))items.push({label:label+"累计利润",value:number(summary.profit,false)+" 元"});
        if(!coreOnly){var periodRate=fixedPeriodRate(summary,type),yoyRate=fixedYoyRate(summary,type);
        if(Number.isFinite(periodRate))items.push({label:label+"环比",value:rate(periodRate),trend:true});
        if(Number.isFinite(yoyRate))items.push({label:label+"同比",value:rate(yoyRate),trend:true});}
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
        function countCell(value){return value===0?"<span class='annual-zero-count' aria-label='0 笔'>—</span>":number(value,false);}
        function totalCell(total,note,className){var main=data.entityCountMode?countCell(total.primary):"金额 "+number(total.primary,false);var count=data.entityCountMode||state.monthlyCellMode!=="full"?"":"<span>"+number(total.count,false)+" 笔</span>";return "<td class='month-cell "+className+"'><strong>"+main+"</strong>"+count+"<small>"+note+"</small></td>";}
        var latestVisibleMonth=months[months.length-1];
        order.sort(function(a,b){var aRow=grouped[a][latestVisibleMonth]||{primary:0,count:0},bRow=grouped[b][latestVisibleMonth]||{primary:0,count:0};return (bRow.primary-aRow.primary)||(bRow.count-aRow.count)||a.localeCompare(b,"zh-CN");});
        var html="<thead><tr><th>"+escapeHtml(label||data.entityLabel)+"</th>"+months.map(function(month){return "<th>"+Number(month)+"月</th>";}).join("")+(state.monthlyMonthRange<12?"<th class='range-total-head'>区间合计</th>":"")+"<th>年合计</th></tr></thead><tbody>";
        html+=order.map(function(entity){return "<tr><td>"+escapeHtml(entity)+"</td>"+months.map(function(month){var row=grouped[entity][month]||{primary:0,count:0,periodRate:null,yoyRate:null};var main=data.entityCountMode?countCell(row.primary):"金额 "+number(row.primary,false);var samePeriod=row.period===monthly.latestPeriod,scope=samePeriod?"（同期） ":" ",change=Math.abs(row.periodRate||0)>=.2?(row.periodRate>0?" change-up":" change-down"):"",tooltip=data.entityCountMode?"":("办理笔数："+number(row.count,false)+" 笔；环比："+rate(row.periodRate)+"；同比："+rate(row.yoyRate)),extra=!data.entityCountMode&&state.monthlyCellMode==="full"?"<span>"+number(row.count,false)+" 笔</span><small>环比"+scope+trend(row.periodRate)+" · 同比"+scope+trend(row.yoyRate)+"</small>":"";return "<td class='month-cell"+change+"'"+(tooltip?" title='"+escapeHtml(tooltip)+"'":"")+"><strong>"+main+"</strong>"+extra+"</td>";}).join("")+(state.monthlyMonthRange<12?totalCell(entityTotal(entity,months),monthRangeNote(),"range-total-cell"):"")+totalCell(entityTotal(entity,yearMonths),"年度累计","total-cell")+"</tr>";}).join("");
        html+="<tr class='summary-row'><td>每月合计</td>"+months.map(function(month){return totalCell(columnTotal([month]),Number(month)+"月合计","");}).join("")+(state.monthlyMonthRange<12?totalCell(columnTotal(months),monthRangeNote(),"range-total-cell"):"")+totalCell(columnTotal(yearMonths),"年度累计","total-cell")+"</tr></tbody>";
        return html;
      }
      function retentionSection(){
        var retention=data.retention||{rows:[],products:[],quality:{}},products=retention.products||[];
        if(state.retentionProductFilter&&products.indexOf(state.retentionProductFilter)<0)state.retentionProductFilter="";
        var months=Array.from(new Set((retention.rows||[]).map(function(row){return row.cohortMonth;}))).sort().reverse();
        if(state.retentionMonthFilter&&months.indexOf(state.retentionMonthFilter)<0)state.retentionMonthFilter="";
        var rows=(retention.rows||[]).filter(function(row){return (!state.retentionProductFilter||row.product===state.retentionProductFilter)&&(!state.retentionMonthFilter||row.cohortMonth===state.retentionMonthFilter);});
        var stageCount=state.retentionStageRange||3,stages=Array.from({length:stageCount},function(_,index){return "T"+(index+1);});
        var options="<option value=''>全部产品</option>"+products.map(function(product){return "<option value='"+escapeHtml(product)+"' "+(product===state.retentionProductFilter?"selected":"")+">"+escapeHtml(product)+"</option>";}).join("");
        var monthOptions="<option value=''>全部月份</option>"+months.map(function(month){return "<option value='"+escapeHtml(month)+"' "+(month===state.retentionMonthFilter?"selected":"")+">"+escapeHtml(month)+"</option>";}).join("");
        var controls="<div class='retention-controls'><div class='field'><label for='retentionMonthFilter'>办理月份</label><select id='retentionMonthFilter'>"+monthOptions+"</select></div><div class='field'><label for='retentionProductFilter'>产品筛选</label><select id='retentionProductFilter'>"+options+"</select></div>"+segmentedControl([{value:3,label:"T1–T3"},{value:6,label:"T1–T6"},{value:12,label:"T1–T12"}],stageCount,"retention-range","留存周期范围")+"</div>";
        var html="<thead><tr><th>办理月份</th><th>产品名称</th><th>原办理量</th>"+stages.map(function(stage){return "<th>"+stage+"</th>";}).join("")+"</tr></thead><tbody>";
        html+=rows.length?rows.map(function(row){return "<tr><td>"+escapeHtml(row.cohortMonth)+"</td><td>"+escapeHtml(String(row.product||"").trim()||"未知产品")+"</td><td class='retention-cell' title='该产品在对应办理月份的原始办理量'><strong>"+(row.baseCount==null?"<span class='empty-value'>—</span>":number(row.baseCount,false)+" 笔")+"</strong><small>留存基数</small></td>"+stages.map(function(stage){var item=(row.stages||{})[stage];return item?"<td class='retention-cell'><strong>"+number(item.retainedCount,false)+" 笔</strong><small>留存率 "+plainPercent(item.retentionRate)+"</small></td>":"<td class='retention-cell pending' title='尚未导入该周期数据'><span class='pending-tag'>—</span></td>";}).join("")+"</tr>";}).join(""):"<tr><td colspan='"+(stageCount+3)+"' class='quality'>当前年份没有可用于留存计算的权益产品办理数据</td></tr>";
        var quality=retention.quality||{},source=(retention.sourceFiles||[]).length?"已载入留存文件："+escapeHtml(retention.sourceFiles.join("、")):"尚未导入留存文件；上传包含手机号且文件名含“留存”的明细后，T2 及之后的留存会自动生成。";
        if((retention.sourceSheets||[]).length)source+=" · 已读取 "+number(retention.sourceSheets.length,false)+" 个工作表："+escapeHtml(retention.sourceSheets.join("、"));
        var phoneQuality=quality.phoneDetailRows?(" · 手机号明细 "+number(quality.phoneDetailRows,false)+" 行，匹配 "+number(quality.matchedPhoneRows||0,false)+" 行，重复 "+number(quality.duplicatePhoneRows||0,false)+" 行，未匹配 "+number(quality.unmatchedPhoneRows||0,false)+" 行，号码缺失/无效 "+number(quality.missingPhoneRows||0,false)+" 行，办理冲突 "+number(quality.ambiguousPhoneRows||0,false)+" 行"):"";
        var retentionDefinition=escapeHtml(retention.definition||"T1 为办理当月");
        return "<article id='retentionStagesPanel' class='card table-card report-section retention-card'><div class='table-toolbar'><div><h3>各产品留存率看板<button class='info-tip' type='button' aria-label='查看留存周期说明' data-tooltip='"+retentionDefinition+"'>i</button></h3><span class='kpi-note'>按办理月份与产品查看各留存周期</span></div>"+controls+"</div><div class='table-scroll'><table class='retention-pivot range-"+stageCount+"'>"+html+"</tbody></table></div><div class='quality'>"+source+" · 有效 "+number(quality.validRows||0,false)+" 行，异常 "+number(quality.invalidRows||0,false)+" 行"+phoneQuality+"</div></article>";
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
        "<article class='card table-card report-section'><div class='table-toolbar'><div><h3>各产品 "+escapeHtml(data.entityYear)+" 年每月办理量</h3><span class='kpi-note'>单位：笔 · 按最新月份办理笔数降序 · 含每月合计与年合计</span></div>"+monthTableControls()+"</div><div class='table-scroll'><table class='"+monthPivotClass()+"'>"+entityMonthPivot(filteredMonthlyRows,data.entityLabel)+"</table></div></article>":"";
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
        var query=(state.refundAuditSearch||'').trim().toLowerCase(),selected=state.refundAuditStatus||'pending';
        var all=audit.rows||[];
        function matchesStatus(row,value){
          var resolved=!!(row.review&&row.review.resolved);
          return value==='all'||(value==='resolved'?resolved:!resolved&&(value==='pending'||(value==='over'?row.overRefund:!row.overRefund)));
        }
        var filters=[['pending','待处理'],['over','超退'],['missing','资料待核对'],['resolved','已处理'],['all','全部']];
        var statusFilters=filters.map(function(item){
          var count=all.filter(function(row){return matchesStatus(row,item[0]);}).length;
          return '<button type="button" class="refund-status-filter" data-refund-status="'+item[0]+'" aria-pressed="'+(selected===item[0])+'">'+item[1]+' <span>'+number(count,false)+'</span></button>';
        }).join('');
        var filtered=all.filter(function(row){return matchesStatus(row,selected)&&(!query||(String(row.phone||'')+' '+row.product).toLowerCase().includes(query));});
        filtered.sort(function(a,b){return Number(!!b.overRefund)-Number(!!a.overRefund)||(Number(b.excessAmount)||0)-(Number(a.excessAmount)||0);});
        var pages=Math.max(1,Math.ceil(filtered.length/50)),page=Math.max(1,Math.min(pages,state.refundAuditPage||1));
        state.refundAuditPage=page;
        var rows=filtered.slice((page-1)*50,page*50).map(function(row){var current=Number(row.excessAmount)||0,peak=Number(row.maxExcessAmount)||0;
          var status=row.review&&row.review.resolved?'<span class="warning-badge">已核实</span><br>'+escapeHtml(row.review.note)+'<br><small>'+escapeHtml(row.review.created_at)+'</small>':row.overRefund?'<span class="refund-audit-chip refund-audit-over">'+(current>0?'超退':'曾超退 '+number(peak,false)+' 元')+'</span>':'<span class="warning-badge">待核对</span>';
          var monthly=row.months.map(function(m){return '<tr><td>'+escapeHtml(m.month||'日期待核对')+'</td><td class="num">'+number(m.registrationCount,false)+'</td><td class="num">'+number(m.refundAmount,false)+'</td><td class="num">'+number(m.cumulativeAmount,false)+'</td><td class="num">'+(m.allowance==null?'—':number(m.allowance,false))+'</td><td class="num">'+(m.excessAmount==null?'待核对':number(m.excessAmount,false))+'</td></tr>';}).join('');
          var evidence=(row.evidence||[]).map(function(item){
            var matches=(item.matchedBookingDates||[]).join('、');
            var candidates=(item.candidateBookings||[]).map(function(candidate){return candidate.month+'：'+candidate.dates.join('、');}).join('；');
            return '<div class="refund-evidence-record"><dl><dt>登记来源</dt><dd>'+escapeHtml(item.fileName||'来源未提供')+(item.recordNumber?' · 第 '+number(item.recordNumber,false)+' 条数据记录':'')+'</dd><dt>登记原办理日期</dt><dd>'+escapeHtml(item.originalDate||'空值')+'</dd><dt>登记退费日期</dt><dd>'+escapeHtml(item.refundDate||'空值')+'</dd><dt>登记退费金额</dt><dd>'+escapeHtml(item.refundAmount||'空值')+'</dd><dt>同月办理记录日期</dt><dd>'+escapeHtml(matches||'未找到同号码、同产品、同办理月记录')+'</dd>'+(!matches&&candidates?'<dt>其他月份候选记录</dt><dd>'+escapeHtml(candidates)+'（供人工比对）</dd>':'')+'</dl></div>';
          }).join('');
          var evidencePanel=evidence?'<details class="refund-evidence"><summary>查看核对依据</summary><div>'+evidence+'</div></details>':'';
          var rowTone=row.overRefund?'refund-audit-over':'refund-audit-pending';
          var rowState=row.review&&row.review.resolved?'':' '+rowTone;
          return '<tr class="refund-audit-row'+rowState+'"><td><div class="refund-audit-identity"><span class="refund-audit-product">'+escapeHtml(row.product)+'</span><span class="refund-audit-phone">'+escapeHtml(row.phone||'号码无效')+'</span></div></td><td>'+escapeHtml(row.cohortMonth||'待核对')+'<br><small>'+escapeHtml(row.bookingDates.join('、')||'未填写')+'</small></td><td>'+escapeHtml(row.refundMonth||'待核对')+'<br><small>共 '+number(row.registrationCount,false)+' 条登记（含补退）</small></td><td class="num">'+Number(row.totalAmount).toFixed(2)+'</td><td class="num">'+(row.allowance==null?'待核对':Number(row.allowance).toFixed(2))+'</td><td class="num refund-excess">'+(row.allowance==null?'—':current>0?'+'+current.toFixed(2):'—')+'</td><td>'+status+(row.issues.length?'<br><small>'+escapeHtml(row.issues.join('；'))+'</small>':'')+evidencePanel+'</td><td><button type="button" data-refund-process="'+row.auditKey+'">'+(row.review&&row.review.resolved?'撤销处理':'处理')+'</button><details><summary>逐月核对</summary><table><thead><tr><th>退费月</th><th>登记条数</th><th>本月退费</th><th>已退累计</th><th>可退累计</th><th>超退</th></tr></thead><tbody>'+monthly+'</tbody></table></details></td></tr>';
        }).join('');
        return '<article id="refundAuditPanel" class="card table-card report-section"><div class="table-toolbar"><div><h3>退费及补退金额核对</h3><span class="kpi-note">每月30元 · 办理当月30元，次月累计60元，第三个月累计90元 · 同号补退全部累计，不去重</span></div></div><div class="refund-audit-controls refund-status-filters" role="group" aria-label="核对状态">'+statusFilters+'</div><div class="refund-audit-controls"><input id="refundAuditSearch" aria-label="搜索退费核对号码或产品" placeholder="搜索手机号或产品" value="'+escapeHtml(state.refundAuditSearch||'')+'"></div><div class="table-scroll"><table><thead><tr><th>产品 / 手机号</th><th>原办理月 / 日期</th><th>最后退费月 / 登记条数</th><th class="num">已退累计（元）</th><th class="num">可退累计（元）</th><th class="num">超退金额（元）</th><th>核对状态</th><th>操作</th></tr></thead><tbody>'+(rows||'<tr><td colspan="8">'+(audit.checkedGroups?'当前筛选下没有记录':'导入退费明细后自动核对，原办理明细需先上传')+'</td></tr>')+'</tbody></table></div><div class="refund-audit-controls"><button type="button" data-refund-audit-page="'+(page-1)+'" '+(page===1?'disabled':'')+'>上一页</button><span>第 '+page+' / '+pages+' 页 · '+filtered.length+' 组记录 · 每页50组</span><button type="button" data-refund-audit-page="'+(page+1)+'" '+(page===pages?'disabled':'')+'>下一页</button></div><p class="kpi-note" style="padding:0 20px 16px">'+escapeHtml(audit.definition)+'</p></article>';
      }
      function retentionTrendSection(duration){
        var allRows=((data.retention||{}).rows||[]).filter(function(row){return !(String(row.product||"").indexOf("四川医保宝")>=0);});
        var months=Array.from(new Set(allRows.map(function(row){return row.cohortMonth;}))).sort().reverse();
        if(state.retentionChartMonthFilter&&months.indexOf(state.retentionChartMonthFilter)<0)state.retentionChartMonthFilter='';
        var selected=state.retentionChartMonthFilter||months[0]||'';
        if(!state.retentionChartMonthFilter&&months[0])state.retentionChartMonthFilter=months[0];
        var rows=allRows.filter(function(row){return row.cohortMonth===selected;});
        var options="<option value=''>全部月份</option>"+months.map(function(month){return "<option value='"+escapeHtml(month)+"' "+(month===selected?'selected':'')+">"+escapeHtml(month)+"</option>";}).join('');
        var note='横轴为 T1–T12 月（T1 为办理当月） · 每条曲线代表一个产品 · 未到期或未导入周期留空';
        return '<article class="card report-section retention-cohort-card"><div class="table-toolbar"><div><h3>各产品留存率对比</h3><span class="kpi-note">'+note+'</span></div><div class="retention-controls"><div class="field"><label for="retentionChartMonthFilter">办理月份</label><select id="retentionChartMonthFilter">'+options+'</select></div></div></div>'+retentionCohortChart(rows,duration)+'</article>';
      }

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
        "<article class='card table-card report-section'><div class='table-toolbar'><div><h3>"+rightsDailyTitle+"</h3><span class='kpi-note'>"+rightsDailyNote+"</span></div><div class='daily-toolbar-controls rights-channel-filters'>"+rightsDailyFilterControls()+rightsDailyViewControl+rightsDailyRangeControl+"</div></div><div class='table-scroll'><table class='daily-pivot "+(rightsDailyDetail?"channel-product-pivot":"")+"'>"+(rightsDailyDetail?rightsChannelProductTable():entityDailyTable(filteredDailyRows))+"</table></div></article>":"";
      var managerEntitySections=state.fixedSection==="year"&&type==="manager_topup"&&data.entityMonthlyRows?
        "<article class='card table-card report-section'><div class='table-toolbar'><div><h3>各客户经理 "+escapeHtml(data.entityYear)+" 年月度充值统计</h3><span class='kpi-note'>按最新月份充值金额降序 · 默认精简显示 · 悬浮单元格查看笔数及同比环比</span></div>"+monthTableControls()+"</div><div class='table-scroll'><table class='"+monthPivotClass()+"'>"+entityMonthPivot(filteredMonthlyRows,"地市 / 客户经理")+"</table></div></article>"+
        "<article class='card table-card report-section'><div class='table-toolbar'><div><h3>各地市 "+escapeHtml(data.entityYear)+" 年月度充值统计</h3><span class='kpi-note'>按最新月份充值金额降序 · 默认精简显示 · 悬浮单元格查看笔数及同比环比</span></div>"+monthTableControls()+"</div><div class='table-scroll'><table class='"+monthPivotClass()+"'>"+entityMonthPivot(filteredCityMonthlyRows,"地市")+"</table></div></article>":"";
      function distributorFacesSection(){
        if(!isTopupType(type)||state.fixedSection!=='month')return '';
        var groups=data.distributorMonthlyFaces||[];
        var rows=groups.map(function(group){return '<details class="face-distributor"><summary><span class="face-distributor-name">'+escapeHtml(group.distributor)+'</span><span class="face-distributor-total"><span>本月 '+number(group.count,false)+' 笔</span><strong>'+number(group.amount,false)+' 元</strong></span></summary><div class="table-scroll"><table><thead><tr><th>充值面值</th><th class="num">充值笔数</th><th class="num">充值金额（元）</th><th class="num">占该分销商月充值额</th></tr></thead><tbody>'+group.faces.map(function(face){var pct=face.amountShare==null?null:Math.max(0,Math.min(100,face.amountShare*100));return '<tr><td>'+escapeHtml(face.label)+(face.faceValue==null?'':' 元')+'</td><td class="num">'+number(face.count,false)+' 笔</td><td class="num">'+number(face.amount,false)+'</td><td class="num">'+(pct==null?'—':'<span class="face-share-bar" aria-hidden="true"><i style="width:'+pct.toFixed(2)+'%"></i></span>'+(pct>0&&pct<0.01?'&lt;0.01%':pct.toFixed(2)+'%'))+'</td></tr>';}).join('')+'<tr class="channel-total-row"><td>合计</td><td class="num">'+number(group.count,false)+' 笔</td><td class="num">'+number(group.amount,false)+'</td><td class="num">'+(group.amount>0?'100.00%':'—')+'</td></tr></tbody></table></div></details>';}).join('');
        return '<article class="card table-card report-section"><div class="table-toolbar"><div><h3>'+escapeHtml(data.currentMonthDailyPeriod)+' 分销商充值面值统计</h3><span class="kpi-note">点击分销商查看面值明细 · 面值明细按充值笔数降序 · 金额按'+(type==='micro_topup'?'销售价':'配置口径')+'统计 · 占比＝该面值充值金额÷该分销商整月充值金额</span></div></div>'+(rows||'<div class="quality">本月暂无分销商充值数据</div>')+'</article>';
      }
      fixedPartialView={type:type,section:state.fixedSection,data:data,update:function(kind){
        var selector,html;
        if(kind==='audit'&&state.fixedSection==='refund'){selector='#refundAuditPanel';html=refundAuditSection();}
        else if(kind==='ranking'&&state.fixedSection==='overview'&&type==='manager_topup'){selector='.overview-ranking';html=currentMonthRanking();}
        else if(kind==='retention-chart'&&state.fixedSection==='retention'){selector='.retention-cohort-card';html=retentionTrendSection(800);}
        else if(kind==='retention'&&state.fixedSection==='retention'){selector='#retentionStagesPanel';html=retentionSection();}
        else return false;
        var panel=body.querySelector(selector);if(!panel)return false;
        var template=document.createElement('template');template.innerHTML=html;
        var fresh=template.content.querySelector(selector),oldTable=panel.querySelector('.table-scroll'),newTable=fresh&&fresh.querySelector('.table-scroll');
        if(kind==='retention-chart'&&fresh){panel.replaceWith(fresh);startRetentionMotion();fresh.querySelector('#retentionChartMonthFilter').focus({preventScroll:true});return true;}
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
         sectionContent=(showsProfit(type)?periodKpiStrip(data.monthly,"当月",true):"")+distributorFacesSection()+(type==="manager_topup"?currentMonthRanking():"")+currentMonthDailyTable()+(type==="rights_product"?rightsEntitySections:"");
      }else if(section==="year"){
        sectionContent=(isCount?rightsProductComparison(data):periodKpiStrip(data.yearly,"本年"))+qinghaiYearSummarySection()+(type==="rights_product"?rightsMonthlyOverview:type==="manager_topup"?managerFilter+managerEntitySections:distributorSections);
      }else if(section==="refund"){
        sectionContent=refundTrendSection()+rightsCohortOverview(data,"refund")+refundAuditSection();
      }else if(section==="retention"){
        sectionContent=retentionTrendSection()+retentionSection();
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
      var retentionQuality=(data.retention||{}).quality||{},retentionWarning=retentionQuality.monthConflictRows?'<article class="card" role="alert"><strong style="color:var(--warning-text)">'+number(retentionQuality.monthConflictRows,false)+' 条留存月份待核对，未计入留存率</strong><p>原始数据已保存，正常新增和留存照常统计。</p><details><summary>查看具体工作表和办理时间（最多20条）</summary>'+rightsImportIssuesTable(retentionQuality.monthConflictSamples)+'</details></article>':'';
      body.innerHTML=retentionWarning+(amountWarning?"<div class='card warning-badge' role='alert'>"+escapeHtml(amountWarning)+"</div>":"")+sectionContent+"<div class='source-status-bar'><span class='source-sync-copy'><span class='source-status'></span><strong>"+sourceSummary+"</strong></span><button class='source-details-btn' type='button' data-open-source-details>查看同步详情 →</button></div>";
      if($("sourceDetailsModal").classList.contains("show"))$("sourceDetailsContent").innerHTML=state.sourceDetailsHtml;
      if(type==="manager_topup"){
        var citySelect=$("managerCityFilter");
        if(citySelect)(data.managerCities||[]).forEach(function(city){var option=document.createElement('option');option.value=city;option.textContent=city;option.selected=city===selectedCity;citySelect.appendChild(option);});
      }
      requestAnimationFrame(function(){
        startRetentionMotion();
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

    var fixedRegionTransition=null;
    function updateFixedRegion(kind){
      function update(){
        var view=fixedPartialView;
        if(view&&view.type===state.fixedType&&view.section===state.fixedSection&&view.data===state.fixedDashboards[state.fixedType]&&view.update(kind))return;
        renderFixedDashboard();
      }
      if(fixedRegionTransition)fixedRegionTransition.skipTransition();
      if(!document.startViewTransition||window.matchMedia('(prefers-reduced-motion: reduce)').matches){
        update();return;
      }
      fixedRegionTransition=document.startViewTransition(update);
      fixedRegionTransition.finished.catch(function(){});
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
        if(button.hasAttribute('data-refund-status')){state.refundAuditStatus=button.dataset.refundStatus;state.refundAuditPage=1;updateFixedRegion('audit');return;}
        if(button.hasAttribute('data-refund-audit-page')){state.refundAuditPage=Number(button.dataset.refundAuditPage);updateFixedRegion('audit');return;}
        if(button.hasAttribute('data-rights-channel')){var channel=decodeURIComponent(button.dataset.rightsChannel);state.rightsExpandedDistributors[channel]=button.getAttribute('aria-expanded')!=='true';renderFixedDashboard();return;}
        var controls=[['dailyRange','dailyDayRange',Number],['monthlyRange','monthlyMonthRange',Number],['monthlyCellMode','monthlyCellMode',String],['retentionRange','retentionStageRange',Number],['rightsDailyView','rightsDailyView',String]];
        for(var item of controls){if(button.dataset[item[0]]!==undefined){state[item[1]]=item[2](button.dataset[item[0]]);updateFixedRegion(item[0]==='retentionRange'?'retention':null);return;}}
        if(button.dataset.trendMetric!==undefined){state.fixedTrendMetricByType[state.fixedType]=button.dataset.trendMetric;renderFixedDashboard();return;}
        if(button.dataset.chartScale!==undefined){state.fixedChartScaleModeByType[state.fixedType]=button.dataset.chartScale;renderFixedDashboard();}
      });
      body.addEventListener('change',function(event){
        var input=event.target;
        if(input.hasAttribute('data-rights-year-product')){
          var chosenProduct=input.getAttribute('data-rights-year-product'),restoreFocus=input===document.activeElement;
          state.rightsYearProducts=Array.from(body.querySelectorAll('[data-rights-year-product]:checked')).map(function(e){return e.getAttribute('data-rights-year-product');}).slice(0,3);
          renderFixedDashboard();
          var filter=body.querySelector('.rights-year-filter');
          if(filter){
            filter.open=true;
            if(restoreFocus){
              var replacement=Array.from(filter.querySelectorAll('[data-rights-year-product]')).find(function(e){return e.getAttribute('data-rights-year-product')===chosenProduct;});
              if(replacement)replacement.focus({preventScroll:true});
            }
          }
          return;
        }
        if(input.id==='retentionChartMonthFilter'){state.retentionChartMonthFilter=input.value;updateFixedRegion('retention-chart');return;}
        var fields={managerCityFilter:'managerCityFilter',managerRankingCityFilter:'managerCityFilter',rightsCohortMonth:'rightsCohortMonth',heatmapMonthFilter:'heatmapMonthFilter',rightsDailyDistributorFilter:'rightsDailyDistributorFilter',rightsDailyProductFilter:'rightsDailyProductFilter',retentionProductFilter:'retentionProductFilter',retentionMonthFilter:'retentionMonthFilter'};
        if(fields[input.id]){state[fields[input.id]]=input.value;updateFixedRegion(input.id==='managerRankingCityFilter'?'ranking':(input.id==='retentionProductFilter'||input.id==='retentionMonthFilter')?'retention':null);}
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
      $('fixedSubnavItems').addEventListener('click',function(event){var button=event.target.closest('[data-fixed-section]');if(button){if(window.platformWorkspace)window.platformWorkspace.beforeNavigate();state.fixedSection=button.dataset.fixedSection;if(window.parent!==window)window.parent.postMessage({kind:'rights:section',section:state.fixedSection},location.origin);renderFixedDashboard();}});
    }

    function enhanceTableHeaders(root){
      if(root&&root.matches&&root.matches("th:not([scope])"))root.setAttribute("scope","col");
      (root||document).querySelectorAll("th:not([scope])").forEach(function(header){header.setAttribute("scope","col");});
    }
    bindFixedDashboardEvents();
    $('closeSourceDetailsBtn').addEventListener('click',closeSourceDetails);
    $('sourceDetailsModal').addEventListener('click',function(event){if(event.target===this)closeSourceDetails();});
    document.addEventListener('keydown',function(event){const modal=$('sourceDetailsModal');if(!modal.classList.contains('show'))return;if(event.key==='Escape'){closeSourceDetails();return;}if(event.key!=='Tab')return;const nodes=Array.from(modal.querySelectorAll('button,[tabindex]')).filter(n=>!n.disabled&&!n.hidden);if(!nodes.length)return;const first=nodes[0],last=nodes[nodes.length-1];if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus();}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus();}});
    enhanceTableHeaders(document);
    new MutationObserver(records=>records.forEach(record=>record.addedNodes.forEach(node=>{if(node.nodeType===1)enhanceTableHeaders(node)}))).observe(document.body,{childList:true,subtree:true});
    $('globalRefreshBtn').addEventListener('click',refreshActiveData);
    $('globalExportBtn').addEventListener('click',exportDashboardSummary);
    $('fixedYearFilter').addEventListener('change',async function(){state.fixedYear=this.value;state.fixedMonth='';await refreshFixedDashboards();});
    window.addEventListener('resize',()=>{clearTimeout(window.resizeTimer);window.resizeTimer=setTimeout(()=>{drawFixedDailyTrend();drawQinghaiYearAmountTrend();},120);});
    window.platformWorkspace.bind({navigate:navigateWorkspace});
