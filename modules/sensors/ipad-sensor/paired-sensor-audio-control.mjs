import{randomBytes}from'node:crypto';import{sourceProof}from'./paired_audio_source_contract.mjs';
const op='microphone.live.owner',types=new Set(['audio-livekit-capabilities','audio-livekit-open','audio-livekit-lease','audio-livekit-stop']);
export const AUDIO_SOURCE_TYPES=types;
export function createPairedSensorAudioControl({lookup,configured,ownerRequest,receiver,clock=Date.now,monotonic=()=>performance.now()}){
 if(![lookup,configured,ownerRequest,receiver?.open,receiver?.close,receiver?.lease].every(x=>typeof x==='function'))throw Error('Existing paired owner receiver required');
 const active=new Map(),pending=new Set(),k=(v,s)=>JSON.stringify([v,s]),deny=()=>{throw Object.assign(Error('Owner mic unavailable'),{authorityDenied:true})};
 async function proof(v,m){const r=await lookup(v,m.sourceId);return await configured(v,m.sourceId)===true&&sourceProof({viewerId:v,sourceId:m.sourceId,sourceEpoch:m.sourceEpoch,registry:r,now:clock()})?r:null}
 const req=(verb,x)=>ownerRequest('owner-sensor-audio-epoch-'+verb,x);
 const bind=a=>({viewerId:a.viewerId,sourceId:a.sourceId,sourceEpoch:a.sourceEpoch,epoch:a.epoch,op});
 async function end(a){if(!a||a.closed)return false;a.closed=true;active.delete(k(a.viewerId,a.sourceId));try{await receiver.close(a.receiver)}finally{await req('close',bind(a))}return true}
 async function lease(a){if(!a||a.closed)deny();const p=await proof(a.viewerId,a);if(!p){await end(a);deny()}const t=monotonic();let r;try{r=await req('lease',{...bind(a),sourceObservedAt:p.observedAt})}catch{await end(a);deny()}const remain=Math.floor(r?.validForMs-(monotonic()-t));if(a.closed||r?.allowed!==true||r.epoch!==a.epoch||r.sourceEpoch!==a.sourceEpoch||remain<1||r.validForMs>1500){await end(a);deny()}try{await receiver.lease(a.receiver,{allowed:true,epoch:a.epoch,sourceEpoch:a.sourceEpoch,validForMs:remain,validUntilUtcMs:clock()+remain})}catch{await end(a);deny()};return{allowed:true,epoch:a.epoch,sourceEpoch:a.sourceEpoch,validForMs:remain}}
 async function execute(viewerId,m,body){if(!types.has(m?.type)||body?.byteLength!==0||typeof viewerId!=='string'||m.viewerId!==undefined||m.ownerId!==undefined||m.op!==op)deny();const key=k(viewerId,m.sourceId),p=await proof(viewerId,m);
  if(m.type==='audio-livekit-capabilities')return{ok:true,type:m.type,sourceId:m.sourceId,available:!!p,serverLease:!!p};
  let a=active.get(key);
  if(m.type==='audio-livekit-stop'){if(!a||a.epoch!==m.epoch||a.sourceEpoch!==m.sourceEpoch)deny();await end(a);return{ok:true,closed:true}}
  if(m.type==='audio-livekit-lease'){if(!a||a.epoch!==m.epoch||a.sourceEpoch!==m.sourceEpoch)deny();return{ok:true,...await lease(a)}}
  if(!p||pending.has(key)||m.epoch!==undefined)deny();pending.add(key);
  try{if(a)await end(a);const g=await req('open',{viewerId,sourceId:m.sourceId,sourceEpoch:m.sourceEpoch,op,sourceObservedAt:p.observedAt});
   if(g?.op!==op||g.sourceId!==m.sourceId||g.sourceEpoch!==m.sourceEpoch||g.audio!==true||g.video!==false||g.e2eeRequired!==true||g.serverLease!==true)deny();
   a={viewerId,sourceId:g.sourceId,sourceEpoch:g.sourceEpoch,epoch:g.epoch,receiver:null,closed:false};active.set(key,a);const mediaKey=randomBytes(32).toString('base64url');
   const common={op,sourceId:g.sourceId,sourceEpoch:g.sourceEpoch,epoch:g.epoch,url:g.url,room:g.room,publisherIdentity:g.publisherIdentity,expiresAt:g.expiresAt,audio:true,video:false,e2eeRequired:true,key:mediaKey};
   try{a.receiver=await receiver.open({...common,receiverIdentity:g.receiverIdentity,token:g.receiverToken,receiverOnly:true});if(!a.receiver||!await proof(viewerId,m))deny();await lease(a);if(a.closed)deny();return{...common,type:'audio-livekit-grant',ok:true,acceptedOwnerCommand:true,token:g.publisherToken}}
   catch(e){await end(a);throw e}
  }finally{pending.delete(key)}
 }
 return{execute,async close(){await Promise.allSettled([...active.values()].map(end))}}
}
