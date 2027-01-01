import {randomBytes} from 'node:crypto';
export const LIVEKIT_SOURCE_TYPES=new Set(['video-livekit-capabilities','video-livekit-open','video-livekit-lease','video-livekit-status','video-livekit-stop']);
const id=x=>typeof x==='string'&&/^browser-[a-f0-9]{24}$/.test(x);
const uuid=x=>typeof x==='string'&&/^[a-f0-9-]{36}$/.test(x);
const dims=x=>Number.isSafeInteger(x?.width)&&x.width>0&&x.width<=4096&&Number.isSafeInteger(x?.height)&&x.height>0&&x.height<=4096;
const deny=()=>{throw Object.assign(Error('Paired source unavailable'),{authorityDenied:true})};
// Viewer comes only from the existing authenticated/decrypted sensor lane.
// Cloud callbacks must create and independently expire exact owner epochs.
// The owner receiver holds the key locally; cloud issuer receives no E2EE key.
export function createPairedSensorLiveKitControl({lookupOwnedSource,configured,issue,renewEpoch,closeEpoch,startReceiver,stopReceiver,receiverReceipt,origin,clock=Date.now}){
 if(![lookupOwnedSource,configured,issue,renewEpoch,closeEpoch,startReceiver,stopReceiver,receiverReceipt].every(f=>typeof f==='function')||typeof origin!=='string'||!origin.startsWith('wss://'))throw Error('explicit paired source control integration required');
 const active=new Map(),pending=new Set();
 const k=(viewerId,sourceId)=>JSON.stringify([viewerId,sourceId]);
 async function source(viewerId,m){
  if(typeof viewerId!=='string'||!viewerId||!id(m?.sourceId))deny();
  const x=await lookupOwnedSource(viewerId,m.sourceId);
  if(!x||x.sourceId!==m.sourceId||x.kind!=='camera'||!uuid(x.sourceEpoch)||!dims(x)||!Number.isFinite(x.observedAt)||clock()-x.observedAt>5000||x.observedAt-clock()>500)deny();
  return x;
 }
 async function close(s){
  s.closed=true;
  try{await stopReceiver(s.receiver)}catch{}
  const result=await closeEpoch({viewerId:s.viewerId,epoch:s.epoch,sourceId:s.sourceId,sourceEpoch:s.sourceEpoch});
  if(result?.closed!==true)throw Error('Source epoch closure unconfirmed');
  s.key.fill(0);active.delete(k(s.viewerId,s.sourceId));
 }
 async function execute(viewerId,m,body=new Uint8Array()){
  if(!LIVEKIT_SOURCE_TYPES.has(m?.type))return undefined;
  if(body.byteLength!==0||!id(m?.sourceId)||typeof viewerId!=='string'||!viewerId)deny();
  const key=k(viewerId,m.sourceId),selected=await configured(m.sourceId);
  if(m.type==='video-livekit-capabilities'){
   if(!selected)return {ok:true,type:m.type,sourceId:m.sourceId,available:false};
   await source(viewerId,m);return {ok:true,type:m.type,sourceId:m.sourceId,available:true,mode:'paired-livekit-plus-jpeg',serverLease:true};
  }
  if(!selected||!uuid(m.sourceEpoch))deny();
  if(m.type==='video-livekit-open'){
   if(pending.has(key))deny();pending.add(key);
   try{
    const x=await source(viewerId,m);if(x.sourceEpoch!==m.sourceEpoch||!dims(m)||!Number.isFinite(m.frameRate)||m.frameRate<=0||m.frameRate>120)deny();
    const old=active.get(key);if(old)await close(old);
    const g=await issue({viewerId,sourceId:x.sourceId,sourceEpoch:x.sourceEpoch,width:m.width,height:m.height});
    if(!uuid(g?.epoch)||new URL(g.url).href!==new URL(origin).href||!g.room||!g.publisherIdentity||!g.publisherToken||!g.receiverToken||g.expiresAt<=clock()||g.serverLease!==true)deny();
    const s={viewerId,sourceId:x.sourceId,sourceEpoch:x.sourceEpoch,epoch:g.epoch,key:randomBytes(32),receiver:null,closed:false,lastRenew:0};
    active.set(key,s);
    try{
     s.receiver=await startReceiver({sourceId:s.sourceId,sourceEpoch:s.sourceEpoch,epoch:s.epoch,room:g.room,publisherIdentity:g.publisherIdentity,token:g.receiverToken,key:s.key.toString('base64url'),url:origin,requestedWidth:m.width,requestedHeight:m.height,requestedFrameRate:Math.min(30,m.frameRate)});
     if(!s.receiver)throw Error('Owner receiver unavailable');
    }catch(e){await close(s);throw e}
    return {ok:true,type:'video-livekit-grant',sourceId:s.sourceId,sourceEpoch:s.sourceEpoch,op:'camera.live.read',layer:'full',audio:false,acceptedOwnerCommand:true,epoch:s.epoch,room:g.room,publisherIdentity:g.publisherIdentity,token:g.publisherToken,key:s.key.toString('base64url'),url:origin,expiresAt:g.expiresAt};
   }finally{pending.delete(key)}
  }
  const s=active.get(key);
  if(m.type==='video-livekit-stop'&&!s)return {ok:true,type:m.type,sourceId:m.sourceId,epoch:m.epoch,closed:true};
  if(!s||s.closed||s.epoch!==m.epoch||s.sourceEpoch!==m.sourceEpoch)deny();
  if(m.type==='video-livekit-stop'){await close(s);return {ok:true,type:m.type,sourceId:s.sourceId,epoch:s.epoch,closed:true};}
  let x;try{x=await source(viewerId,m)}catch{await close(s);deny()}
  if(x.sourceEpoch!==s.sourceEpoch){await close(s);deny()}
  if(m.type==='video-livekit-lease'){
   let r;try{r=await renewEpoch({viewerId,sourceId:s.sourceId,sourceEpoch:s.sourceEpoch,epoch:s.epoch})}catch(e){if(e?.authorityDenied===true){try{await close(s)}catch{};deny()}throw e}
   if(r?.allowed!==true||r.epoch!==s.epoch||r.sourceEpoch!==s.sourceEpoch||!Number.isFinite(r.validForMs)||r.validForMs<=0||r.validForMs>5000){await close(s);deny()}
   s.lastRenew=clock();return {ok:true,type:m.type,sourceId:s.sourceId,sourceEpoch:s.sourceEpoch,epoch:s.epoch,allowed:true,validForMs:r.validForMs};
  }
  const r=await receiverReceipt(s.receiver);
  const ready=r?.sourceId===s.sourceId&&r.sourceEpoch===s.sourceEpoch&&r.epoch===s.epoch&&r.e2ee===true&&r.ready===true&&Number.isSafeInteger(r.framesDecoded)&&r.framesDecoded>0&&Number.isFinite(r.observedAt)&&clock()-r.observedAt>=-500&&clock()-r.observedAt<5000;
  return {ok:true,type:'video-livekit-status',sourceId:s.sourceId,sourceEpoch:s.sourceEpoch,epoch:s.epoch,inboundVideo:{ready,...(ready?{framesDecoded:r.framesDecoded,observedAt:r.observedAt,width:r.width,height:r.height,codec:r.codec,decodedFps:r.decodedFps,fullRate:r.fullRate===true}:{} )}};
 }
 async function localSource(sourceId){for(const s of active.values()){if(s.sourceId!==sourceId||s.closed)continue;try{const x=await source(s.viewerId,{sourceId});if(x.sourceEpoch!==s.sourceEpoch)continue;const r=await receiverReceipt(s.receiver);if(r?.sourceId!==sourceId||r.sourceEpoch!==s.sourceEpoch||r.epoch!==s.epoch||r.e2ee!==true||r.ready!==true||r.fullRate!==true||r.codec!=='h264'||!Number.isSafeInteger(r.framesDecoded)||r.framesDecoded<1)return null;return{sourceId,sourceEpoch:s.sourceEpoch,viewerId:s.viewerId,width:r.width,height:r.height,codec:r.codec,ready:true}}catch{return null}}return null}
 return {execute,localSource,async close(){for(const s of [...active.values()])try{await close(s)}catch{}},status:()=>[...active.values()].map(s=>({sourceId:s.sourceId,epoch:s.epoch,closed:s.closed}))};
}
