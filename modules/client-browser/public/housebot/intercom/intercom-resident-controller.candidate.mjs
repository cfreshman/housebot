// PC resident console controller. The ownerRpc implementation must reuse the
// existing paired owner credential; browser caller never supplies raw keys.
import {joinAcceptedHost} from './intercom-host-sender.candidate.mjs';
export function createResidentIntercomController({ownerRpc,joinIntercom,sdk,selectMic,openHostPcm,attachCallAudio,attachGuestVideo,onIncoming=()=>{},onState=()=>{},onReceipt=()=>{},pollMs=750}){
 const notified=new Set();let current=null,media=null,watch=null,closed=false,busy=Promise.resolve();
 const queue=f=>{const p=busy.then(f);busy=p.catch(()=>{});return p};
 const path=x=>'owner-real-intercom-'+x;
 const isAccepted=a=>!closed&&current===a&&a.active===true;
 async function stop(){const a=current;current=null;if(a)a.active=false;const m=media;media=null;await m?.close()}
 async function connect(callId,choice){
  const g=await ownerRpc(path('grant'),{callId});
  if(g?.accepted!==true||g.role!=='resident'||!g.sessionId||!Number.isInteger(g.epoch))throw Error('Accepted owner grant required');
  const mic=await selectMic(choice);if(!mic?.id||!Number.isInteger(mic.generation))throw Error('Actual selected room microphone unavailable');
  await stop();const a={sessionId:g.sessionId,epoch:g.epoch,callId,micId:mic.id,micGeneration:mic.generation,policy:choice.policy??'call-only',denoise:choice.denoise===true,active:true};
  current=a;
  try{media=await joinAcceptedHost({joinIntercom,sdk,grant:g,admission:a,isAccepted,subscribeHostPcm:async(admission,ingest)=>openHostPcm(admission,ingest),attachCallAudio,attachGuestVideo,refreshRoster:async()=>{const fresh=await ownerRpc(path('grant'),{callId});return fresh.sessionId===a.sessionId&&fresh.epoch===a.epoch?fresh:null},onState,onReceipt});onState({state:'connected',sessionId:a.sessionId,epoch:a.epoch});return {sessionId:a.sessionId,epoch:a.epoch}}
  catch(e){await stop();onState({state:'unavailable'});throw e}
 }
 async function poll(){const rows=await ownerRpc(path('list'),{});if(!Array.isArray(rows))throw Error('Invalid list');
  for(const r of rows)if(r.state==='requested'&&!notified.has(r.id)){notified.add(r.id);onIncoming(r)}
  if(current){const a=current;const same=rows.filter(r=>r.sessionId===a.sessionId&&r.state==='accepted');if(!same.length){await stop();onState({state:'ended'})}
   else if(same[0].epoch!==a.epoch){const choice={policy:a.policy,denoise:a.denoise,micId:a.micId};await stop();await connect(same[0].id,choice)}}
  return rows;
 }
 return {
  start(){if(!watch&&!closed){watch=setInterval(()=>void queue(poll).catch(async()=>{await stop();onState({state:'authority-unavailable'})}),pollMs);void queue(poll).catch(()=>{})}},
  accept(callId,{allowGuestVideo=false,policy='call-only',denoise=false,micId=null}={}){return queue(async()=>{if(!['call-only','all-known'].includes(policy))throw Error('Invalid call audio mode');const r=await ownerRpc(path('decision'),{callId,decision:'accept',allowGuestVideo:allowGuestVideo===true});if(r.state!=='accepted')throw Error('Acceptance not confirmed');const p=r.audioPolicy;if(p&&(!['call-only','all-known'].includes(p.policy)||typeof p.denoise!=='boolean'))throw Error('Invalid accepted audio policy');if(current?.sessionId===r.sessionId){await media?.refreshRoster();return {sessionId:current.sessionId,epoch:current.epoch}}return connect(callId,{policy:p?.policy??'call-only',denoise:p?.denoise??false,micId})})},
  reject(callId){return queue(()=>ownerRpc(path('decision'),{callId,decision:'reject'}))},
  end(){return queue(async()=>{const id=current?.callId;await stop();if(id)return ownerRpc(path('end'),{callId:id})})},
  close(){closed=true;clearInterval(watch);watch=null;return queue(stop)},
  current:()=>current?{...current}:null
 };
}
