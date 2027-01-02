// Bundled from selected-camera-roi.mjs
// One temporary detail peer for the selected crop. Never owns camera capture.
const same=(a,b)=>a&&b&&['sourceWidth','sourceHeight','left','top','size','outputSize'].every(k=>a[k]===b[k])
function selectedCameraRoi({sourceId,epoch,outputs,signal,current,openPublisher=openVideoPublisher,
 schedule=setTimeout,cancel=clearTimeout,clock=()=>performance.now(),uuid=()=>crypto.randomUUID(),maxBitrate,maxFramerate}){
 let active=null,stopped=false,timer,expiry,opening=false,blockedUntil=0
 const original=outputs.originalStream?.getVideoTracks()[0]
 const available=()=>!stopped&&current()&&original?.readyState==='live'&&original.enabled!==false&&!original.muted
 const send=async detail=>{
  // A previous receiver cannot mistake a detail request for a wide-peer stop.
  const r=await signal({type:'video-status',sourceId,epoch,selectedRoi:detail})
  if(r?.ok!==true||r.type!=='selected-roi'||r.resource!==sourceId||r.epoch!==epoch)throw Error('Detail session unavailable')
  return r
 }
 function release(){
  const last=active;active=null;cancel(expiry)
  if(!last)return
  try{outputs.setRoi(null)}catch{}
  if(last.peer)void last.peer.close().catch(()=>{})
 }
 function close(){
  if(stopped)return
  stopped=true;cancel(timer);release()
  for(const type of ['mute','ended'])original?.removeEventListener?.(type,release)
 }
 async function open(request){
  opening=true
  const owner={revision:request.revision,generation:uuid()}
  active=owner
  const alive=()=>available()&&active===owner&&same(owner.geometry,outputs.geometry)
  try{
   const stream=outputs.setRoi(request)
   owner.geometry={...outputs.geometry}
   const track=stream?.getVideoTracks()[0]
   if(!track||!alive())throw Error('Selection ended')
   const detailSignal=async msg=>{
    const ref={generation:owner.generation,revision:owner.revision}
    if(msg.type==='video-stop'){
     await send({op:'stop',...ref})
     return {ok:true,type:'video-stopped',sourceId,epoch}
    }
    if(msg.type!=='video-offer'||!alive())throw Error('Selection ended')
    const reply=await send({op:'offer',...ref,geometry:owner.geometry,sdp:msg.sdp})
    if(!alive()||reply.generation!==owner.generation||reply.revision!==owner.revision||typeof reply.sdp!=='string')throw Error('Changed detail selection')
    return {ok:true,type:'video-answer',sourceId,epoch,sdp:reply.sdp}
   }
   const peer=await openPublisher({track,sourceId,epoch,signal:detailSignal,encodedOnly:true,maxBitrate,maxFramerate})
   if(!alive()){await peer.close();return}
   owner.peer=peer
  }catch{
   if(active===owner){release();blockedUntil=clock()+1000}
  }finally{opening=false}
 }
 async function watch(){
  if(stopped)return
  if(!available())release()
  else try{
   const sent=clock(),pollOwner=active,wasOpen=!!active?.peer
   const result=await send({op:'poll',...(active?{generation:active.generation}:{})})
   if(stopped)return
   const roi=result.selection,ttl=result.ttlMs-(clock()-sent)
   if(!available()||!roi||!(ttl>0)||!Number.isFinite(ttl)||typeof roi.revision!=='string'||!roi.revision||
     ![roi.x,roi.y,roi.span].every(v=>Number.isFinite(v)&&v>=0&&v<=1)||roi.span===0)release()
   else{
    if(active&&(active.revision!==roi.revision||!same(active.geometry,outputs.geometry)||
       ['closed','failed'].includes(active.peer?.peer?.connectionState)||wasOpen&&pollOwner===active&&result.generation!==active.generation))release()
    if(!active&&!opening&&clock()>=blockedUntil)void open(roi)
    if(active){cancel(expiry);expiry=schedule(release,Math.min(2500,ttl))}
   }
  }catch{release()}
  if(!stopped)timer=schedule(watch,200)
 }
 for(const type of ['mute','ended'])original?.addEventListener?.(type,release)
 timer=schedule(watch,0)
 return {close}
}

