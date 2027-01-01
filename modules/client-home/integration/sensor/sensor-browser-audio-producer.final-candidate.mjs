import{createPairedAudioPublisher}from'./paired_audio_publisher.mjs';
import{createDirectOwnerMicSender}from'./direct-owner-mic-pcm-sender.clock-safe-candidate.mjs';
const op='microphone.live.owner';
// Integrates with existing already-capturing sensor track; no media acquisition.
export function createSensorBrowserAudioProducer({sdk,loadSdk=async()=>sdk,signal,getSource,workerFactory,trustedUrl,onReceipt,RTCPeerConnectionImpl=globalThis.RTCPeerConnection,clock=Date.now,openTap}){
 const request=(type,m)=>signal({type,op,...m});let current=null,publisher=null,direct=null;
 async function start(sourceId){const s=getSource(sourceId);if(!s||s.shareActive!==true||s.track?.kind!=='audio'||s.track.readyState!=='live'||s.track.enabled===false)return false;const bind={sourceId,sourceEpoch:s.sourceEpoch};const cap=await request('audio-livekit-capabilities',bind);if(!cap.available||!cap.serverLease)return false;if(typeof RTCPeerConnectionImpl==='function'){direct=createDirectOwnerMicSender({signal,getSource,RTCPeerConnectionImpl,clock,onReceipt,openTap});if(await direct.start(sourceId))return true;direct=null}const actualSdk=await loadSdk();publisher=createPairedAudioPublisher({sdk:actualSdk,getSource,workerFactory,trustedUrl,onReceipt,clock,renewLease:m=>request('audio-livekit-lease',m)});const g=await request('audio-livekit-open',bind);try{await publisher.open(g);current={...bind,epoch:g.epoch};return true}catch(e){try{await request('audio-livekit-stop',{...bind,epoch:g.epoch})}catch{};throw e}}
 async function stop(){await direct?.stop();direct=null;const m=current;current=null;await publisher?.close();publisher=null;if(m)try{await request('audio-livekit-stop',m)}catch{}}
 return{start,stop}
}


