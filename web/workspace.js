(()=>{
 'use strict';
 if(window===window.top&&!new URLSearchParams(location.search).has('next')){location.replace('/next/#/rights');return;}
 let navigation,key='',pending=false;
 const positions=new Map();
 const sections=new Set(['overview','month','year','refund','retention']);
 function parseRoute(hash){const parts=hash.replace(/^#\//,'').split('/');return {view:'analysis',type:'rights_product',section:sections.has(parts[2])?parts[2]:'overview',year:/^\d{4}$/.test(parts[3]||'')?parts[3]:''};}
 function capture(){if(key)positions.set(key,scrollY);}
 async function navigate(target){capture();pending=true;await navigation?.navigate(target);}
 function sync(next){const route='#/analysis/rights_product/'+next.section+(next.year?'/'+next.year:'');if(route!==key){if(!pending)capture();key=route;pending=true;}if(location.hash!==route)history.replaceState({},'',route);if(pending&&next.ready){pending=false;requestAnimationFrame(()=>window.scrollTo({top:positions.get(key)||0,behavior:'instant'}));}}
 window.addEventListener('popstate',()=>navigate(parseRoute(location.hash)));
 window.platformWorkspace={navigate,capture,sync,beforeNavigate:capture,bind(api){navigation=api;navigate(parseRoute(location.hash));}};
})();
