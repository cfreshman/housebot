import {grantValid} from './paired_audio_source_contract.mjs';
// Existing paired sensor capture stream remains the owner. No getUserMedia.
// E2EE token/key issued on owner-only paired control, not Guest/Intercom.
export function createPairedAudioPublisher({sdk,getSource,renewLease,workerFactory,trustedUrl,onReceipt=()=>{},clock=Date.now}){
 let running=null;
 function same(a,b){return !!a&&!!b&&a.sourceId===b.sourceId&&a.sourceEpoch===b.sourceEpoch&&a.track===b.track&&a.shareActive===true&&a.track?.kind==='audio'&&a.track.readyState==='live'&&a.track.enabled!==false}
 async function close(r,reason){if(!r||r.closed)return;r.closed=true;clearInterval(r.timer);clearTimeout(r.deadline);try{r.source.track.removeEventListener('ended',r.ended)}catch{}try{r.clone?.stop()}catch{}try{await r.room?.disconnect()}catch{}try{r.worker?.terminate()}catch{}if(running===r)running=null;onReceipt({sourceId:r.source.sourceId,sourceEpoch:r.source.sourceEpoch,epoch:r.grant.epoch,active:false,reason})}
 async function open(g){
  const source=getSource(g?.sourceId);if(running||!same(source,source)||!grantValid(g,source,trustedUrl,clock())||sdk.isE2EESupported?.()!==true)throw Error('authorized source unavailable');
  const r={source,grant:g,closed:false,renewing:false,until:0};running=r;r.ended=()=>void close(r,'source-ended');source.track.addEventListener('ended',r.ended);
  async function renew(){
   if(r.closed||r.renewing)return;r.renewing=true;
   try{if(!same(getSource(source.sourceId),source))throw Error('source stopped');const x=await renewLease({sourceId:source.sourceId,sourceEpoch:source.sourceEpoch,epoch:g.epoch,op:'microphone.live.owner'});if(r.closed)return;if(x?.allowed!==true||x.epoch!==g.epoch||x.sourceEpoch!==source.sourceEpoch||!Number.isFinite(x.validForMs)||x.validForMs<1||x.validForMs>1500)throw Error('lease invalid');r.until=clock()+x.validForMs;clearTimeout(r.deadline);r.deadline=setTimeout(()=>void close(r,'lease-expired'),x.validForMs)}catch{await close(r,'lease-unavailable')}finally{r.renewing=false}
  }
  try{
   await renew();if(r.closed)throw Error('lease denied');r.timer=setInterval(()=>void renew(),350);
   const kp=new sdk.ExternalE2EEKeyProvider();await kp.setKey(g.key);
   // Teardown can finish before key import or room setup resumes.
   const stillOpen=()=>running===r&&!r.closed&&clock()<r.until&&same(getSource(source.sourceId),source);
   if(!stillOpen())throw Error('source closed during key setup');
   r.worker=workerFactory();r.room=new sdk.Room({encryption:{keyProvider:kp,worker:r.worker},adaptiveStream:false,dynacast:false});
   await r.room.setE2EEEnabled(true);
   if(!stillOpen())throw Error('source closed during room setup');
   await r.room.connect(trustedUrl,g.token,{autoSubscribe:false});
   // A late connection may complete after the first disconnect returned.
   if(r.closed){try{await r.room.disconnect()}catch{}throw Error('source closed during connection')}
   // SDK may report false pre-connect; require actual post-connect E2EE before publish.
   if(r.closed||r.room.isE2EEEnabled!==true||clock()>=r.until||!same(getSource(source.sourceId),source))throw Error('E2EE or source unavailable');
   r.clone=source.track.clone();if(r.clone.kind!=='audio')throw Error('invalid track');const local=new sdk.LocalAudioTrack(r.clone);await r.room.localParticipant.publishTrack(local,{source:sdk.Track.Source.Microphone,dtx:false});
   if(r.closed)throw Error('source stopped');onReceipt({sourceId:source.sourceId,sourceEpoch:source.sourceEpoch,epoch:g.epoch,active:true,phase:'published-awaiting-owner-decoded-receipt'});return{close:()=>close(r,'owner-close')};
  }catch(e){await close(r,'publisher-unavailable');throw e}
 }
 return {open,close:()=>close(running,'owner-close')};
}

