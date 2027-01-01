// Resident console surface. Route injection is explicitly controlled by the
// existing paired Housebot publisher. Incoming video is explicitly accepted
// by its clearly labeled Video call action; no room media is opened on arrival.
import {createOwnerIntercomRpc} from './intercom-owner-rpc.candidate.mjs';
import {createResidentIntercomController} from './intercom-resident-controller.candidate.mjs';
import {joinIntercom} from './intercom-browser.candidate.mjs';
import {createConnectedCue,connectedBeep} from './intercom-cues.mjs';

const callChoice=r=>({allowGuestVideo:r.kind==='video'});
function incomingRow(r){
 const row=document.createElement('div'),name=document.createElement('h2'),type=document.createElement('p'),accept=document.createElement('button'),dismiss=document.createElement('button');
 row.dataset.callId=r.id;row.className='hb-resident-intercom-incoming';name.textContent=typeof r.callerName==='string'&&r.callerName.trim()?r.callerName:'Guest';type.textContent=r.kind==='video'?'Video call':'Audio call';type.className='hb-resident-intercom-kind';
 accept.textContent='Accept';accept.dataset.intercomAccept='';dismiss.textContent='Dismiss';dismiss.dataset.intercomDismiss='';row.append(name,type,accept,dismiss);return {row,accept,dismiss};
}
function residentSurface(root,withVideo=false){
 const panel=document.createElement('dialog');panel.className='hb-resident-intercom';panel.setAttribute('aria-label','Resident intercom');panel.tabIndex=-1;
 const heading=document.createElement('h2'),status=document.createElement('p'),pending=document.createElement('div'),end=document.createElement('button'),guestVideos=document.createElement('div');
 heading.textContent='Intercom call';heading.hidden=true;status.setAttribute('role','status');status.className='hb-resident-intercom-status';status.hidden=true;pending.className='hb-resident-intercom-pending';end.className='hb-resident-intercom-end';end.textContent='End call';end.hidden=true;guestVideos.className='hb-resident-intercom-videos';
 panel.append(heading,status,pending);if(withVideo)panel.append(guestVideos);root.append(panel);
 const strip=document.createElement('div'),activeStatus=document.createElement('span');
 if(withVideo)panel.append(end);else{strip.className='hb-resident-active-strip';strip.hidden=true;activeStatus.setAttribute('role','status');activeStatus.className='hb-resident-active-status';strip.append(activeStatus,end);(root.closest('#shell')?.querySelector('header')||root).append(strip)}
 const sync=()=>{const incoming=pending.childElementCount>0,active=!end.hidden,wanted=incoming||(withVideo&&active);heading.hidden=!(withVideo&&active);status.hidden=!status.textContent||(!withVideo&&active);if(!withVideo){strip.hidden=!active;activeStatus.textContent=status.textContent||'Intercom';}if(wanted&&!panel.open){if(typeof panel.showModal==='function'){try{panel.showModal()}catch{panel.setAttribute('open','')}}else panel.setAttribute('open','');panel.focus({preventScroll:true})}else if(!wanted&&panel.open){if(typeof panel.close==='function')panel.close();else panel.removeAttribute('open')}};
 panel.addEventListener('cancel',e=>{e.preventDefault();if(!end.hidden||pending.childElementCount!==1)return;const dismiss=pending.querySelector('button[data-intercom-dismiss]:not([disabled])');dismiss?.click()});
 sync();return {panel,status,pending,guestVideos,end,sync,strip};
}
function busyRow(entry,busy,ready=true){entry.busy=busy;entry.accept.disabled=busy||!ready;entry.dismiss.disabled=busy}
function removeRow(seen,id){const e=seen.get(id);if(e){e.row.remove();seen.delete(id)}}
function clearRows(seen){for(const id of seen.keys())removeRow(seen,id)}
async function mountResidentControlOnly({root,newClient}){
 const client=newClient(),rpc=createOwnerIntercomRpc({controlClient:client,newClient});await client.connect();await rpc.ownerRpc('owner-real-intercom-list',{});
 const {panel,status,pending,end,sync,strip}=residentSurface(root);
 let closed=false,activeCall=null,busy=false,ready=false;const seen=new Map();
 const updateReady=()=>{for(const e of seen.values())busyRow(e,!!e.busy,ready)};
 function row(r){if(seen.has(r.id))return;const e=incomingRow(r);pending.append(e.row);seen.set(r.id,e);busyRow(e,false,ready);sync();
  e.accept.onclick=async()=>{if(!ready||e.busy||!e.row.isConnected)return;busyRow(e,true,ready);try{const a=await rpc.ownerRpc('owner-real-intercom-decision',{callId:r.id,decision:'accept',...callChoice(r)});if(a.state!=='accepted')throw Error('Call not accepted');activeCall=r.id;end.hidden=false;status.textContent='Connecting…';removeRow(seen,r.id);sync()}catch{ready=false;busyRow(e,false,ready);status.textContent='Unable to accept';updateReady();sync()}};
  e.dismiss.onclick=async()=>{if(e.busy||!e.row.isConnected)return;busyRow(e,true,ready);try{await rpc.ownerRpc('owner-real-intercom-decision',{callId:r.id,decision:'reject'});removeRow(seen,r.id);sync()}catch{busyRow(e,false,ready);status.textContent='Unable to dismiss';sync()}};
 }
 async function poll(){if(closed||busy)return;busy=true;try{
  const rows=await rpc.ownerRpc('owner-real-intercom-list',{});if(!Array.isArray(rows))throw Error('Invalid list');
  for(const id of seen.keys())if(!rows.some(r=>r.id===id&&r.state==='requested'))removeRow(seen,id);
  const active=rows.find(r=>r.state==='accepted');activeCall=active?.id??null;end.hidden=!activeCall;
  const host=await rpc.ownerRpc('owner-real-intercom-host-status',{});ready=host?.ready===true&&host?.phase!=='unavailable';
  for(const r of rows)if(r.state==='requested')row(r);updateReady();
  const connected=active&&host?.phase==='connected'&&typeof active.sessionId==='string'&&host.sessionId===active.sessionId&&host.epoch===active.epoch;
  status.textContent=activeCall?connected?'Connected':host?.phase==='waiting-gesture'?'Waiting for room display':!ready?'Room display unavailable':'Connecting…':seen.size&&!ready?'Room display unavailable':'';
 }catch{ready=false;activeCall=null;end.hidden=true;clearRows(seen);status.textContent=''}finally{busy=false;sync()}}
 end.onclick=async()=>{if(!activeCall)return;end.disabled=true;try{await rpc.ownerRpc('owner-real-intercom-end',{callId:activeCall});activeCall=null;end.hidden=true;status.textContent=''}finally{end.disabled=false;sync()}};
 const timer=setInterval(()=>void poll(),750);void poll();return {close(){closed=true;clearInterval(timer);client.close();panel.remove();strip.remove()}};
}
export async function mountResidentIntercom({root,newClient,sdk,createPlaybackGraph,destinationId,referenceSourceId,controlOnly=false}){
 if(controlOnly)return mountResidentControlOnly({root,newClient});
 if(!root||!sdk?.Room||typeof createPlaybackGraph!=='function')throw Error('Intercom media unavailable');
 const controlClient=newClient(),rpc=createOwnerIntercomRpc({controlClient,newClient});
 // No UI control or media until actual paired owner scope is verified.
 await controlClient.connect();await rpc.ownerRpc('owner-real-intercom-list',{});
 const {panel,status,pending,guestVideos,end,sync}=residentSurface(root,true);
 let graph=null,controller=null,admission=null,graphContext=null;const cues=new Map(),seen=new Map();
 const closeGraph=async()=>{const g=graph;graph=null;admission=null;await g?.close?.();const c=graphContext;graphContext=null;await c?.close?.().catch(()=>{})};
 const onIncoming=r=>{if(seen.has(r.id))return;const e=incomingRow(r);pending.append(e.row);seen.set(r.id,e);sync();
  e.accept.onclick=async()=>{if(e.busy||!e.row.isConnected)return;busyRow(e,true);try{if(!graph){graphContext=new AudioContext({sampleRate:48000});const resume=graphContext.resume();await resume;await rpc.fitOutputClock();graph=await createPlaybackGraph({root:guestVideos,current:()=>!!controller?.current(),onReference:rpc.offerReference,mapOutputClock:rpc.mapOutputClock,destinationId,referenceSourceId,context:graphContext});}await controller.accept(r.id,callChoice(r));removeRow(seen,r.id);end.hidden=false;sync()}catch{e.blocked=true;status.textContent='Call audio unavailable';busyRow(e,false,false);await closeGraph();sync()}};
  e.dismiss.onclick=async()=>{if(e.busy||!e.row.isConnected)return;busyRow(e,true);try{await controller.reject(r.id);removeRow(seen,r.id);sync()}catch{status.textContent='Unable to dismiss';busyRow(e,false);sync()}};
 };
 // Keep the existing controller as the authority and media lifecycle. Mirror
 // only the verified list into the pending presentation, so remote cancellation
 // and lost authority cannot leave a stale actionable row behind.
 const ownerRpc=async(path,input)=>{try{const result=await rpc.ownerRpc(path,input);if(path==='owner-real-intercom-list'){if(!Array.isArray(result))throw Error('Invalid list');for(const id of seen.keys())if(!result.some(r=>r.id===id&&r.state==='requested'))removeRow(seen,id);for(const r of result)if(r.state==='requested')onIncoming(r);if(end.hidden)status.textContent=[...seen.values()].some(e=>e.blocked)?'Call audio unavailable':'';sync()}return result}catch(e){if(path==='owner-real-intercom-list'){clearRows(seen);end.hidden=true;status.textContent='';sync()}throw e}};
 controller=createResidentIntercomController({ownerRpc,joinIntercom,sdk,selectMic:rpc.selectMic,openHostPcm:rpc.openHostPcm,
  attachCallAudio:args=>graph.attachCallAudio(args),attachGuestVideo:args=>graph.attachGuestVideo(args),onIncoming,onReceipt:r=>{const k=r.sessionId+':'+r.epoch;if(!cues.has(k))cues.set(k,createConnectedCue({active:()=>{const a=controller.current();return !!a&&a.sessionId===r.sessionId&&a.epoch===r.epoch},play:()=>graphContext&&connectedBeep(graphContext,graphContext.destination,()=>!!controller.current())}));cues.get(k)(r)},
  onState:s=>{status.textContent=s.state==='connected'?'Connected':s.state==='ended'?'':s.state==='authority-unavailable'?'':s.state==='unavailable'?'Call audio unavailable':status.textContent;if(['ended','authority-unavailable','unavailable'].includes(s.state)){end.hidden=true;if(s.state==='authority-unavailable')clearRows(seen);void closeGraph()}sync()}});
 end.onclick=async()=>{end.disabled=true;try{await controller.end();await closeGraph();end.hidden=true;status.textContent=''}finally{end.disabled=false;sync()}};
 controller.start();
 return {close:async()=>{await controller.close();await closeGraph();controlClient.close();panel.remove()}};
}
