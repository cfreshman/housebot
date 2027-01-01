import {createRecordingStemQueue} from './recording-stem-queue.mjs';
import {joinAcceptedHost} from './intercom-host-sender.candidate.mjs';
import {joinIntercom} from './intercom-browser.candidate.mjs';
import {createIntercomPlaybackGraph} from './intercom-playback-graph.mjs';
const root=document.querySelector('#call'),status=document.querySelector('#status'),join=document.querySelector('#join');
let alive=true,graph=null,session=null,ctx=null,media=null,booting=false,clockFit=null,refBusy=false,watch=null;
async function req(path,body={},timeout=2200){const r=await fetch('/intercom/'+path,{method:'POST',headers:{'Content-Type':'application/json','x-housebot-intercom':'1'},body:JSON.stringify(body),cache:'no-store',credentials:'same-origin',signal:AbortSignal.timeout(timeout)});if(!r.ok)throw Error('Accepted call unavailable');return r.json()}
const receipt=x=>void req('receipt',x).catch(()=>{});
const active=a=>alive&&session?.admission?.sessionId===a?.sessionId&&session?.admission?.epoch===a?.epoch;
async function fitClock(){const rows=[];for(let i=0;i<3;i++){const a=performance.now(),v=await req('clock'),b=performance.now();rows.push({base:v.utcMs-(a+b)/2,uncertainty:(b-a)/2+1})}clockFit=rows.sort((a,b)=>a.uncertainty-b.uncertainty)[0]}
const mapOutputClock=t=>clockFit?{outputEstimateUtcMs:clockFit.base+t,clockUncertaintyMs:clockFit.uncertainty}:null;
function reference(r){if(!alive||refBusy||!(r.pcm instanceof ArrayBuffer)||r.frames>2048)return false;refBusy=true;const {pcm,...meta}=r;void req('reference',{meta,pcm:btoa(String.fromCharCode(...new Uint8Array(pcm)))}).catch(()=>{}).finally(()=>{refBusy=false});return true}
function source(r){if(!alive||refBusy||session?.baseOutput!=="rain-speaker"||!(r.pcm instanceof ArrayBuffer)||r.frames>2048)return false;refBusy=true;const {pcm,...meta}=r;void req("source",{meta,pcm:btoa(String.fromCharCode(...new Uint8Array(pcm)))}).catch(()=>{}).finally(()=>{refBusy=false});return true}
 const recordingAllowed=(participantId,c)=>active(c)&&['solo','group'].includes(session?.recording?.mode)&&session.recording.participantIds.includes(participantId);
 const recordingQueue=createRecordingStemQueue({allowed:recordingAllowed,send:r=>{const {pcm,...meta}=r;return req('recording-stem',{meta,pcm:btoa(String.fromCharCode(...new Uint8Array(pcm)))},500)},onStatus:q=>receipt({type:'recording-client',reason:'off='+q.offered+';sent='+q.sent+';deny='+q.denied+';stale='+q.stale+';overflow='+q.overflow+';back='+q.backpressure+';err='+q.transport+';queue='+q.queued})});
 function recordingStem(r){return recordingQueue.offer(r)}
 function updateAdmission(a){const old=session?.admission;if(!old||!a||!active(a)||a.micId!==old.micId||a.policy!==old.policy||a.denoise!==old.denoise||!Number.isSafeInteger(a.micGeneration))return false;Object.assign(old,a);return true}
function updateState(s){if(!s.active||!updateAdmission(s.admission)||s.grant?.sessionId!==session.grant?.sessionId||s.grant?.epoch!==session.grant?.epoch)return false;session.grant=s.grant;session.recording=s.recording;session.presentation=s.presentation;graph?.setRoster(s.grant,s.presentation);return true}
async function subscribe(a,ingest){let running=true;void(async()=>{while(running&&active(a))try{const x=await req('pull');if(!x.active){await close();break}if(x.frame&&running&&active(a)){if(x.frame.meta?.micGeneration!==a.micGeneration){const state=await req('state');if(!updateState(state)){await close();break}}const b=Uint8Array.from(atob(x.frame.pcm),c=>c.charCodeAt(0));ingest({meta:x.frame.meta,pcm:b})}}catch{if(running)await close();break}})();return()=>{running=false}}
async function close(){if(!alive)return;alive=false;recordingQueue.close();clearInterval(watch);await media?.close?.('owner-ended').catch(()=>{});await graph?.close?.().catch(()=>{});await ctx?.close().catch(()=>{});status.textContent='Call ended';join.hidden=true}
async function start(){if(booting||!alive||media)return;booting=true;join.hidden=true;
 try{
  // Resume immediately on owner gesture; if autoplay is unavailable, show
  // the ordinary explicit Join button and never force alternative route.
  ctx=new AudioContext({sampleRate:48000});
  await Promise.race([ctx.resume(),new Promise((_,rej)=>setTimeout(()=>rej(Error('gesture')),700))]);
  if(ctx.state!=='running')throw Error('gesture');
  session=await req('state');if(!session.active||!session.grant?.accepted||session.grant.role!=='resident')throw Error('unavailable');
  await fitClock();
  graph=await createIntercomPlaybackGraph({root,current:()=>alive&&!!session,context:ctx,destinationId:session.destinationId,referenceSourceId:session.referenceSourceId,mapOutputClock,onReference:reference,onReceipt:receipt,outputMode:session.baseOutput==='rain-speaker'?'base-source':'browser',onSource:source,recordingAllowed,onRecordingStem:recordingStem,recordingHealth:true});
  graph.setRoster(session.grant,session.presentation);
  media=await joinAcceptedHost({joinIntercom,sdk:globalThis.LivekitClient,grant:session.grant,admission:session.admission,isAccepted:active,subscribeHostPcm:subscribe,attachCallAudio:graph.attachCallAudio,attachGuestVideo:graph.attachGuestVideo,refreshRoster:async()=>{const s=await req('state');return updateState(s)?s.grant:null},onReceipt:receipt,onState:s=>{if(s.connection==='disconnected')void close()}});
  if(!alive){await media.close();return}
  status.textContent='Intercom connected';receipt({type:'connected'});
  watch=setInterval(async()=>{try{const s=await req('state');if(!updateState(s))await close();else media?.applyRoster?.(s.grant)}catch{await close()}},700);
 }catch(e){await graph?.close?.().catch(()=>{});graph=null;await ctx?.close().catch(()=>{});ctx=null;if(alive){if(e.message==='gesture'){status.textContent='Accepted call: click Join to enable audio';join.hidden=false;receipt({type:'waiting-gesture'})}else{status.textContent='Intercom unavailable';receipt({type:'unavailable'})}}}finally{booting=false}
}
join.onclick=start;window.addEventListener('pagehide',()=>void close(),{once:true});
void start();


