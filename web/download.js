(()=>{
 'use strict';
 window.platformDownloadBlob=async function(blob,name){
  if(window.parent!==window&&new URLSearchParams(location.search).get('next')==='1'){
   return new Promise((resolve,reject)=>{
    const id='download-'+Date.now()+'-'+Math.random().toString(36).slice(2);
    const timer=setTimeout(()=>{window.removeEventListener('message',receive);reject(Error('下载窗口响应超时，请刷新后重试'));},15000);
    function receive(event){if(event.origin!==location.origin||event.source!==window.parent||event.data?.kind!=='next:download-result'||event.data.id!==id)return;clearTimeout(timer);window.removeEventListener('message',receive);if(event.data.ok)resolve({ok:true,browser:true,name});else reject(Error(event.data.error||'下载失败'));}
    window.addEventListener('message',receive);window.parent.postMessage({kind:'next:download',id,name,blob},location.origin);
   });
  }
  const url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download=name;document.body.appendChild(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);return {ok:true,browser:true,name};
 };
})();
