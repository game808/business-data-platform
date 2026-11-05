/* 桌面端下载桥（仅在 pywebview 原生窗口内生效，普通浏览器中完全放行原生下载）。
 *
 * 背景：WKWebView 不会用“另存为”处理前端 blob: URL，而页面又在严格 CSP
 * （script-src 'self'）下无法通过 evaluate_js 注入脚本。本文件作为同源静态脚本
 * 由页面自行加载（符合 CSP），并在检测到桌面 JS 桥时，把前端的 blob 导出转交给
 * Python 写入“下载”目录。
 *
 * 要点：
 * - 重写 URL.createObjectURL 持有 Blob 引用，配合 FileReader 读取，避免 fetch(blob:)
 *   被 connect-src 'self' 拦截。
 * - 重写 HTMLAnchorElement.click()，捕获“未挂载到 DOM 即 click()”的程序化下载。
 * - document 捕获阶段点击监听，捕获已挂载下载链接的真实点击。
 */
(function () {
  'use strict';

  var blobMap = Object.create(null);
  var nativeCreate = URL.createObjectURL.bind(URL);
  var nativeRevoke = URL.revokeObjectURL.bind(URL);

  URL.createObjectURL = function (obj) {
    var url = nativeCreate(obj);
    try { if (obj) blobMap[url] = obj; } catch (e) {}
    return url;
  };
  URL.revokeObjectURL = function (url) {
    try { delete blobMap[url]; } catch (e) {}
    return nativeRevoke(url);
  };

  function getHost() {
    var frame=window;
    for(var i=0;i<8;i++){
      try{
        if(frame.pywebview && frame.pywebview.api && typeof frame.pywebview.api.save_download==='function')return frame.pywebview.api;
        if(frame.parent===frame)break;
        if(frame.parent.location.origin!==window.location.origin)break;
        frame=frame.parent;
      }catch(_){break;}
    }
    return null;
  }
  window.platformDownloadBlob=async function(blob,name){
    var host=getHost();
    if(!host && window.parent!==window && new URLSearchParams(location.search).get('next')==='1'){
      return new Promise(function(resolve,reject){
        var id='download-'+Date.now()+'-'+Math.random().toString(36).slice(2);
        var timer=setTimeout(function(){window.removeEventListener('message',receive);reject(Error('下载窗口响应超时，请刷新后重试'));},15000);
        function receive(event){if(event.origin!==location.origin||event.source!==window.parent||event.data?.kind!=='next:download-result'||event.data.id!==id)return;clearTimeout(timer);window.removeEventListener('message',receive);if(event.data.ok)resolve({ok:true,browser:true,name:name});else reject(Error(event.data.error||'下载失败'));}
        window.addEventListener('message',receive);
        window.parent.postMessage({kind:'next:download',id:id,name:name,blob:blob},location.origin);
      });
    }
    if(!host){
      var response=await fetch('/api/health');
      if(!response.ok)throw Error('无法确认下载环境，请刷新后重试');
      var health=await response.json();
      if(health.desktop){
        for(var attempt=0;attempt<30&&!host;attempt++){
          await new Promise(function(resolve){setTimeout(resolve,100);});host=getHost();
        }
        if(!host)throw Error('桌面文件保存接口尚未就绪，请重新打开应用后重试');
      }
    }
    if(host){
      var buffer=await readAsArrayBuffer(blob);
      var result=await host.save_download(name,bytesToBase64(new Uint8Array(buffer)));
      if(!result||!result.ok)throw Error(result&&result.error||'账单文件保存失败');
      return result;
    }
    var url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download=name;
    document.body.appendChild(link);link.click();link.remove();setTimeout(function(){URL.revokeObjectURL(url);},60000);
    return {ok:true,browser:true,name:name};
  };
  window.platformOpenDownload=async function(name){
    var host=getHost();if(!host||typeof host.open_download!=='function')throw Error('请到下载文件夹打开账单');
    var result=await host.open_download(name);if(!result||!result.ok)throw Error(result&&result.error||'打开失败');
  };

  function bytesToBase64(bytes) {
    var bin = '';
    var CHUNK = 0x8000;
    for (var i = 0; i < bytes.length; i += CHUNK) {
      bin += String.fromCharCode.apply(null, bytes.subarray(i, i + CHUNK));
    }
    return btoa(bin);
  }

  function readAsArrayBuffer(blob) {
    return new Promise(function (resolve, reject) {
      var fr = new FileReader();
      fr.onload = function () { resolve(fr.result); };
      fr.onerror = function () { reject(fr.error); };
      fr.readAsArrayBuffer(blob);
    });
  }

  function showToast(msg) {
    try {
      if (!document.body) return;
      var t = document.createElement('div');
      t.textContent = msg;
      t.style.cssText =
        'position:fixed;top:20px;left:50%;transform:translateX(-50%);' +
        'background:rgba(28,28,30,.92);color:#fff;padding:10px 18px;border-radius:var(--radius-md);' +
        'z-index:2147483647;font-size:14px;line-height:1.4;max-width:82vw;' +
        'box-shadow:0 6px 24px rgba(0,0,0,.28);pointer-events:none';
      document.body.appendChild(t);
      setTimeout(function () { t.remove(); }, 3000);
    } catch (e) {}
  }

  function isBlobDownload(a) {
    return a && a.download && a.href && a.href.indexOf('blob:') === 0;
  }

  async function handleDownload(a) {
    var host = getHost();
    if (!host || !isBlobDownload(a)) return false;
    var href = a.href;
    var name = a.getAttribute('download') || 'download';
    var blob = blobMap[href];
    try {
      if (!blob) {
        blob = await fetch(href).then(function (r) { return r.blob(); });
      }
      var buffer = await readAsArrayBuffer(blob);
      var b64 = bytesToBase64(new Uint8Array(buffer));
      var res = await host.save_download(name, b64);
      if (res && res.ok) {
        showToast('已保存到“下载”目录：' + res.name);
        return true;
      }
      showToast('导出失败，请重试');
    } catch (e) {
      console.error('desktop download failed', e);
      showToast('导出失败：' + ((e && e.message) || e));
    }
    return false;
  }

  // 1) 捕获程序化 a.click()（包含未挂载到 DOM 的下载链接）。
  var nativeClick = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function () {
    var intercepted = false;
    try {
      if (isBlobDownload(this) && getHost()) {
        intercepted = true;
        handleDownload(this);
      }
    } catch (e) {
      intercepted = false;
    }
    if (!intercepted) {
      return nativeClick.apply(this, arguments);
    }
  };

  // 2) 捕获已挂载下载链接的真实点击。
  document.addEventListener('click', function (event) {
    try {
      var target = event.target;
      var a = target && target.closest ? target.closest('a[download]') : null;
      if (!isBlobDownload(a) || !getHost()) return;
      event.preventDefault();
      event.stopPropagation();
      handleDownload(a);
    } catch (e) {}
  }, true);
})();
