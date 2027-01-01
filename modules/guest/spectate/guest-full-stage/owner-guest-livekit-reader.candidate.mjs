import {randomBytes} from 'node:crypto';
const bindingSame=(a,b)=>a&&b&&['sourceId','op','layer','sourceEpoch','codec','width','height','rtspPort','path','transport'].every(k=>a[k]===b[k]);
const uuid=x=>typeof x==='string'&&/^[0-9a-f-]{36}$/.test(x);
const trustedEndpoint=(received,expected)=>{try{const a=new URL(received),b=new URL(expected);return a.protocol==='wss:'&&!a.username&&!a.password&&!a.search&&!a.hash&&a.href===b.href}catch{return false}};
export function createOwnerGuestLiveKitReader({resolveSource,supervisor,ownerRequest,journal,clock=Date.now,origin}) {
 if(![resolveSource,ownerRequest].every(f=>typeof f==='function')||!supervisor||!journal||!origin)throw Error('missing owner integration');
 const sessions=new Map();let queue=Promise.resolve(),recovered=false;
 const serial=f=>{const p=queue.then(f);queue=p.catch(()=>{});return p};
 async function close(s){
  s.closed=true;
  if(s.handle&&!await supervisor.stop(s.handle))throw Error('native publisher stop unconfirmed');
  const r=await ownerRequest('owner-video-epoch-close',{epoch:s.epoch});if(r?.closed!==true)throw Error('room close unconfirmed');
  await journal.close(s.epoch);s.secret?.fill(0);sessions.delete(s.sessionKey);
 }
 async function recover(){
  if(recovered)return;
  // After owner worker crash the native process sees EOF and local monotonic lease
  // expiry. Never reopen an old room or key. Cloud close is authoritative.
  for(const r of await journal.pending()){
   const closed=await ownerRequest('owner-video-epoch-close',{epoch:r.epoch});
   if(closed?.closed!==true)throw Error('old room close unconfirmed');
   await journal.close(r.epoch);
  }
  recovered=true;
 }
 async function call(j){return serial(async()=>{
  if(!['camera.live.read','kiosk.live.read'].includes(j?.op)||j.layer!=='full'||!['livekit-open','livekit-close'].includes(j.action)||!uuid(j.id)||!j.owner||!j.grantId||!j.resource||j.expires<=clock())throw Error('exact claimed camera job required');
  await recover();const sessionKey=JSON.stringify([j.op,j.resource,j.layer]);let s=sessions.get(sessionKey);
  if(j.action==='livekit-close'){
   if(!s||s.epoch!==j.streamId||s.ownerId!==j.owner||!s.viewers.has(j.grantId))return {closed:true};
   const result=await ownerRequest('owner-video-epoch-release',{jobId:j.id,epoch:s.epoch});if(!result||result.released!==true)throw Error('viewer release unconfirmed');s.viewers.delete(j.grantId);if(!s.viewers.size)await close(s);return {closed:true};
  }
  const b=await resolveSource({op:j.op,sourceId:j.resource,layer:j.layer});
  if(!b)throw Error('registered video unavailable');
  if(s&&(!bindingSame(b,s.binding)||s.closed||!supervisor.status(s.epoch)?.active)){await close(s);s=null}
  if(!s){
   const o=await ownerRequest('owner-video-epoch-open',{jobId:j.id,sourceEpoch:b.sourceEpoch,codec:b.codec,width:b.width,height:b.height});
   if(!uuid(o?.epoch))throw Error('owner publisher grant unavailable');
   // An authenticated issuer may have already reserved its exact room even
   // when another response field is invalid. Journal the epoch before checking
   // the transport endpoint and compensate by closing on any startup failure.
   s={sessionKey,sourceId:j.resource,ownerId:j.owner,binding:b,epoch:o.epoch,room:o.room,publisherIdentity:o.publisherIdentity,secret:randomBytes(32),viewers:new Set(),handle:null};
   sessions.set(sessionKey,s);
   try{await journal.intent({epoch:s.epoch,sourceId:j.resource,sourceEpoch:b.sourceEpoch});
    if(!o.room||!o.publisherIdentity||!trustedEndpoint(o.url,origin)||!o.token||!Number.isFinite(o.expiresAt)||o.expiresAt<=clock())throw Error('owner publisher grant unavailable');
    s.handle=await supervisor.start({ownerId:j.owner,grantId:j.grantId,epoch:s.epoch,binding:b,publisherToken:o.token,room:o.room,publisherIdentity:o.publisherIdentity,key:Buffer.from(s.secret.toString('base64url'),'utf8')});
    if(!supervisor.status(s.epoch)?.receipt?.frames)throw Error('publisher frame receipt unavailable');
   }catch(e){await close(s);throw e}
  }
  try{
  if(s.ownerId!==j.owner||j.expires<=clock())throw Error('claimed job expired');
  const g=await ownerRequest('owner-video-epoch-grant',{jobId:j.id,epoch:s.epoch});
  if(!g?.token||!g.viewerIdentity||g.epoch!==s.epoch||g.room!==s.room||g.publisherIdentity!==s.publisherIdentity||g.expiresAt<=clock())throw Error('viewer grant unavailable');
  s.viewers.add(j.grantId);
  return {type:'guest-livekit-video-grant',resource:j.resource,op:j.op,layer:j.layer,audio:false,epoch:s.epoch,room:s.room,publisherIdentity:s.publisherIdentity,viewerIdentity:g.viewerIdentity,codec:b.codec,width:b.width,height:b.height,token:g.token,key:s.secret.toString('base64url'),expiresAt:g.expiresAt};
  }catch(e){if(s.viewers.size===0)await close(s);throw e}
 })}
 async function reconcile(ids){return serial(async()=>{for(const s of [...sessions.values()])if(!supervisor.status(s.epoch)?.active||[...s.viewers].some(id=>!ids.includes(id)))await close(s)})}
 async function shutdown(){return serial(async()=>{let failed=false;for(const s of [...sessions.values()])try{await close(s)}catch{failed=true}if(failed)throw Error('owner epoch cleanup pending')})}
 return {call,reconcile,shutdown,recover:()=>serial(recover)};
}
