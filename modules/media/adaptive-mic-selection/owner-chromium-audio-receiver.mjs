// Runs inside existing owner Chromium receiver page, not a new microphone
// permission or call. The controller supplies an exact paired audio epoch.
import {eligiblePublication} from './paired_audio_source_contract.mjs';
export function createOwnerChromiumAudioReceiver({sdk,workerFactory,openDecodedTap,sendFrame,onReceipt=()=>{},renewLease,clock=Date.now,trustedUrl}){
 let r=null;
 async function close(reason='closed'){const a=r;if(!a||a.closed)return;a.closed=true;r=null;clearInterval(a.timer);clearTimeout(a.deadline);try{await a.tap?.close()}catch{}try{a.track?.detach(a.element);a.element?.remove()}catch{}try{await a.room.disconnect()}catch{}try{a.worker?.terminate()}catch{}onReceipt({sourceId:a.g.sourceId,sourceEpoch:a.g.sourceEpoch,epoch:a.g.epoch,active:false,reason})}
 async function open(g){
  if(r||g?.op!=='microphone.live.owner'||g.receiverOnly!==true||g.e2eeRequired!==true||g.video!==false||g.url!==trustedUrl||!/^hb-sensor-a-[a-f0-9-]+$/.test(g.room)||typeof g.receiverToken!=='string'||typeof g.key!=='string'||sdk.isE2EESupported?.()!==true)throw Error('exact owner receiver grant required');
  const a={g,closed:false,renewing:false,until:0,track:null,decoded:0,worker:null,writing:0,connected:false};r=a;
  async function refresh(){if(a.closed||a.renewing)return;a.renewing=true;try{const x=await renewLease({sourceId:g.sourceId,sourceEpoch:g.sourceEpoch,epoch:g.epoch,op:g.op});if(a.closed)return;if(x?.allowed!==true||x.epoch!==g.epoch||x.sourceEpoch!==g.sourceEpoch||!Number.isFinite(x.validForMs)||x.validForMs<1||x.validForMs>1500)throw Error('owner lease unavailable');a.until=clock()+x.validForMs;clearTimeout(a.deadline);a.deadline=setTimeout(()=>void close('lease-expired'),x.validForMs)}catch{await close('lease-invalid')}finally{a.renewing=false}}
  const lease=()=>({valid:!a.closed&&clock()<a.until,epoch:g.epoch,sourceEpoch:g.sourceEpoch,validUntil:a.until});
  const allowed=(p,pub)=>a.connected&&eligiblePublication({participant:p,pub:{kind:pub.kind,source:pub.source,e2ee:pub.isEncrypted===true,sid:pub.trackSid??pub.sid},grant:g,lease:lease(),now:clock()});
  async function attach(track,pub,p){
   if(a.closed||!allowed(p,pub)||a.track)return;
   a.track=track;const sid=pub.trackSid??pub.sid;
   // Actual Chrome decoder does not emit audio until SDK attaches a media sink.
   // Always muted before attach, never a physical output or default route.
   const element=document.createElement('audio');element.muted=true;element.volume=0;element.autoplay=true;document.body.appendChild(element);a.element=element;track.attach(element);void element.play().catch(()=>{});
   a.tap=await openDecodedTap({track:track.mediaStreamTrack,onBlock:block=>{
     if(a.closed||!allowed(p,pub))return;
     // Bounded 20ms blocks, no wait/replay. On backpressure issue exact drop.
     if(a.writing>=3){onReceipt({type:'decoded-drop',sourceId:g.sourceId,sourceEpoch:g.sourceEpoch,epoch:g.epoch,sequence:block.sequence,sampleTime:block.sampleTime,sampleCount:block.sampleCount});return}
     a.writing++;
     Promise.resolve(sendFrame({...block,sourceId:g.sourceId,sourceEpoch:g.sourceEpoch,rtcEpoch:g.epoch,publisherIdentity:p.identity,trackSid:sid,encrypted:true,clockBasis:'rtc-decoded-receiver'})).then(receipt=>{
       if(!a.closed&&receipt?.accepted===true){a.decoded+=block.sampleCount;onReceipt({type:'owner-decoded',sourceId:g.sourceId,sourceEpoch:g.sourceEpoch,epoch:g.epoch,trackSid:sid,decodedSamples:a.decoded,mediaReady:true,selected:false})}
       else onReceipt({type:'decoded-drop',sourceId:g.sourceId,sourceEpoch:g.sourceEpoch,epoch:g.epoch,sequence:block.sequence,sampleTime:block.sampleTime,sampleCount:block.sampleCount});
     }).catch(()=>onReceipt({type:'decoded-drop',sourceId:g.sourceId,sourceEpoch:g.sourceEpoch,epoch:g.epoch,sequence:block.sequence,sampleTime:block.sampleTime,sampleCount:block.sampleCount})).finally(()=>a.writing--);
   }});if(a.closed)await a.tap?.close();
  }
  try{
   await refresh();if(a.closed)throw Error('lease denied');a.timer=setInterval(()=>void refresh(),350);
   const kp=new sdk.ExternalE2EEKeyProvider();await kp.setKey(g.key);a.worker=workerFactory();a.room=new sdk.Room({encryption:{keyProvider:kp,worker:a.worker},adaptiveStream:false,dynacast:false});
   a.room.on(sdk.RoomEvent.TrackPublished,(pub,p)=>{if(allowed(p,pub))pub.setSubscribed(true)});
   a.room.on(sdk.RoomEvent.TrackSubscribed,(track,pub,p)=>void attach(track,pub,p).catch(()=>close('decoded-tap-unavailable')));
   a.room.on(sdk.RoomEvent.TrackUnsubscribed,track=>{if(track===a.track)void close('track-ended')});
   await a.room.setE2EEEnabled(true);await a.room.connect(trustedUrl,g.receiverToken,{autoSubscribe:false});
   if(a.closed||a.room.isE2EEEnabled!==true||!lease().valid)throw Error('E2EE unavailable');a.connected=true;
   for(const p of a.room.remoteParticipants.values())for(const pub of p.trackPublications.values())if(allowed(p,pub))pub.setSubscribed(true);
   onReceipt({type:'receiver-connected-awaiting-decoded',sourceId:g.sourceId,sourceEpoch:g.sourceEpoch,epoch:g.epoch,active:false});
   return {close:()=>close('owner-close')};
  }catch(e){await close('receiver-unavailable');throw e}
 }
 return {open,close};
}



