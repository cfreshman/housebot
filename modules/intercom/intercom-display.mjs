const id=x=>typeof x==='string'&&x.length>0&&x.length<=160;
const valid=g=>g?.ok===true&&g.type==='intercom-display-grant'&&g.accepted===true&&id(g.sessionId)&&Number.isSafeInteger(g.epoch)&&id(g.destinationId)&&id(g.media?.room)&&id(g.media?.identity)&&typeof g.media?.token==='string'&&typeof g.media?.url==='string';
const k=(g)=>({sessionId:g.sessionId,epoch:g.epoch,destinationId:g.destinationId});
/** Controller-created admission and exact destination binding required. This
 * interface does not grant access, capture mic/camera, invoke getUserMedia, or
 * independently choose audio/video destinations. */
export async function mountAcceptedIntercomDisplay({root,sdk,grant,current,onReceipt=()=>{},onReference=()=>{},refreshRoster,context,mapOutputClock,workletUrl=new URL('./intercom-stem.worklet.js',import.meta.url).href,testMuted=false}){
 if(!valid(grant)||typeof current!=='function'||!current(k(grant))||!root||!sdk?.Room)throw Error('Accepted exact display admission required');
 if(!grant.video&&!grant.audio)throw Error('No display capability selected');
 const bind=k(grant),allowed=new Map(),attached=new Map(),room=new sdk.Room({adaptiveStream:true,dynacast:true});
 let closed=false,watch=null,serial=Promise.resolve(),ctx=null,bus=null,stem=null,master=null,ownedCtx=false,frameEpoch=0;
 const active=()=>!closed&&current(bind)===true;const receipt=(type,x={})=>onReceipt({...bind,type,at:Date.now(),...x});
 function roster(rows){if(Array.isArray(rows)){allowed.clear();for(const r of rows)if(id(r.identity)&&id(r.participantId)&&['resident','guest'].includes(r.role))allowed.set(r.identity,r)}}
 roster(grant.participants);
 const pane=document.createElement('section');pane.className='hb-intercom-display';pane.hidden=true;pane.setAttribute('aria-label','Accepted intercom video');const grid=document.createElement('div');grid.className='hb-intercom-grid';pane.append(grid);root.append(pane);
 function syncPane(){const n=grid.children.length;pane.hidden=!active()||!grant.video||n===0;grid.dataset.count=String(n)}
 async function audioGraph(){
  if(!grant.audio)return;
  ctx=context??new AudioContext({sampleRate:48000});ownedCtx=!context;
  await ctx.resume();if(ctx.state!=='running')throw Error('Playback gesture required');
  await ctx.audioWorklet.addModule(workletUrl);if(!active())throw Error('Call ended during audio setup');
  bus=ctx.createGain();master=ctx.createGain();master.gain.value=1;
  stem=new AudioWorkletNode(ctx,'hb-intercom-stem',{numberOfInputs:1,numberOfOutputs:1,outputChannelCount:[2]});
  bus.connect(master).connect(stem);
  // test graph connects only through a zero-gain fixture sink. Production is
  // the explicitly selected browser output, with no parallel native <audio>.
  if(testMuted){const mute=ctx.createGain();mute.gain.value=0;stem.connect(mute).connect(ctx.destination)}else stem.connect(ctx.destination);
  stem.port.onmessage=e=>{const r=e.data;if(!active()||!r||!Number.isSafeInteger(r.startFrame)||!(r.pcm instanceof ArrayBuffer))return;
   const stamp=ctx.getOutputTimestamp?.();const clockKnown=stamp&&Number.isFinite(stamp.contextTime)&&Number.isFinite(stamp.performanceTime)&&stamp.performanceTime>0;
   const speakerOutputEstimateMs=clockKnown?stamp.performanceTime+(r.startFrame/r.rate-stamp.contextTime)*1000:null;
   const mapped=clockKnown&&typeof mapOutputClock==='function'?mapOutputClock(speakerOutputEstimateMs):null;
   const clockMapped=Number.isFinite(mapped?.outputEstimateUtcMs)&&Number.isFinite(mapped?.clockUncertaintyMs)&&mapped.clockUncertaintyMs>=0;
   const tracks=[...attached].filter(([,x])=>x.kind==='audio').map(([trackSid,x])=>({trackSid,participantId:x.participantId}));if(!id(grant.referenceSourceId)||!tracks.length)return;
   onReference({...bind,...r,graphRevision:frameEpoch,format:'f32le-interleaved',referenceSourceId:grant.referenceSourceId,sourceClass:'intercom',referenceRole:'call-managed-graph',outputEstimateUtcMs:clockMapped?mapped.outputEstimateUtcMs:null,clockUncertaintyMs:clockMapped?mapped.clockUncertaintyMs:null,clockBasis:'browser-digital-graph-output-estimate',browserPerformanceAnchorMs:performance.now(),browserWallAnchorMs:Date.now(),browserOutputEstimateMs:speakerOutputEstimateMs,outputClockKnown:!!clockKnown,physicalVerified:false,tracks,participantId:tracks.length===1?tracks[0].participantId:null,trackSid:tracks.length===1?tracks[0].trackSid:null});
  };
 }
 function permitted(pub,peer){const p=allowed.get(peer.identity);if(!p)return false;return (grant.audio&&pub.kind==='audio'&&pub.source===sdk.Track.Source.Microphone)||(grant.video&&p.role==='guest'&&p.video===true&&pub.kind==='video'&&pub.source===sdk.Track.Source.Camera)}
 function detach(sid){const x=attached.get(sid);if(!x)return;attached.delete(sid);x.release();syncPane();receipt('track-detached',{trackSid:sid,participantId:x.participantId,kind:x.kind})}
 function add(track,pub,peer){if(!active()||!permitted(pub,peer)){pub.setSubscribed(false);return}if(attached.has(pub.trackSid))return;const p=allowed.get(peer.identity);const sid=pub.trackSid;
  if(track.mediaStreamTrack?.readyState!=='live'){pub.setSubscribed(false);return}
  if(pub.kind==='audio'){
   if(!bus){pub.setSubscribed(false);return}
   const source=ctx.createMediaStreamSource(new MediaStream([track.mediaStreamTrack])),gain=ctx.createGain();source.connect(gain).connect(bus);
   attached.set(sid,{kind:'audio',participantId:p.participantId,identity:peer.identity,release:()=>{source.disconnect();gain.disconnect()}});
  }else{
   const cell=document.createElement('div'),v=document.createElement('video');v.autoplay=true;v.playsInline=true;v.muted=true;v.srcObject=new MediaStream([track.mediaStreamTrack]);cell.append(v);grid.append(cell);
   let count=0,rvfc=null;const next=()=>{if(!active()||!attached.has(sid))return;rvfc=v.requestVideoFrameCallback?.((_,m)=>{count++;if(count===1||count%60===0)receipt('video-presented',{trackSid:sid,participantId:p.participantId,frames:count,width:m.width,height:m.height});next()})};
   attached.set(sid,{kind:'video',participantId:p.participantId,identity:peer.identity,release:()=>{if(rvfc!=null)v.cancelVideoFrameCallback?.(rvfc);v.pause();v.srcObject=null;cell.remove()}});
   void v.play().then(next).catch(()=>receipt('video-unavailable',{trackSid:sid}));syncPane();
  }
  receipt('track-subscribed',{trackSid:sid,participantId:p.participantId,kind:pub.kind})
 }
 function offer(pub,peer){serial=serial.then(async()=>{if(!active())return;if(!allowed.has(peer.identity)&&refreshRoster){const r=await refreshRoster(bind);if(active()&&r?.sessionId===bind.sessionId&&r.epoch===bind.epoch)roster(r.participants)}if(active()&&permitted(pub,peer))pub.setSubscribed(true)}).catch(()=>{})}
 async function close(reason='explicit-close'){if(closed)return;closed=true;clearInterval(watch);pane.remove();for(const sid of [...attached.keys()])detach(sid);if(stem){stem.port.onmessage=null;stem.port.postMessage({type:'stop'});stem.disconnect();}bus?.disconnect();master?.disconnect();if(ownedCtx)await ctx?.close().catch(()=>{});await room.disconnect(false).catch(()=>{});receipt('display-closed',{reason})}
 room.on(sdk.RoomEvent.TrackPublished,offer);room.on(sdk.RoomEvent.TrackSubscribed,add);room.on(sdk.RoomEvent.TrackUnsubscribed,(_,p)=>detach(p.trackSid));room.on(sdk.RoomEvent.ParticipantConnected,p=>{for(const pub of p.trackPublications.values())offer(pub,p)});room.on(sdk.RoomEvent.ParticipantDisconnected,p=>{for(const [sid,x] of attached)if(x.identity===p.identity)detach(sid)});room.on(sdk.RoomEvent.Disconnected,()=>void close('room-disconnected'));
 try{await audioGraph();if(!active())throw Error('Call ended');await room.connect(grant.media.url,grant.media.token,{autoSubscribe:false});if(!active())throw Error('Call ended');for(const p of room.remoteParticipants.values())for(const pub of p.trackPublications.values())offer(pub,p);watch=setInterval(()=>{if(!active())void close('admission-ended')},100);receipt('display-connected');return {close,setGain(value){if(!active()||!master||!Number.isFinite(value)||value<0||value>1)throw Error('Gain unavailable');master.gain.setTargetAtTime(value,ctx.currentTime,.02)},status:()=>({...bind,active:active(),tracks:[...attached].map(([trackSid,x])=>({trackSid,kind:x.kind,participantId:x.participantId}))})}}catch(e){await close('setup-failed');throw e}
}
