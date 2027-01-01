// Owner-only paired sensor LiveKit audio, not Guest/Intercom authority.
// Injection-only stage: does not contact a server, open room or activate media.
const sid=x=>typeof x==='string'&&/^browser-[a-f0-9]{24}$/.test(x);
const id=x=>typeof x==='string'&&x.length>0&&x.length<=150;
export function sourceProof({viewerId,sourceId,sourceEpoch,registry,now=Date.now()}){
 if(!id(viewerId)||!sid(sourceId)||!id(sourceEpoch)||!registry||registry.viewerId!==viewerId||registry.sourceId!==sourceId||registry.kind!=='microphone'||registry.sourceEpoch!==sourceEpoch||registry.shareActive!==true||!Number.isFinite(registry.observedAt)||Math.abs(now-registry.observedAt)>5000)return false;
 return true;
}
export function tokenGrants({room,publisherIdentity,receiverIdentity}){
 if(!/^hb-sensor-a-[a-f0-9-]+$/.test(room)||!id(publisherIdentity)||!id(receiverIdentity)||publisherIdentity===receiverIdentity)throw Error('isolated owner sensor room required');
 return {publisher:{identity:publisherIdentity,grant:{room,roomJoin:true,canPublish:true,canSubscribe:false,canPublishData:false,canPublishSources:['microphone']}},
 receiver:{identity:receiverIdentity,grant:{room,roomJoin:true,canPublish:false,canSubscribe:true,canPublishData:false}}};
}
export function grantValid(g,a,trustedUrl,now=Date.now()){
 try{return g?.type==='audio-livekit-grant'&&g.ok===true&&g.acceptedOwnerCommand===true&&g.sourceId===a.sourceId&&g.sourceEpoch===a.sourceEpoch&&g.op==='microphone.live.owner'&&g.audio===true&&g.video===false&&g.e2eeRequired===true&&new URL(g.url).href===new URL(trustedUrl).href&&new URL(g.url).protocol==='wss:'&&/^hb-sensor-a-[a-f0-9-]+$/.test(g.room)&&id(g.epoch)&&id(g.publisherIdentity)&&typeof g.token==='string'&&g.token.length>32&&g.token.length<=8192&&typeof g.key==='string'&&/^[A-Za-z0-9_-]{43}$/.test(g.key)&&Number.isFinite(g.expiresAt)&&g.expiresAt>now&&g.expiresAt<=now+30000}catch{return false}
}
export function eligiblePublication({participant,pub,grant,lease,now=Date.now()}){
 return !!(lease?.valid===true&&lease.epoch===grant.epoch&&lease.sourceEpoch===grant.sourceEpoch&&lease.validUntil>now&&participant?.identity===grant.publisherIdentity&&pub?.kind==='audio'&&pub?.source==='microphone'&&pub?.e2ee===true&&id(pub.sid));
}
export function createEpochLifecycle({lookup,issue,renew,close,receiver,clock=Date.now}){
 const active=new Map();
 const key=(v,s)=>v+'\u0000'+s;
 async function end(v,s){const k=key(v,s),a=active.get(k);if(!a)return false;active.delete(k);try{await receiver.close(a.receiver)}finally{await close(a)}return true}
 async function start(m){
  // Explicit owner command & current exact fresh local source proof, no blanket scope.
  if(m?.ownerCommand!==true||!sourceProof({...m,registry:await lookup(m.viewerId,m.sourceId),now:clock()}))throw Error('owner source unavailable');
  await end(m.viewerId,m.sourceId);
  const g=await issue(m);
  if(!g||g.sourceId!==m.sourceId||g.sourceEpoch!==m.sourceEpoch||!id(g.epoch))throw Error('exact epoch grant required');
  const a={...m,epoch:g.epoch,receiver:null};
  try{a.receiver=await receiver.open(g);if(!a.receiver)throw Error('receiver not ready');active.set(key(m.viewerId,m.sourceId),a);return g}
  catch(e){if(a.receiver)await receiver.close(a.receiver);await close(a);throw e}
 }
 async function lease(m){
  const a=active.get(key(m.viewerId,m.sourceId));if(!a||a.epoch!==m.epoch||a.sourceEpoch!==m.sourceEpoch)return false;
  if(!sourceProof({...m,registry:await lookup(m.viewerId,m.sourceId),now:clock()})){await end(m.viewerId,m.sourceId);return false}
  const r=await renew(a);if(r?.allowed!==true||r.epoch!==a.epoch||r.validForMs<=0||r.validForMs>1500){await end(m.viewerId,m.sourceId);return false}return true;
 }
 return {start,lease,end};
}

