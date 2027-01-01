import {createPairedBrowserLiveKitSource} from './paired-browser-livekit-source.simulcast-candidate.mjs';
// Wrap the existing camera producer rather than duplicating its sampled archive,
// retry, pose derivative or user capture logic. Only a configured, authenticated
// direct capability diverts the existing full-rate branch.
export function createBrowserLiveKitCameraProducer({baseProducer,loadSdk,workerFactory,trustedUrl,makePublisher=createPairedBrowserLiveKitSource,schedule=setTimeout,cancel=clearTimeout,now=Date.now,...opts}){
 const {stream,sourceId,signal,onReceipt,onDiagnostic,onEncodedState}=opts;
 let stopped=false,selected=false,displaySelected=false,legacyDisplay=false,sourceEpoch=null,active=null,starting=false,retry=null,poll=null,attempts=0,frames=0,display=null,displayPoll=null,displayBusy=false,stoppedProofEpoch=null,capabilityRetry=null,capabilityBusy=false,capabilityAttempts=0;
 const track=stream.getVideoTracks()[0],phase=x=>onEncodedState?.(x);
 const source=()=>({sourceId,op:'camera.live.read',epoch:sourceEpoch,enabled:!stopped&&!!sourceEpoch&&track?.readyState==='live'&&track.enabled!==false&&!track.muted,track});
 async function closeDisplay(){const d=display;display=null;try{await d?.handle?.close()}catch{}}
 async function stopProof(epoch){if(!epoch||stoppedProofEpoch===epoch)return;stoppedProofEpoch=epoch;try{await signal({type:'video-livekit-display-proof-stop',sourceId,sourceEpoch:epoch})}catch{}}
 function ensureDisplay(){if(!stopped&&(displaySelected||legacyDisplay&&active)&&source().enabled&&!displayPoll&&!displayBusy)displayPoll=schedule(()=>void checkDisplay(),0)}
 async function checkDisplay(){displayPoll=null;
  if(stopped||!(displaySelected||legacyDisplay&&active)||!source().enabled||displayBusy){if(!source().enabled){await closeDisplay();if(stopped||track?.readyState==='ended'||track?.enabled===false)await stopProof(sourceEpoch)}return}displayBusy=true;const capture=sourceEpoch;
  try{const settings=track.getSettings?.()||{};const c=await signal({type:'video-livekit-display-command',sourceId,sourceEpoch:capture,...(displaySelected?{width:settings.width,height:settings.height,frameRate:settings.frameRate}:{})});if(stopped||capture!==sourceEpoch||!source().enabled){await closeDisplay();return}if(c?.ok!==true||c.sourceId!==sourceId||c.sourceEpoch!==capture)return;const g=c.display;
   if(!g){await closeDisplay();return}if(display&&display.epoch!==g.epoch)await closeDisplay();
   if(!display){const sdk=await loadSdk();if(stopped||capture!==sourceEpoch||!source().enabled)return;const d={epoch:g.epoch,capture,handle:null};display=d;const pub=makePublisher({sdk,dynacast:false,getSource:id=>id===sourceId?source():null,renewLease:m=>signal({...m,type:'video-livekit-display-lease'}),workerFactory,trustedUrl,onReceipt:r=>{if(r.active===false&&display===d)void closeDisplay()}});d.handle=await pub.open(g);if(display!==d||stopped||capture!==sourceEpoch)await d.handle.close()}
   const d=display,receipt=await d?.handle?.receipt?.();if(!d||display!==d||!receipt||stopped||capture!==sourceEpoch)return;await signal({type:'video-livekit-display-receipt',sourceId,sourceEpoch:capture,epoch:d.epoch,...receipt});
  }catch{}finally{displayBusy=false;if(!stopped&&(displaySelected||legacyDisplay&&active)){cancel(displayPoll);displayPoll=schedule(()=>void checkDisplay(),750)}}
 }
 async function release(a){
  if(legacyDisplay&&!displaySelected){cancel(displayPoll);displayPoll=null;await closeDisplay()}if(!a)return;if(a.closed){try{await a.handle?.close()}catch{}return}a.closed=true;cancel(poll);poll=null;
  try{await a.handle?.close()}catch{}
  try{await signal({type:'video-livekit-stop',sourceId,sourceEpoch:a.sourceEpoch,epoch:a.epoch})}catch{}
  if(active===a)active=null;
 }
 const retryDelays=[1000,5000,12000,25000]; 
 function rearm(reason){if(stopped||!selected)return;phase(reason);cancel(retry);const delay=retryDelays[Math.min(attempts,retryDelays.length-1)];attempts=Math.min(attempts+1,retryDelays.length-1);retry=schedule(()=>{retry=null;void start()},delay)}
 // A transient capability RPC failure does not prove the registered camera is
 // sampled-only. Retry this read while the same authorized track is shared.
 function retryCapabilities(){if(stopped||capabilityRetry!==null||track?.readyState!=='live'||track.enabled===false)return;phase('encoded-capabilities-retry');const delay=retryDelays[Math.min(capabilityAttempts,retryDelays.length-1)];capabilityAttempts=Math.min(capabilityAttempts+1,retryDelays.length-1);capabilityRetry=schedule(()=>{capabilityRetry=null;void discoverCapabilities()},delay)}
 async function discoverCapabilities(){if(stopped||capabilityBusy||track?.readyState!=='live'||track.enabled===false)return 'retry';capabilityBusy=true;
  try{const c=await signal({type:'video-livekit-capabilities',sourceId});if(stopped)return 'retry';if(c?.ok!==true||c.sourceId!==sourceId)throw Error('No matching capability receipt');
   cancel(capabilityRetry);capabilityRetry=null;capabilityAttempts=0;
   displaySelected=c.displayAvailable===true&&c.serverLease===true;
   selected=c.available===true&&c.mode==='paired-livekit-plus-jpeg'&&c.serverLease===true;
   legacyDisplay=selected&&c.displayAvailable===undefined;if(displaySelected)ensureDisplay();if(selected)void start();
   return selected?'supported':'unsupported'; // Display-only does not replace native capture.
  }catch{retryCapabilities();return 'retry'}finally{capabilityBusy=false}
 }
 async function check(a){
  if(stopped||a.closed||active!==a)return;
  try{
   const r=await signal({type:'video-livekit-status',sourceId,sourceEpoch:a.sourceEpoch,epoch:a.epoch});
   if(stopped||a.closed||active!==a)return;
   const v=r?.inboundVideo;
   if(r?.ok===true&&r.sourceId===sourceId&&r.epoch===a.epoch&&r.sourceEpoch===a.sourceEpoch&&v?.ready===true&&Number.isSafeInteger(v.framesDecoded)&&v.framesDecoded>frames){frames=v.framesDecoded;a.last=now();attempts=0;ensureDisplay();phase(v.fullRate===true?'encoded-live':'encoded-lower-rate');onReceipt?.({...r,cameraTransport:'livekit'});}
   else if(now()-a.last>8000){await release(a);rearm('encoded-stall');return}
  }catch{if(now()-a.last>8000){await release(a);rearm('encoded-control');return}}
  if(!stopped&&!a.closed)poll=schedule(()=>void check(a),1000);
 }
 async function start(){
  if(stopped||!selected||!sourceEpoch||starting||active||!source().enabled)return;starting=true;
  const capture=sourceEpoch;let a;
  try{
   const s=track.getSettings?.()||{},width=Number(s.width),height=Number(s.height),frameRate=Number(s.frameRate);
   if(!Number.isInteger(width)||!Number.isInteger(height)||width<1||height<1||!Number.isFinite(frameRate)||frameRate<=0)throw Error('actual local camera settings unavailable');
   phase('encoded-negotiating');const g=await signal({type:'video-livekit-open',sourceId,sourceEpoch:capture,width,height,frameRate});
   if(g?.ok!==true||g.sourceId!==sourceId||g.sourceEpoch!==capture||typeof g.epoch!=='string')throw Error('paired source grant unavailable');
   a={epoch:g.epoch,sourceEpoch:capture,last:now(),closed:false};active=a;frames=0;
   if(stopped||sourceEpoch!==capture){await release(a);return}
   const sdk=await loadSdk();if(stopped||a.closed){await release(a);return}
   const pub=makePublisher({sdk,getSource:id=>id===sourceId?source():null,renewLease:m=>signal({...m,type:'video-livekit-lease'}),workerFactory,trustedUrl,onReceipt:r=>{if(r.active===false&&active===a&&!a.closed&&!stopped)void release(a).then(()=>rearm('encoded-control'))}});
   a.handle=await pub.open(g);
   if(stopped||a.closed||sourceEpoch!==capture){await release(a);return}
   a.last=now();void check(a);
  }catch{if(a)await release(a);if(!stopped)rearm('encoded-negotiation')}finally{starting=false}
 }
 const sampled=baseProducer({...opts,signal:async m=>{
  if(m.type!=='video-capabilities')return signal(m);
  try{const result=await discoverCapabilities();if(result==='unsupported'&&!stopped)return signal(m)}catch{}
  return {ok:true,sourceId,mode:'sampled-only',webRtcVideo:false};
 },onReceipt:ack=>{
   onReceipt?.(ack);if(ack?.type!=='sample-receipt'||ack.sourceId!==sourceId||typeof ack.epoch!=='string')return;
   const prior=sourceEpoch,changed=prior&&prior!==ack.epoch;sourceEpoch=ack.epoch;
   if(changed){attempts=0;cancel(retry);retry=null;cancel(displayPoll);displayPoll=null;const old=active;void closeDisplay().then(()=>stopProof(prior)).then(()=>ensureDisplay());void release(old).then(()=>start())}else{if(selected&&!active&&!retry)void start();ensureDisplay()}
 }});
 return {close(){if(stopped)return;stopped=true;cancel(capabilityRetry);capabilityRetry=null;cancel(retry);cancel(poll);cancel(displayPoll);sampled.close();void closeDisplay();void stopProof(sourceEpoch);void release(active)}};
}