import {openVideoPublisher} from './portable-camera.mjs?v=35';
// Generic opt-in producers; network transport remains independent and explicit.
export function cameraProducer({video,stream,sourceId,send,onReceipt,onError,now=Date.now,mono=()=>performance.now(),fps=2,sampleOptions={width:1280,quality:.7}}) {
 const epoch=crypto.randomUUID();let seq=0,stopped=false,busy=false,last=-Infinity,frameId=null;const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
 if(!video.requestVideoFrameCallback)throw Error('True video-frame callback not available');
 const report=e=>{onError?.(e);close()};
 async function capture(t,metadata){if(stopped)return;frameId=video.requestVideoFrameCallback(capture);const track=stream.getVideoTracks()[0];if(!track||track.readyState!=='live'||track.muted||busy||t-last<1000/fps)return;last=t;busy=true;
  try{const w=video.videoWidth,h=video.videoHeight;if(!w||!h)return;const scale=Math.min(1,(sampleOptions.width||1280)/Math.max(w,h));const sw=Math.round(w*scale),sh=Math.round(h*scale);if(canvas.width!==sw)canvas.width=sw;if(canvas.height!==sh)canvas.height=sh;ctx.drawImage(video,0,0,canvas.width,canvas.height);const observedAtMs=now(),monotonicMs=mono(),sequence=seq++;const blob=await new Promise(ok=>canvas.toBlob(ok,'image/jpeg',sampleOptions.quality??.7));if(stopped||!blob)return;if(blob.size>1000000)throw Error('Image exceeds packet cap');const ack=await send({type:'sample',sourceId,epoch,sequence,observedAtMs,monotonicMs,format:'jpeg',width:canvas.width,height:canvas.height,mediaTimeSec:metadata.mediaTime??null,clockBasis:'browser frame callback; not synchronized exposure'},new Uint8Array(await blob.arrayBuffer()));if(!stopped)onReceipt?.(ack)}catch(e){report(e)}finally{busy=false}
 }
 function close(){stopped=true;if(frameId!=null)video.cancelVideoFrameCallback?.(frameId)}
 frameId=video.requestVideoFrameCallback(capture);return{close};
}
// Same consented track; sampled JPEG remains independent of bounded encoded rearm.
export function browserCameraProducer({video,stream,outputs,sourceId,signal,send,onReceipt,onError,onDiagnostic,onEncodedState,makeSampled=cameraProducer,openPublisher=openVideoPublisher,now=Date.now,schedule=setTimeout,cancel=clearTimeout,retryDelays=[5000,12000,25000]}){
 let detail=null,stopped=false,starting=false,pub=null,pollTimer=null,retryTimer=null,epoch=null,lastCount=0,lastControl=0,badSince=0,healthySince=0,retries=0,eligible=null,sampled=null,sampleTimer=null,sampleRetries=0;const sampleOptions={width:1280,quality:.7};
 function sampleFailure(e){if(stopped)return;const track=stream.getVideoTracks()[0];if(!track||track.readyState!=='live'){onError?.(e);return}sampled=null;cancel(sampleTimer);onDiagnostic?.({event:'transport-error',reason:'JPEG derivative transport unavailable; retrying same track',errorName:'Error'});sampleTimer=schedule(()=>{sampleTimer=null;startSampled()},Math.min(30000,1000*2**Math.min(sampleRetries++,5)))}
 function startSampled(){if(stopped||sampled)return;try{sampled=makeSampled({video,stream:outputs?.originalStream??stream,sourceId,send,sampleOptions,onReceipt:r=>{sampleRetries=0;onReceipt?.({...r,cameraTransport:'sampled-jpeg'})},onError:sampleFailure})}catch(e){sampleFailure(e)}}
 startSampled();
 function phase(name){onEncodedState?.(name)}
 // Wide canvas can be intentionally blank before first paint or during
 // a mute. Consent still belongs to the original device track.
 function consentedTrack(){const t=(outputs?.originalStream??stream).getVideoTracks()[0];return t&&t.readyState==='live'&&t.enabled!==false?t:null}
 function activeTrack(){const raw=consentedTrack(),t=stream.getVideoTracks()[0];return raw&&!raw.muted&&t?.readyState==='live'&&t.enabled!==false&&!t.muted?t:null}
 function retry(name){if(stopped||eligible===false||!consentedTrack())return;cancel(retryTimer);phase(name);onDiagnostic?.({event:'transport-error',reason:'Encoded transport unavailable; sampled camera stays active',errorName:'Error'});const n=retryDelays.length,delay=n?retryDelays[Math.min(retries,n-1)]:25000;retries=Math.min(retries+1,Math.max(1,n));retryTimer=schedule(()=>{retryTimer=null;if(activeTrack())void start();else if(consentedTrack())retry('encoded-track-wait')},delay)}
 async function stopEncoded(){detail?.close();detail=null;cancel(pollTimer);pollTimer=null;const p=pub,e=epoch;pub=null;epoch=null;if(p)await p.close();else if(e)try{await signal({type:'video-stop',sourceId,epoch:e})}catch{}}
 let startTask=null,closeTask=null; function closeAndWait(){if(closeTask)return closeTask;stopped=true;cancel(retryTimer);cancel(sampleTimer);sampled?.close();closeTask=(async()=>{await stopEncoded();if(startTask)await startTask;await stopEncoded();return stopped&&pub===null&&epoch===null&&!starting})();return closeTask} function close(){void closeAndWait()}
 function pollAgain(){if(!stopped&&pub)pollTimer=schedule(poll,2000)}
 async function poll(){if(stopped||!pub)return;try{const r=await pub.receipt();if(stopped||!pub)return;lastControl=now();if(r.live&&r.sourceId===sourceId&&r.epoch===epoch&&r.inboundVideo?.packetsReceived>lastCount){lastCount=r.inboundVideo.packetsReceived;badSince=0;if(!healthySince)healthySince=now();if(now()-healthySince>=60000)retries=0;phase('encoded-live');onReceipt?.({...r,cameraTransport:'encoded-webrtc'})}else{healthySince=0;badSince=badSince||now();if(now()-badSince>8000){await stopEncoded();retry('encoded-stall');return}}pollAgain()}catch(e){if(stopped)return;const state=pub?.peer?.connectionState;const missing=/no session/i.test(String(e?.message));if(missing||state==='failed'||state==='closed'||now()-lastControl>45000){await stopEncoded();retry(missing?'encoded-old-session':'encoded-control');return}pollAgain()}}
 async function startCore(){if(stopped||starting||pub||!consentedTrack())return;if(!activeTrack()){retry('encoded-track-wait');return}starting=true;lastCount=0;badSince=0;healthySince=0;try{phase('encoded-check');const cap=await signal({type:'video-capabilities',sourceId});if(stopped||!consentedTrack())return;if(!activeTrack()){retry('encoded-track-wait');return}if(cap?.sourceId!==sourceId)throw Error('Mismatched camera capability receipt');const ready=cap.mode==='encoded-plus-jpeg'&&cap.webRtcVideo===true;eligible=typeof cap.encodedEnrolled==='boolean'?cap.encodedEnrolled:(ready||eligible===true);if(!eligible){phase('sampled-only');return}if(!ready){retry('encoded-service-wait');return}sampleOptions.width=Math.min(1280,Math.max(480,Number(cap.sampleWidth)||640));sampleOptions.quality=Math.min(.8,Math.max(.3,Number(cap.sampleQuality)||.55));const track=activeTrack();if(!track)return;epoch=crypto.randomUUID();phase('encoded-negotiating');const signalWide=m=>signal(m.type==='video-status'&&outputs?.sourceSize?{...m,sourceSize:outputs.sourceSize}:m);
 const p=await openPublisher({track,sourceId,epoch,signal:signalWide,encodedOnly:true,maxBitrate:cap.maxBitrate,maxFramerate:cap.maxFramerate});if(stopped||!activeTrack()){await p.close();if(!stopped&&consentedTrack())retry('encoded-track-wait');return}pub=p;lastControl=now();void poll()
 if(outputs&&cap.selectedRoi===true){
   const e=epoch
   detail=selectedCameraRoi({sourceId,epoch:e,outputs,signal,openPublisher,schedule,cancel,
    current:()=>!stopped&&pub===p&&epoch===e&&!!activeTrack(),maxBitrate:cap.maxBitrate,maxFramerate:cap.maxFramerate})
 }}catch(e){const overlap=/already has a live session|session already exists/i.test(String(e?.message));await stopEncoded();if(!stopped)retry(overlap?'encoded-old-session':'encoded-negotiation')}finally{starting=false}}
 function start(){if(startTask)return startTask;startTask=startCore().finally(()=>{startTask=null});return startTask} void start();return{close,closeAndWait};
}
// Keep AudioWorklet capture immediate. Batch only contiguous native PCM and
// pipeline up to three durable ACKs through the ordered transport. No resample.
export function createPcmQueue({sourceId,send,onReceipt,onError,onDiagnostic,now=Date.now,mono=()=>performance.now(),makeEpoch=()=>crypto.randomUUID(),targetSeconds=.24,maxInflight=3,maxQueued=24}){
 let epoch=makeEpoch(),sequence=0,format=null,current=null,queue=[],inflight=0,inflightFrames=0,closed=false,captured=0,accepted=0,lastAck=null,lastAckLatency=null,lastCallback=null,failed=0,gaps=0,discarded=0;
 const snapshot=()=>({capturedFrames:captured,acceptedFrames:accepted,callbackCount:callbacks,lastCallbackAt:lastCallback,lastAckAt:lastAck,pendingBatches:queue.length+inflight,pendingFrames:queue.reduce((n,x)=>n+x.metadata.sampleCount,0)+(current?.n||0)+inflightFrames,unconfirmedFrames:inflightFrames,ackLatencyMs:lastAckLatency,gapFrames:gaps,droppedFrames:discarded,sampleRate:format?.rate||null,channels:format?.ch||null});let callbacks=0;
 function diagnostic(event,extra={}){onDiagnostic?.({event,...snapshot(),...extra})}
 function fail(error){if(closed)return;failed++;discarded+=queue.reduce((n,x)=>n+x.metadata.sampleCount,0)+(current?.n||0);closed=true;diagnostic('transport-error',{errorName:error?.name||'Error',reason:String(error?.message||'Audio transport failure').slice(0,160)});queue=[];current=null;onError?.(error)}
 function flush(){if(!current||closed)return;const c=current;current=null;const bytes=new Uint8Array(c.n*c.ch*4);let offset=0;for(const b of c.parts){bytes.set(b,offset);offset+=b.length}const metadata={type:'sample',sourceId,epoch:c.epoch,sequence:c.sequence,observedAtMs:c.observedAtMs,monotonicMs:c.monotonicMs,format:'f32le',sampleRate:c.rate,channels:c.ch,sampleTime:c.first,sampleCount:c.n,clockBasis:'AudioContext exact native sample indices, contiguous transport batch; no physical clock sync'};if(queue.length+inflight>=maxQueued){discarded+=c.n;fail(Error('Microphone transport backlog exceeded; capture gap recorded'));return}queue.push({metadata,bytes});drain()}
 function drain(){while(!closed&&inflight<maxInflight&&queue.length){const {metadata,bytes}=queue.shift();inflight++;inflightFrames+=metadata.sampleCount;Promise.resolve().then(()=>send(metadata,bytes)).then(ack=>{if(closed)return;if(ack?.ok!==true||ack.sourceId!==sourceId||ack.epoch!==metadata.epoch||ack.sequence!==metadata.sequence)throw Error('Mismatched durable microphone receipt');accepted+=metadata.sampleCount;lastAck=now();lastAckLatency=Math.max(0,lastAck-metadata.observedAtMs);onReceipt?.(ack);diagnostic('media-ack')}).catch(fail).finally(()=>{inflight--;inflightFrames-=metadata.sampleCount;drain();
 // Do not wait for a new callback once a slot becomes available.
 if(!closed&&inflight<maxInflight&&!queue.length&&current&&current.n>=Math.max(1,Math.round(current.rate*targetSeconds)))flush()})}}
 function push(p){if(closed)return;try{const bytes=new Uint8Array(p.pcm),rate=p.sampleRate,ch=p.channels,n=p.sampleCount,first=p.sampleTime;if(!Number.isInteger(rate)||rate<8000||rate>192000||!Number.isInteger(ch)||ch<1||ch>8||!Number.isInteger(n)||n<1||!Number.isSafeInteger(first)||first<0||bytes.length!==n*ch*4||bytes.length>1000000)throw Error('Invalid native PCM block');captured+=n;callbacks++;lastCallback=now();const cap=Math.min(32768,Math.floor(1000000/(ch*4))),target=Math.min(cap,Math.max(1,Math.round(rate*targetSeconds)));if(n>cap)throw Error('Native PCM block exceeds receiver cap');const changed=format&&(format.rate!==rate||format.ch!==ch);if(changed){flush();epoch=makeEpoch();sequence=0;diagnostic('format-change')};if(format&&!changed&&format.next!==first){flush();gaps+=Math.max(0,first-format.next);diagnostic('capture-gap')}format={rate,ch,next:first+n};if(current&&(current.n+n>cap||current.rate!==rate||current.ch!==ch||current.first+current.n!==first))flush();if(closed)return;if(!current)current={epoch,sequence:sequence++,rate,ch,first,n:0,parts:[],observedAtMs:lastCallback,monotonicMs:mono()};current.parts.push(bytes);current.n+=n;current.observedAtMs=lastCallback;current.monotonicMs=mono();// A full in-flight window means there is no slot for this packet yet.
 // Keep accepting adjacent callbacks within the existing receiver capacity.
 if(current.n>=target&&(inflight<maxInflight||current.n===cap))flush();if(callbacks===1)diagnostic('capture-first')}catch(e){fail(e)}}
 function close(){if(closed)return;discarded+=queue.reduce((n,x)=>n+x.metadata.sampleCount,0)+(current?.n||0);closed=true;diagnostic('capture-stopped');queue=[];current=null}
 return {push,flush,close,snapshot,get closed(){return closed}};
}
export async function microphoneProducer({stream,sourceId,send,onReceipt,onError,onDiagnostic,audioContext=null,now=Date.now,mono=()=>performance.now()}) {
 const Audio=globalThis.AudioContext||globalThis.webkitAudioContext;if(!Audio)throw Error('AudioContext unavailable');const ctx=audioContext||new Audio(),owned=!audioContext;if(!ctx.audioWorklet){if(owned)await ctx.close();throw Error('Native PCM transport requires AudioWorklet')};let closed=false,worklet,source,mute;
 const queue=createPcmQueue({sourceId,send,onReceipt,onError:e=>{close();onError?.(e)},onDiagnostic,now,mono});
 function close(){if(closed)return;closed=true;queue.close();worklet?.disconnect();source?.disconnect();mute?.disconnect();if(owned)ctx.close().catch(()=>{})}
 try{const resumed=ctx.resume();await ctx.audioWorklet.addModule(new URL('./pcm-tap-worklet.js?v=2',import.meta.url).href);await Promise.race([resumed.catch(()=>{}),new Promise(r=>setTimeout(r,1500))]);if(ctx.state!=='running')throw Error('Browser audio context suspended; capture permission may already be granted');source=ctx.createMediaStreamSource(stream);worklet=new AudioWorkletNode(ctx,'housebot-pcm-tap',{numberOfInputs:1,numberOfOutputs:1,channelCountMode:'max',outputChannelCount:[1]});source.connect(worklet);mute=ctx.createGain();mute.gain.value=0;worklet.connect(mute).connect(ctx.destination);worklet.port.onmessage=e=>{if(!closed)queue.push(e.data)};return{close,sampleRate:ctx.sampleRate,snapshot:queue.snapshot};}catch(e){close();throw e}
}







