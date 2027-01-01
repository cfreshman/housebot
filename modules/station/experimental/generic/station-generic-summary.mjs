// Generic account-week pace, identical incumbent weekly calculation. All values from actual provider receipts.
const weekMs=7*24*60*60*1000;
export function weeklyPace(sample,now=Date.now()){
 const w=sample?.value?.windows?.find(x=>x.minutes===10080);
 const valid=sample&&Number.isFinite(sample.at)&&now-sample.at<=300000&&sample.at<=now+5000&&w&&Number.isFinite(w.remaining)&&w.remaining>=0&&w.remaining<=100&&Number.isFinite(w.resetsAt)&&w.resetsAt>now&&w.resetsAt-now<=weekMs;
 if(!valid)return {valid:false,message:w?.resetsAt<=now?'Waiting for the weekly reset reading':sample&&now-sample.at>300000?'Weekly usage reading is stale':'Weekly usage unavailable'};
 const used=100-w.remaining,elapsed=100*(1-(w.resetsAt-now)/weekMs),difference=used-elapsed;
 return {valid:true,used,elapsed,difference,remaining:w.remaining,resetsAt:w.resetsAt,tone:difference>1?'over':difference<-1?'under':'neutral'};
}
function resetCountdown(at,now){const minutes=Math.max(0,Math.ceil((at-now)/60000)),days=Math.floor(minutes/1440),hours=Math.floor(minutes%1440/60);return days?days+'d '+hours+'h':hours?hours+'h '+minutes%60+'m':minutes+'m'}
const q=id=>document.getElementById(id),key='housebot.station.usage-provider.v1',select=q('pace-provider'),panel=document.querySelector('.generic-pace');
let preference='codex',data=null,busy=false;
try{if(localStorage.getItem(key)==='off')preference='off'}catch{}
select.value=preference;select.addEventListener('change',()=>{preference=select.value==='off'?'off':'codex';try{localStorage.setItem(key,preference)}catch{}paint()});
export function currentStationSummary(){return data}
function paint(){document.dispatchEvent(new CustomEvent('station-theme-summary',{detail:data?.theme}));document.dispatchEvent(new CustomEvent('station-weather-summary',{detail:data?.weather}));panel.hidden=preference==='off';const now=Date.now(),p=weeklyPace(data?.providers?.[preference],now);q('pace-data').hidden=!p.valid;q('pace-unavailable').hidden=p.valid;panel.dataset.tone=p.valid?p.tone:'neutral';panel.dataset.overage=String(p.valid&&p.difference>0);if(!p.valid)q('pace-unavailable').textContent=p.message;else{
 q('pace-used').textContent=Math.round(p.used)+'%';q('pace-elapsed').textContent=Math.round(p.elapsed)+'%';q('pace-used-fill').style.width=Math.min(p.used,p.elapsed)+'%';q('pace-target-fill').style.left=p.elapsed+'%';q('pace-gap-fill').style.left=Math.min(p.used,p.elapsed)+'%';q('pace-gap-fill').style.width=Math.abs(p.difference)+'%';q('pace-verdict').textContent=Math.abs(p.difference)<=1?'On pace':Math.round(Math.abs(p.difference))+' pts '+(p.difference>0?'over':'under')+' pace';q('pace-reset').textContent='Resets in '+resetCountdown(p.resetsAt,now);
 }
 q('generic-no-scan').hidden=data?.roomScanStatus!=='missing';
 const storage=q('storage-volumes');storage.replaceChildren();const vols=(data?.volumes||[]).filter(v=>typeof v.label==='string'&&Number.isSafeInteger(v.total)&&v.total>0&&Number.isSafeInteger(v.free)&&v.free>=0&&v.free<=v.total);
 paintStorageRows(storage,vols);
 q('storage-unavailable').hidden=vols.length>0;
}
// The visible storage row is shared with the owner Home.
export function formatStorageCapacity(x){return x>=1e12?(Math.round(x/1e11)/10)+' TB':Math.round(x/1e9)+' GB'}
export function paintStorageRows(storage,vols){
 storage.replaceChildren();for(const v of vols){const row=document.createElement('div');row.className='storage-volume';const label=document.createElement('span');label.textContent=v.label;label.title=v.label;const amount=document.createElement('strong');amount.className='storage-amount';amount.textContent=formatStorageCapacity(v.free)+' free';amount.title=formatStorageCapacity(v.total)+' total';const rail=document.createElement('div');rail.className='storage-rail';const fill=document.createElement('i');fill.style.width=(100*(v.total-v.free)/v.total)+'%';rail.setAttribute('role','img');rail.setAttribute('aria-label',formatStorageCapacity(v.total-v.free)+' used of '+formatStorageCapacity(v.total)+' total');rail.append(fill);row.append(label,amount,rail);storage.append(row)}
}
async function refresh(){if(busy)return;busy=true;try{const r=await fetch('/api/station-summary',{cache:'no-store',signal:AbortSignal.timeout(4000)});if(!r.ok)throw Error();data=await r.json()}catch{data=null}finally{busy=false;paint()}}
paint();void refresh();setInterval(refresh,15000);setInterval(paint,60000);
