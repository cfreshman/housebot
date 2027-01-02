import {mediaArtReference,createAlbumArtGrace} from '/station-media-presenter.mjs';
const frame=document.getElementById('view')
const nowPlaying=document.getElementById('now-playing'),nowTitle=document.getElementById('now-playing-title'),nowArtist=document.getElementById('now-playing-artist');
const artPresenter=createAlbumArtGrace({getCover:()=>document.getElementById('now-playing-art'),getEmpty:()=>document.getElementById('now-playing-art-empty'),makeImage:()=>new Image()});
function paintNowPlaying(receipt){const valid=receipt&&typeof receipt.title==='string'&&receipt.title.trim();nowPlaying.hidden=!valid;nowTitle.textContent=valid?receipt.title:'';nowArtist.textContent=valid&&typeof receipt.artist==='string'?receipt.artist:'';nowArtist.hidden=!nowArtist.textContent;const c=valid&&receipt.cover;const key=valid?JSON.stringify([c?.source,c?.stationId,receipt.title,receipt.artist]):'no-current-track';artPresenter.update(key,c?mediaArtReference(c.source,c.metadataState,c.art,'playing'):null)}
let token=null,ready=false,failed=false,busy=false,mode='music'
window.addEventListener('message',e=>{
 if(e.origin!==location.origin||e.source!==frame.contentWindow||!e.data||e.data.token!==token)return
 if(e.data.type==='unified-ready'){ready=true;failed=false}
 if(e.data.type==='unified-failed'){failed=true;ready=false}
 if(mode==='sim'&&e.data.type==='unified-waiting'){ready=false;failed=false}
})
async function beat(){
 if(busy)return;busy=true;
 try{
  const r=await fetch('/heartbeat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({visible:!document.hidden,token,ready,failed}),cache:'no-store'})
  if(!r.ok){paintNowPlaying(null);return}
  const s=await r.json(),next=s.current?.token??null;paintNowPlaying(s.nowPlaying)
  if(next!==token||s.mode!==mode){
   token=next;mode=s.mode;ready=false;failed=false
   const routes={'2d':'/art2d','3d':'/art3d','sim':'/artsim','slide':'/artslide','foreground':'/foreground'}
   frame.src=next&&routes[mode]?(routes[mode]+'?token='+encodeURIComponent(next)):'/music'
   document.documentElement.dataset.mode=mode
  }
 }catch{paintNowPlaying(null)}finally{busy=false}
}
document.addEventListener('visibilitychange',beat)
setInterval(beat,2000);beat();

/* The original kiosk hides its cursor during ambient presentation. Reveal
 * immediately on genuine mouse movement in the parent or its same-origin
 * current visual iframe; restore idle concealment after two seconds. */
(function kioskPointer(){
 const frame=document.getElementById('view');let shown=false,timer=null,bound=null;
 const paint=()=>{for(const d of [document,bound])if(d){for(const el of [d.documentElement,d.body])if(el)el.style.setProperty('cursor',shown?'auto':'none','important')}};
 const movement=e=>{if(e.pointerType&&e.pointerType!=='mouse'&&e.pointerType!=='pen')return;shown=true;paint();clearTimeout(timer);timer=setTimeout(()=>{shown=false;paint()},2000)};
 function connect(){try{if(bound)bound.removeEventListener('pointermove',movement,true);bound=frame.contentDocument;if(bound)bound.addEventListener('pointermove',movement,{capture:true,passive:true});paint()}catch{bound=null}}
 document.addEventListener('pointermove',movement,{capture:true,passive:true});frame?.addEventListener('load',connect);connect();
})();