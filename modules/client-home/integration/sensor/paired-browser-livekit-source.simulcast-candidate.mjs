// Source-only browser publisher: use the already-enabled registered video track,
// never invoke getUserMedia and never restore or enable a camera. The existing
// paired encrypted owner lane must deliver an accepted session-specific grant
// and refresh its exact source lease. No raw key goes through the cloud issuer.
export function createPairedBrowserLiveKitSource({sdk,getSource,renewLease,workerFactory,trustedUrl,onReceipt=()=>{},clock=Date.now,monotonic=()=>performance.now(),dynacast=true}){
 if(![getSource,renewLease,workerFactory].every(f=>typeof f==='function')||typeof trustedUrl!=='string'||!trustedUrl.startsWith('wss://'))throw Error('existing paired owner source integration required');
 let running=null;
 const valid=(g,s)=>g?.op===s.op&&g.sourceId===s.sourceId&&g.sourceEpoch===s.epoch&&g.layer==='full'&&g.audio===false&&g.acceptedOwnerCommand===true&&g.url===trustedUrl&&typeof g.room==='string'&&typeof g.publisherIdentity==='string'&&typeof g.epoch==='string'&&typeof g.token==='string'&&typeof g.key==='string'&&g.expiresAt>clock();
 function same(s,b){return !!s&&!!b&&s.sourceId===b.sourceId&&s?.op===b.op&&s?.epoch===b.epoch&&s.enabled===true&&s.track===b.track&&s.track?.kind==='video'&&s.track.readyState==='live'&&s.track.enabled!==false&&!s.track.muted}
 async function close(r,reason){
  if(!r||r.closing)return;r.closing=true;clearInterval(r.timer);clearTimeout(r.deadline);try{r.source.track.removeEventListener('ended',r.ended)}catch{}
  try{r.clone?.stop()}catch{}try{await r.room?.disconnect()}catch{}try{r.worker?.terminate()}catch{}if(running===r)running=null;onReceipt({sourceId:r.source.sourceId,epoch:r.grant.epoch,active:false,reason});
 }
 async function open(grant){
  if(running)throw Error('source already has publisher epoch');
  const source=getSource(grant?.sourceId);
  if(!same(source,source??{})||!valid(grant,source)||sdk?.isE2EESupported?.()!==true)throw Error('registered existing source unavailable');
  const r={source,grant,closing:false,checking:false,leaseUntil:0};running=r;
  const ended=()=>void close(r,'local-source-ended');r.ended=ended;source.track.addEventListener('ended',ended);
  async function refresh(){
   if(r.closing||r.checking)return;r.checking=true;
   const started=monotonic();
   try{
    if(!same(getSource(source.sourceId),source)){await close(r,'local-source-disabled');return}
    const x=await renewLease({sourceId:source.sourceId,op:source.op,sourceEpoch:source.epoch,epoch:grant.epoch,layer:'full'});
    if(r.closing)return;
    if(x?.reason==='authority-denied'||x?.allowed===true&&(x.epoch!==grant.epoch||x.sourceEpoch!==source.epoch)){await close(r,'authority-denied');return}
    const elapsed=monotonic()-started;
    if(!x||x.allowed!==true||!Number.isFinite(x.validForMs)||x.validForMs<1||x.validForMs>5000||!Number.isFinite(elapsed)||elapsed<0||elapsed>=x.validForMs||(r.leaseUntil>0&&monotonic()>=r.leaseUntil))throw Error('source lease unavailable');
    r.leaseUntil=started+x.validForMs;clearTimeout(r.deadline);r.deadline=setTimeout(()=>void close(r,'lease-expired'),Math.max(0,r.leaseUntil-monotonic()));
   }catch{if(!r.leaseUntil||monotonic()>=r.leaseUntil)await close(r,'lease-unavailable')}finally{r.checking=false}
  }
  try{
   await refresh();if(r.closing||monotonic()>=r.leaseUntil)throw Error('source lease unavailable');
   r.timer=setInterval(()=>{if(!same(getSource(source.sourceId),source))void close(r,'local-source-changed');else void refresh()},350);
   const kp=new sdk.ExternalE2EEKeyProvider();await kp.setKey(grant.key);
   if(r.closing||!same(getSource(source.sourceId),source))throw Error('source changed');
   r.worker=workerFactory();r.room=new sdk.Room({encryption:{keyProvider:kp,worker:r.worker},adaptiveStream:false,dynacast});
   await r.room.setE2EEEnabled(true);if(r.closing)throw Error('E2EE unavailable');
   await r.room.connect(trustedUrl,grant.token,{autoSubscribe:false});
   if(r.room.isE2EEEnabled!==true||r.closing||!same(getSource(source.sourceId),source)||monotonic()>=r.leaseUntil)throw Error('encrypted source lease unavailable');
   r.clone=source.track.clone();if(r.clone.kind!=='video')throw Error('invalid source');
   const track=new sdk.LocalVideoTrack(r.clone);const dims=source.track.getSettings?.()||{};const width=Number(dims.width),height=Number(dims.height);if(!Number.isFinite(width)||!Number.isFinite(height)||width<1||height<1)throw Error('actual local track dimensions unavailable');const scale=Math.min(1,256/Math.max(width,height),144/Math.min(width,height));const lowW=Math.max(2,Math.round(width*scale/2)*2),lowH=Math.max(2,Math.round(height*scale/2)*2);const twoLayers=scale<1&&typeof sdk.VideoPreset==='function';const maxFramerate=Math.min(30,Math.max(1,Number(dims.frameRate)||30));await r.room.localParticipant.publishTrack(track,{source:sdk.Track.Source.Camera,videoCodec:'h264',backupCodec:false,simulcast:twoLayers,videoEncoding:{maxBitrate:Math.max(500000,Math.min(2500000,Math.round(2500000*width*height/(1920*1080)))),maxFramerate},...(twoLayers?{videoSimulcastLayers:[new sdk.VideoPreset(lowW,lowH,160000,Math.min(15,maxFramerate))]}:{})});
   if(r.closing)throw Error('source ended');onReceipt({sourceId:source.sourceId,epoch:grant.epoch,active:true,phase:'published-track-awaiting-viewer-frame',audio:false});
   return {close:()=>close(r,'owner-stop'),async receipt(){if(r.closing||!same(getSource(source.sourceId),source)||monotonic()>=r.leaseUntil)return null;try{const stats=await track.getRTCStatsReport?.();let best=null;for(const v of stats?.values()??[]){if(v.type!=='outbound-rtp'||v.kind!=='video'||!Number.isSafeInteger(v.framesEncoded)||v.framesEncoded<1||!Number.isSafeInteger(v.bytesSent)||v.bytesSent<1||!Number.isSafeInteger(v.frameWidth)||!Number.isSafeInteger(v.frameHeight)||v.frameWidth<1||v.frameHeight<1)continue;const codec=stats.get(v.codecId)?.mimeType?.toLowerCase();if(codec!=='video/h264')continue;const item={frames:v.framesEncoded,bytes:v.bytesSent,width:v.frameWidth,height:v.frameHeight,codec:'h264'};if(!best||item.width*item.height>best.width*best.height)best=item}return best}catch{return null}}};
  }catch(e){await close(r,'publisher-unavailable');throw e}
 }
 return {open,close:()=>close(running,'owner-stop')};
}
