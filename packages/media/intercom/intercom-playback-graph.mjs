import {createGroupMeetingView} from './group-meeting-view.mjs';
import {hostMeetingRoster} from './host-meeting-presentation.mjs';
/** Same call participant can attach received audio/video to one selected browser
 * output. No SDK join, capture, native audio element or arbitrary peer access. */
export async function createIntercomPlaybackGraph({root,current,onReference=()=>false,mapOutputClock,destinationId,referenceSourceId,context,workletUrl=new URL('./intercom-stem.worklet.js',import.meta.url).href,testMuted=false,onReceipt=()=>{},outputMode='browser',onSource=null,recordingAllowed=()=>false,onRecordingStem=()=>false,recordingHealth=false,recordingDrain=null}){
 if(!root||typeof current!=='function'||typeof destinationId!=='string'||!destinationId)throw Error('Selected paired output required');
 if(!['browser','base-source'].includes(outputMode)||outputMode==='base-source'&&typeof onSource!=='function')throw Error('Explicit base source delivery required');
 const ctx=context??new AudioContext({sampleRate:48000});const owned=!context;let closed=false,graphRevision=0,previous=null,meterAt=0,meterSum=0,meterSamples=0,meterPeak=0,meterNonzero=0,statsBusy=false,inboundPrior=new Map();
 await ctx.resume();if(ctx.state!=='running'||ctx.sampleRate!==48000){if(owned)await ctx.close();throw Error('48k speaker output gesture required')}
 await ctx.audioWorklet.addModule(workletUrl);
 const bus=ctx.createGain(),master=ctx.createGain(),stem=new AudioWorkletNode(ctx,'hb-intercom-stem',{numberOfInputs:1,numberOfOutputs:1,outputChannelCount:[2]});bus.connect(master).connect(stem);
 if(testMuted||outputMode==='base-source'){const mute=ctx.createGain();mute.gain.value=0;stem.connect(mute).connect(ctx.destination)}else stem.connect(ctx.destination);
 const pane=document.createElement('section');pane.className='hb-intercom-display';pane.hidden=true;root.append(pane);const meeting=createGroupMeetingView(pane,{mode:'host',heading:false,hideResident:true});let visualRoster=null,hostPreviewRelease=null;
 const tracks=new Map();let tapRevision=0,lastContext=null,lastGraphAt=null,lastRecordingAt=null,lastHealthAt=0;const admitted=x=>!closed&&!!current()&&x?.active?.()===true&&x.context?.sessionId&&Number.isSafeInteger(x.context.epoch);
 const sync=()=>{const people=(visualRoster?.participants||[]).filter(p=>p.role==='guest');pane.hidden=people.length<=1&&!hostPreviewRelease&&![...tracks.values()].some(v=>v.kind==='video')};
 function setRoster(grant,presentation){const r=hostMeetingRoster(grant,presentation);if(!r||closed||!current()||visualRoster&&(visualRoster.sessionId!==r.sessionId||visualRoster.epoch!==r.epoch))return false;visualRoster=r;meeting.setRoster(r);sync();return true}
 const detach=sid=>{const x=tracks.get(sid);if(!x)return;tracks.delete(sid);
 if(x.tap?.finish&&x.tap.allowed())void x.tap.finish();else x.tap?.close();
 x.release();sync()};
 function record(x,kind,release,gain=null){const sid=x.publication?.trackSid;if(!sid||tracks.has(sid))throw Error('Duplicate or missing track');tracks.set(sid,{x,kind,release,gain,tap:null});if(kind==='audio')lastContext=x.context;return()=>detach(sid)}
 const check=(x,kind)=>{if(!admitted(x)||x.track?.mediaStreamTrack?.kind!==kind||x.track.mediaStreamTrack.readyState!=='live'||x.sourceClass!==(kind==='audio'?'intercom':'guest-camera')||!x.participantId)throw Error('Accepted call track required')};
  function syncRecording(sid,v){
  const x=v.x,eligible=v.kind==='audio'&&admitted(x)&&recordingAllowed(x.participantId,x.context)===true;
  if(!eligible){v.tap?.close();v.tap=null;return}
  if(v.tap||!v.gain||recordingDrain&&!recordingDrain.accepting())return;
  const tap=new AudioWorkletNode(ctx,'hb-intercom-stem',{processorOptions:{recordingOnly:!!recordingDrain},numberOfInputs:1,numberOfOutputs:1,outputChannelCount:[2]}),zero=ctx.createGain();zero.gain.value=0;const revision=++tapRevision;
  // Branch from one exact decoded participant; zero sink drives the processor
  // but never plays a second audio copy or mixes another participant.
  v.gain.connect(tap).connect(zero).connect(ctx.destination);
  if(recordingDrain){
   const binding={sessionId:x.context.sessionId,epoch:x.context.epoch,destinationId,participantId:x.participantId,trackSid:sid,
    tracks:[{trackSid:sid,participantId:x.participantId}],graphRevision:revision,format:'f32le-interleaved',sourceClass:'intercom',
    sourceRole:'accepted-remote-recording-stem',clockBasis:'browser-graph-sample-clock',physicalVerified:false};
   const entry=recordingDrain.bind({port:tap.port,binding,eligible:()=>admitted(x)&&recordingAllowed(x.participantId,x.context)===true,
    onPacket:()=>{lastRecordingAt=performance.now()},detach(){try{v.gain.disconnect(tap)}catch{}tap.disconnect();zero.disconnect()}});
   v.tap={...entry,close:entry.abort};return;
  }
  tap.port.onmessage=e=>{
   const b=e.data;if(!b?.pcm||!admitted(x)||recordingAllowed(x.participantId,x.context)!==true)return;
   lastRecordingAt=performance.now();onRecordingStem({...b,sessionId:x.context.sessionId,epoch:x.context.epoch,destinationId,participantId:x.participantId,trackSid:sid,tracks:[{trackSid:sid,participantId:x.participantId}],graphRevision:revision,format:'f32le-interleaved',sourceClass:'intercom',sourceRole:'accepted-remote-recording-stem',clockBasis:'browser-graph-sample-clock',physicalVerified:false,sourceCreatedUtcMs:Date.now()});
  };
  v.tap={close(){tap.port.onmessage=null;tap.port.postMessage({type:'stop'});v.gain.disconnect(tap);tap.disconnect();zero.disconnect()}};
 }
 function attachCallAudio(x){check(x,'audio');const source=ctx.createMediaStreamSource(new MediaStream([x.track.mediaStreamTrack]));const gain=ctx.createGain();const decoder=document.createElement('audio');decoder.hidden=true;decoder.autoplay=true;decoder.muted=true;decoder.volume=0;decoder.playsInline=true;try{if(typeof x.track.attach!=='function'||typeof x.track.detach!=='function')throw Error('Remote audio attach unavailable');x.track.attach(decoder);decoder.muted=true;decoder.volume=0;root.append(decoder);source.connect(gain).connect(bus);void decoder.play().catch(()=>onReceipt({...x.context,destinationId,type:'audio-attach-failed',reason:'decoder-play-failed'}));return record(x,'audio',()=>{source.disconnect();gain.disconnect();decoder.pause();x.track.detach(decoder);decoder.srcObject=null;decoder.remove()},gain)}catch(e){source.disconnect();gain.disconnect();decoder.pause();try{x.track.detach?.(decoder)}catch{}decoder.srcObject=null;decoder.remove();throw e}}
 function setHostPreview(track){hostPreviewRelease?.();hostPreviewRelease=null;if(track&&visualRoster&&!closed&&current()){hostPreviewRelease=meeting.attachHostVideo({participantId:visualRoster.participantId,track,context:visualRoster,active:()=>!closed&&!!current()})}sync()}
 function attachGuestVideo(x){check(x,'video');const releaseVideo=meeting.attachVideo(x),video=releaseVideo.element;let frames=0,rvfc=null;
 const release=record(x,'video',()=>{if(rvfc!==null)video.cancelVideoFrameCallback?.(rvfc);releaseVideo()});const next=()=>{if(!admitted(x)||!tracks.has(x.publication.trackSid))return;rvfc=video.requestVideoFrameCallback?.((_,m)=>{frames++;if(frames===1||frames%60===0)onReceipt({...x.context,destinationId,type:'video-presented',trackSid:x.publication.trackSid,frames,width:m.width,height:m.height});next()})};void video.play().then(next).catch(()=>{});sync();return release}

 stem.port.onmessage=e=>{const b=e.data;if(closed||outputMode==='browser'&&!referenceSourceId||!b?.pcm)return;const active=[...tracks].filter(([,v])=>v.kind==='audio'&&admitted(v.x));if(!active.length)return;const a=active[0][1].x.context;lastContext=a;lastGraphAt=performance.now();if(active.some(([,v])=>v.x.context.sessionId!==a.sessionId||v.x.context.epoch!==a.epoch))return;
 const samples=new Float32Array(b.pcm);for(const v of samples){meterSum+=v*v;meterSamples++;meterPeak=Math.max(meterPeak,Math.abs(v));if(Math.abs(v)>1e-5)meterNonzero++}if(performance.now()-meterAt>=1000){const muted=active.filter(([,v])=>v.x.track.mediaStreamTrack.muted===true).length;onReceipt({...a,destinationId,type:"audio-meter",reason:`rms=${Math.sqrt(meterSum/Math.max(1,meterSamples)).toFixed(6)};peak=${meterPeak.toFixed(6)};n=${meterSamples};nz=${meterNonzero};tracks=${active.length};muted=${muted}`});if(!statsBusy){statsBusy=true;void Promise.all(active.map(async([,v])=>{try{return await v.x.track.getRTCStatsReport?.()}catch{return null}})).then(rows=>{if(closed)return;let pk=0,by=0,sm=0,en=0,count=0,jitterDelta=0,emittedDelta=0;for(const row of rows)for(const t of row?.values?.()??[])if(t.type==="inbound-rtp"&&(t.kind==="audio"||t.mediaType==="audio")){count++;const old=inboundPrior.get(t.id),delay=t.jitterBufferDelay,emitted=t.jitterBufferEmittedCount;if(Number.isFinite(delay)&&Number.isFinite(emitted)){if(old&&delay>=old.delay&&emitted>=old.emitted){jitterDelta+=delay-old.delay;emittedDelta+=emitted-old.emitted}inboundPrior.set(t.id,{delay,emitted})}pk+=Number.isFinite(t.packetsReceived)?t.packetsReceived:0;by+=Number.isFinite(t.bytesReceived)?t.bytesReceived:0;sm+=Number.isFinite(t.totalSamplesReceived)?t.totalSamplesReceived:0;en+=Number.isFinite(t.totalAudioEnergy)?t.totalAudioEnergy:0}if(count)onReceipt({...a,destinationId,type:"audio-rtp",reason:`pk=${Math.round(pk)};by=${Math.round(by)};sm=${Math.round(sm)};en=${en.toFixed(6)};ctx=${ctx.state}`});if(emittedDelta>0)onReceipt({...a,destinationId,type:'audio-jitter',reason:`ms=${(1000*jitterDelta/emittedDelta).toFixed(2)};count=${Math.round(emittedDelta)}`})}).catch(()=>{}).finally(()=>{statsBusy=false})}meterAt=performance.now();meterSum=0;meterSamples=0;meterPeak=0;meterNonzero=0} const stamp=ctx.getOutputTimestamp?.();const estimate=stamp&&stamp.performanceTime>0?stamp.performanceTime+(b.startFrame/b.rate-stamp.contextTime)*1000:null;
 const mapped=Number.isFinite(estimate)?mapOutputClock?.(estimate):null,known=Number.isFinite(mapped?.outputEstimateUtcMs)&&Number.isFinite(mapped?.clockUncertaintyMs)&&mapped.clockUncertaintyMs>=0;
 const key=a.sessionId+':'+a.epoch;if(previous?.key!==key){graphRevision++;previous=null}
 const list=active.map(([trackSid,v])=>({trackSid,participantId:v.x.participantId}));const gap=previous?Math.max(0,b.startFrame-previous.end):0;
 // For the base source the worklet is a decoder/mix only, not the
 // acoustic output. Never forward this as a physical-reference stream.
 const common={...b,sessionId:a.sessionId,epoch:a.epoch,destinationId,participantId:list.length===1?list[0].participantId:null,trackSid:list.length===1?list[0].trackSid:null,tracks:list,graphRevision,format:'f32le-interleaved',sourceClass:'intercom',discontinuityFrames:gap,physicalVerified:false};
 const accepted=outputMode==='base-source'?onSource({...common,sourceRole:'accepted-remote-audio',clockBasis:'browser-graph-sample-clock',sourceCreatedUtcMs:Date.now()}):onReference({...common,referenceSourceId,referenceRole:'call-managed-graph',clockBasis:'browser-digital-graph-output-estimate',outputEstimateUtcMs:known?mapped.outputEstimateUtcMs:null,clockUncertaintyMs:known?mapped.clockUncertaintyMs:null});
 if(accepted!==false)previous={key,end:b.startFrame+b.frames};
 };
 const watchdog=setInterval(()=>{for(const [sid,v]of tracks){if(!admitted(v.x))detach(sid);else try{syncRecording(sid,v)}catch{v.tap?.close();v.tap=null}}
 const now=performance.now();if(recordingHealth&&lastContext&&current()&&!closed&&now-lastHealthAt>=1000){lastHealthAt=now;const exact=[...tracks.values()].filter(v=>v.kind==='audio'&&admitted(v.x)).map(v=>({muted:v.x.track.mediaStreamTrack.muted===true,ended:v.x.track.mediaStreamTrack.readyState!=='live',recordingTap:!!v.tap}));onReceipt({...lastContext,destinationId,type:'audio-graph-health',reason:audioGraphHealth({tracks:exact,context:ctx.state,now,lastGraphAt,lastRecordingAt})})}
 },100);
 return {attachCallAudio,attachGuestVideo,setHostPreview,setRoster,setGain(v){if(!Number.isFinite(v)||v<0||v>1||closed)throw Error('Invalid gain');master.gain.setTargetAtTime(v,ctx.currentTime,.02)},async close(){if(closed)return;closed=true;recordingDrain?.close();clearInterval(watchdog);for(const sid of [...tracks.keys()])detach(sid);meeting.close();pane.remove();stem.port.onmessage=null;stem.port.postMessage({type:'stop'});stem.disconnect();bus.disconnect();master.disconnect();if(owned)await ctx.close()}}
}





export function audioGraphHealth({tracks,context,now,lastGraphAt,lastRecordingAt}){
 const age=x=>Number.isFinite(x)?Math.max(0,Math.min(10000000,Math.round(now-x))):-1;
 const list=Array.isArray(tracks)?tracks:[],n=list.length,muted=list.filter(x=>x.muted===true).length,ended=list.filter(x=>x.ended===true).length,taps=list.filter(x=>x.recordingTap===true).length;
 const ctx=['running','suspended','closed','interrupted'].includes(context)?context:'unknown';
 return 'tracks='+n+';muted='+muted+';ended='+ended+';taps='+taps+';graphage='+age(lastGraphAt)+';recordage='+age(lastRecordingAt)+';ctx='+ctx;
}
