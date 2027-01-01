// Accepted host PCM -> actual WebAudio MediaStreamTrack for LiveKit.
// The injected owner-local subscribe function supplies only selective host-lane
// PCM; no browser microphone, archive, or speaker destination is touched here.
export async function createHostPcmMic(context,{admission,subscribe,AudioContextClass=globalThis.AudioContext,active}){
 if(context.role!=='resident'||!context.active()||typeof subscribe!=='function'||typeof active!=='function'||!active(admission)||admission.sessionId!==context.sessionId||admission.epoch!==context.epoch||admission.policy!==context.mode)throw Error('Accepted host PCM admission required');
 const ac=new AudioContextClass({sampleRate:48000});await ac.resume();
 const dst=ac.createMediaStreamDestination(),sources=new Set();let closed=false,off=null,next=0,last=null,received=0,dropped=0;
 const clear=()=>{for(const source of sources){try{source.stop();source.disconnect()}catch{}}sources.clear();next=0;last=null};
 const release=()=>{if(closed)return;closed=true;try{off?.()}catch{}clear();for(const track of dst.stream.getTracks())track.stop();void ac.close().catch(()=>{})};
 function ingest(frame){
  if(closed||!context.active()||!active(admission)){release();return false}
  const m=frame?.meta,pcm=frame?.pcm;
  if(!m||m.sessionId!==context.sessionId||m.epoch!==context.epoch||m.micId!==admission.micId||m.micGeneration!==admission.micGeneration||m.policy!==context.mode||m.sampleRate!==16000||m.channels!==1||m.microphonePublished!==true||!Number.isSafeInteger(m.frameStart)||!(pcm instanceof Uint8Array)||pcm.byteLength!==2560){dropped++;return false}
  const t=ac.currentTime;
  if(last!==null&&m.frameStart!==last+1280)clear();
  if(next>t+.16||sources.size>=3){dropped++;return false}
  const view=new DataView(pcm.buffer,pcm.byteOffset,pcm.byteLength),b=ac.createBuffer(1,1280,16000),out=b.getChannelData(0);
  for(let i=0;i<1280;i++)out[i]=view.getInt16(i*2,true)/32768;
  const src=ac.createBufferSource();src.buffer=b;src.connect(dst);sources.add(src);src.onended=()=>{sources.delete(src);src.disconnect()};
  next=Math.max(next,t+.015);src.start(next);next+=.08;last=m.frameStart;received++;return true;
 }
 try{off=await subscribe(admission,ingest);if(closed||!active(admission)||!context.active())throw Error('Call ended before PCM subscription');return {track:dst.stream.getAudioTracks()[0],sourceId:admission.micId,sessionId:context.sessionId,epoch:context.epoch,policy:context.mode,release,stats:()=>({received,dropped,closed})}}catch(e){release();throw e}
}
// This is the actual SDK sender and controller wiring; only the accepted grant
// from the owner controller can start it, never incoming request notification.
export async function joinAcceptedHost({joinIntercom,sdk,grant,admission,isAccepted,subscribeHostPcm,attachCallAudio,attachGuestVideo,refreshRoster,onReceipt,onState}){
 if(grant?.role!=='resident'||grant.sessionId!==admission?.sessionId||grant.epoch!==admission?.epoch||!isAccepted(admission))throw Error('Resident acceptance required');
 return joinIntercom({sdk,grant,current:()=>isAccepted(admission),mode:admission.policy,denoise:admission.denoise===true,createCallMic:c=>createHostPcmMic(c,{admission,subscribe:subscribeHostPcm,active:isAccepted}),attachCallAudio,attachGuestVideo,refreshRoster,onReceipt,onState});
}
