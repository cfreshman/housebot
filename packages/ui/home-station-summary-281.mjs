// The same weekly pace calculation and storage semantics as generic Station.
import {weeklyPace,resetCountdown,formatBytes,validStorageVolumes} from './station-summary-presentation-281.mjs';
const key='housebot.station.usage-provider.v1';
export function homePaceEnabled(){try{return localStorage.getItem(key)!=='off'}catch{return true}}
export function setHomePace(enabled){try{localStorage.setItem(key,enabled?'codex':'off')}catch{}}
const el=(tag,text='',cls='')=>{const n=document.createElement(tag);if(text)n.textContent=text;if(cls)n.className=cls;return n};
const text=(n,v)=>{v=String(v??'');if(n.textContent!==v)n.textContent=v};
export function mountHomeStationSummary(root,{request,active}){
 const pace=el('section','','home-system-card home-pace'),ph=el('div','','home-system-head'),h=el('h2','Codex pace'),remaining=el('strong');ph.append(h,remaining);
 const rail=el('div','','home-pace-rail'),used=el('i','','used'),gap=el('i','','gap'),target=el('i','','target');rail.append(used,gap,target);
 const labels=el('div','','home-system-pair'),left=el('span'),right=el('span');labels.append(left,right);const foot=el('div','','home-system-pair'),verdict=el('span'),reset=el('span');foot.append(verdict,reset);pace.append(ph,rail,labels,foot);
 const storage=el('section','','home-system-card home-storage'),sh=el('h2','Storage'),volumes=el('div','','home-volume-list');storage.append(sh,volumes);pace.hidden=storage.hidden=true;root.append(pace,storage);
 let data=null,shown=false,closed=false,generation=0,busy=false,lastAttempt=-Infinity,lastPaint=-Infinity,lastReceipt=-Infinity,lastVolumeSignature='';
 function paint(){const p=weeklyPace(data?.providers?.codex),now=Date.now();pace.hidden=!homePaceEnabled()||!p.valid;if(p.valid){pace.dataset.tone=p.tone;text(remaining,Math.round(p.remaining)+'% left');used.style.width=p.used+'%';gap.style.left=Math.min(p.used,p.elapsed)+'%';gap.style.width=Math.abs(p.difference)+'%';target.style.left=p.elapsed+'%';text(left,Math.round(p.used)+'% used');text(right,Math.round(p.elapsed)+'% of week');text(verdict,Math.abs(p.difference)<=1?'On pace':Math.round(Math.abs(p.difference))+' pts '+(p.difference>0?'over':'under')+' pace');text(reset,'Resets in '+resetCountdown(p.resetsAt,now));rail.setAttribute('role','img');rail.setAttribute('aria-label',left.textContent+', '+right.textContent+', '+verdict.textContent)}
 const valid=validStorageVolumes(data),sig=JSON.stringify(valid);storage.hidden=valid.length===0;if(sig!==lastVolumeSignature){lastVolumeSignature=sig;volumes.replaceChildren();for(const v of valid){const row=el('div','','home-volume-row'),title=el('span',v.label),amount=el('small',formatBytes(v.free)+' free / '+formatBytes(v.total)),bar=el('div','','home-storage-rail'),fill=el('i');title.title=v.label;fill.style.width=(100*(v.total-v.free)/v.total)+'%';bar.append(fill);bar.setAttribute('role','img');bar.setAttribute('aria-label',amount.textContent);row.append(title,amount,bar);volumes.append(row)}}}
 async function refresh(now=performance.now()){if(closed||!shown||!active()||document.hidden||!document.hasFocus()||busy||now-lastAttempt<15000)return;lastAttempt=now;busy=true;const g=generation;try{const s=await request('home.summary',{});if(closed||!shown||g!==generation)return;if(s&&typeof s==='object'){data=s;lastReceipt=performance.now();paint()}}catch{if(!closed&&shown&&g===generation){data=null;paint()}}finally{busy=false;if(g!==generation)lastAttempt=-Infinity}}
 function tick(){if(!shown||closed||!active()||document.hidden||!document.hasFocus())return;const now=performance.now();if(now-lastPaint>=60000){lastPaint=now;paint()}void refresh(now)}
 return {show(){shown=true;if(performance.now()-lastReceipt>=15000)data=null;paint();tick()},hide(){shown=false;generation++},close(){closed=true;shown=false;generation++;pace.remove();storage.remove()},tick,refresh}
}
export function mountHomePacePreference(root){
 const row=el('label','','home-pace-preference'),label=el('span','Show Codex pace on Home'),check=el('input');check.type='checkbox';check.checked=homePaceEnabled();check.addEventListener('change',e=>{if(e.isTrusted)setHomePace(check.checked)});row.append(label,check);root.append(row);return row;
}

