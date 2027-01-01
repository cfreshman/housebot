// Resident console surface. Source-only; route injection is explicitly controlled
// by the existing paired Housebot publisher.
import {createOwnerIntercomRpc} from './intercom-owner-rpc.candidate.mjs';
import {createResidentIntercomController} from './intercom-resident-controller.candidate.mjs';
import {joinIntercom} from './intercom-browser.candidate.mjs';
import {createConnectedCue,connectedBeep} from './intercom-cues.mjs';
async function mountResidentControlOnly({root,newClient}){
 const client=newClient(),rpc=createOwnerIntercomRpc({controlClient:client,newClient});await client.connect();await rpc.ownerRpc('owner-real-intercom-list',{});
 const panel=document.createElement('section');panel.className='housebot-panel intercom';panel.setAttribute('aria-label','Resident intercom');
 const h=document.createElement('h2'),status=document.createElement('p'),pending=document.createElement('div'),end=document.createElement('button');h.textContent='Intercom';status.textContent='Selected room display';end.textContent='End call';end.hidden=true;panel.append(h,status,pending,end);root.append(panel);
 let closed=false,activeCall=null,busy=false;const seen=new Map();
 function row(r){if(seen.has(r.id))return;const wrap=document.createElement('div'),p=document.createElement('p'),accept=document.createElement('button'),decline=document.createElement('button'),mode=document.createElement('select'),denoise=document.createElement('label'),check=document.createElement('input'),video=document.createElement('label'),allowVideo=document.createElement('input');p.textContent=r.callerName+' requests '+(r.kind==='video'?'audio + optional guest video':'audio');accept.textContent='Accept';decline.textContent='Decline';
  for(const [value,text]of [['call-only','Room ambience (remove call voices)'],['all-known','Remove all known speaker playback']]){const o=document.createElement('option');o.value=value;o.textContent=text;mode.append(o)}
  check.type='checkbox';denoise.append(check,document.createTextNode(' Ambient noise reduction'));allowVideo.type='checkbox';video.append(allowVideo,document.createTextNode(' Allow guest video'));video.hidden=r.kind!=='video';
  wrap.append(p,mode,denoise,video,accept,decline);pending.append(wrap);seen.set(r.id,wrap);
  accept.onclick=async()=>{accept.disabled=decline.disabled=true;try{const a=await rpc.ownerRpc('owner-real-intercom-decision',{callId:r.id,decision:'accept',allowGuestVideo:allowVideo.checked,policy:mode.value,denoise:check.checked});if(a.state!=='accepted')throw Error('Call not accepted');activeCall=r.id;end.hidden=false;status.textContent='Accepted. Connecting room display...';wrap.remove();seen.delete(r.id)}catch{accept.disabled=decline.disabled=false;status.textContent='Unable to accept'}};
  decline.onclick=async()=>{accept.disabled=decline.disabled=true;try{await rpc.ownerRpc('owner-real-intercom-decision',{callId:r.id,decision:'reject'});wrap.remove();seen.delete(r.id)}catch{accept.disabled=decline.disabled=false}};
 }
 async function poll(){if(closed||busy)return;busy=true;try{const rows=await rpc.ownerRpc('owner-real-intercom-list',{});for(const r of rows)if(r.state==='requested')row(r);for(const [id,n]of seen)if(!rows.some(r=>r.id===id&&r.state==='requested')){n.remove();seen.delete(id)}const active=rows.find(r=>r.state==='accepted');activeCall=active?.id??null;end.hidden=!activeCall;const host=await rpc.ownerRpc('owner-real-intercom-host-status',{});status.textContent=activeCall?host?.phase==='connected'?'Connected on room display':host?.phase==='waiting-gesture'?'Accepted. Tap Join on the room display.':host?.phase==='unavailable'?'Room display unavailable':'Accepted. Connecting room display...':host?.ready?'Room display ready':'Room display unavailable'}catch{status.textContent='Intercom unavailable'}finally{busy=false}}
 end.onclick=async()=>{if(!activeCall)return;end.disabled=true;try{await rpc.ownerRpc('owner-real-intercom-end',{callId:activeCall});activeCall=null;end.hidden=true;status.textContent='Call ended'}finally{end.disabled=false}};
 const timer=setInterval(()=>void poll(),750);void poll();return {close(){closed=true;clearInterval(timer);client.close();panel.remove()}};
}
export async function mountResidentIntercom({root,newClient,sdk,createPlaybackGraph,destinationId,referenceSourceId,controlOnly=false}){
 if(controlOnly)return mountResidentControlOnly({root,newClient});
 if(!root||!sdk?.Room||typeof createPlaybackGraph!=='function')throw Error('Intercom media unavailable');
 const controlClient=newClient(),rpc=createOwnerIntercomRpc({controlClient,newClient});
 // No UI control or media until actual paired owner scope is verified.
 await controlClient.connect();await rpc.ownerRpc('owner-real-intercom-list',{});
 const panel=document.createElement('section');panel.className='housebot-panel intercom';panel.setAttribute('aria-label','Resident intercom');
 const header=document.createElement('h2');header.textContent='Intercom';const status=document.createElement('p');status.textContent='Ready';const pending=document.createElement('div');const guestVideos=document.createElement('div');const end=document.createElement('button');end.textContent='End call';end.hidden=true;
 panel.append(header,status,pending,guestVideos,end);root.append(panel);
 let graph=null,controller=null,admission=null,graphContext=null;const cues=new Map();
 const closeGraph=async()=>{const g=graph;graph=null;admission=null;await g?.close?.();const c=graphContext;graphContext=null;await c?.close?.().catch(()=>{})};
 const onIncoming=r=>{const row=document.createElement('div'),label=document.createElement('p'),accept=document.createElement('button'),decline=document.createElement('button'),mode=document.createElement('select'),denoise=document.createElement('label'),check=document.createElement('input'),video=document.createElement('label'),allowVideo=document.createElement('input');
  row.dataset.callId=r.id;label.textContent=r.callerName+' requests '+(r.kind==='video'?'audio + optional guest video':'audio');
  accept.textContent='Accept';decline.textContent='Decline';for(const [value,text]of [['call-only','Room ambience (remove call voices)'],['all-known','Remove all known speaker playback']]){const o=document.createElement('option');o.value=value;o.textContent=text;mode.append(o)}
  check.type='checkbox';denoise.append(check,document.createTextNode(' Ambient noise reduction'));allowVideo.type='checkbox';video.append(allowVideo,document.createTextNode(' Allow guest video'));video.hidden=r.kind!=='video';
  row.append(label,mode,denoise,video,accept,decline);pending.append(row);
  accept.onclick=async()=>{accept.disabled=decline.disabled=true;try{if(!graph){graphContext=new AudioContext({sampleRate:48000});const resume=graphContext.resume();await resume;await rpc.fitOutputClock();graph=await createPlaybackGraph({root:guestVideos,current:()=>!!controller?.current(),onReference:rpc.offerReference,mapOutputClock:rpc.mapOutputClock,destinationId,referenceSourceId,context:graphContext});}await controller.accept(r.id,{allowGuestVideo:allowVideo.checked,policy:mode.value,denoise:check.checked});row.remove();end.hidden=false}catch{status.textContent='Call audio unavailable';accept.disabled=decline.disabled=false;await closeGraph()}};
  decline.onclick=async()=>{decline.disabled=accept.disabled=true;try{await controller.reject(r.id);row.remove()}catch{status.textContent='Unable to decline';decline.disabled=accept.disabled=false}};
 };
 controller=createResidentIntercomController({ownerRpc:rpc.ownerRpc,joinIntercom,sdk,selectMic:rpc.selectMic,openHostPcm:rpc.openHostPcm,
  attachCallAudio:args=>graph.attachCallAudio(args),attachGuestVideo:args=>graph.attachGuestVideo(args),onIncoming,onReceipt:r=>{const k=r.sessionId+':'+r.epoch;if(!cues.has(k))cues.set(k,createConnectedCue({active:()=>{const a=controller.current();return !!a&&a.sessionId===r.sessionId&&a.epoch===r.epoch},play:()=>graphContext&&connectedBeep(graphContext,graphContext.destination,()=>!!controller.current())}));cues.get(k)(r)},
  onState:s=>{status.textContent=s.state==='connected'?'Connected':s.state==='ended'?'Call ended':s.state==='authority-unavailable'?'Intercom unavailable':s.state==='unavailable'?'Call audio unavailable':status.textContent;if(['ended','authority-unavailable','unavailable'].includes(s.state)){end.hidden=true;void closeGraph()}}});
 end.onclick=async()=>{end.disabled=true;try{await controller.end();await closeGraph();end.hidden=true;status.textContent='Call ended'}finally{end.disabled=false}};
 controller.start();
 return {close:async()=>{await controller.close();await closeGraph();controlClient.close();panel.remove()}};
}
