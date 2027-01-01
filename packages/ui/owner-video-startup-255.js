/* Tiny parser-blocking owner startup, before deferred modules. No network/media permission. */
(()=>{
 const u=navigator.userAgent||'',apple=/iPhone|iPad|iPod/.test(u)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
 let remembered='room',count=1;try{remembered=localStorage.getItem('housebot:view')||'room';const n=Number(localStorage.getItem('housebot:startup-video-count'));if(Number.isSafeInteger(n)&&n>0)count=n}catch{}
 let view=new URLSearchParams(location.search).get('view')||remembered;
 const enabled=apple&&['room','cameras'].includes(view),html=document.documentElement;
 if(!enabled)return;
 html.dataset.hbVideoStartup=view;
 const pool=[],primed=new WeakSet(),videos=new Set();let handed=false;
 const state={enabled:true,pending:true,tapped:false,count(n){if(Number.isSafeInteger(n)&&n>=0){count=n;try{localStorage.setItem('housebot:startup-video-count',String(n))}catch{}}},register(v){if(this.pending)videos.add(v)},take(){const v=pool.shift();if(v)v.removeAttribute('style');return v||null},wasPrimed(v){return primed.has(v)},tap(){if(!this.pending)return;this.tapped=true;while(!handed&&videos.size<count){const v=document.createElement('video');v.muted=true;v.defaultMuted=true;v.playsInline=true;v.setAttribute('muted','');v.setAttribute('playsinline','');v.setAttribute('webkit-playsinline','');v.style.cssText='position:absolute;width:1px;height:1px;opacity:0;pointer-events:none';document.getElementById('hb-first-video-seeds')?.append(v);pool.push(v);videos.add(v)}for(const v of videos){primed.add(v);try{void Promise.resolve(v.play()).catch(()=>{})}catch{}}},handoff(){handed=true;delete html.dataset.hbVideoStartup;for(const v of pool.splice(0)){videos.delete(v);v.remove()}},complete(){this.pending=false;videos.clear();for(const v of pool.splice(0))v.remove()},cancel(){this.complete();this.handoff()}};
 window.__hbInitialOwnerVideo=state;
 document.addEventListener('click',e=>{if(e.isTrusted&&e.target.closest?.('#hb-first-video-tap'))state.tap()},true);
 const settleShell=()=>{const shell=document.getElementById('shell'),title=document.getElementById('title'),nav=document.querySelector('#views>nav');if(!shell||!title||!nav)return;observer.disconnect();if(!html.dataset.hbVideoStartup)return;shell.dataset.currentView=view;title.textContent=view==='cameras'?'Cameras':'Room';for(const b of document.querySelectorAll('[data-view]'))b.setAttribute('aria-current',b.dataset.view===view?'page':'false')};const observer=new MutationObserver(settleShell);observer.observe(html,{childList:true,subtree:true});document.addEventListener('DOMContentLoaded',settleShell,{once:true});
})();
