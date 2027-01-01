/** Same call participant can attach received audio/video to one selected browser
 * output. No SDK join, capture, native audio element or arbitrary peer access. */
export async function createIntercomPlaybackGraph({root,current,onReference=()=>false,mapOutputClock,destinationId,referenceSourceId,context,workletUrl=new URL('./intercom-stem.worklet.js',import.meta.url).href,testMuted=false,onReceipt=()=>{}}){
 if(!root||typeof current!=='function'||typeof destinationId!=='string'||!destinationId)throw Error('Selected paired output required');
 const ctx=context??new AudioContext({sampleRate:48000});const owned=!context;let closed=false,graphRevision=0,previous=null;
 await ctx.resume();if(ctx.state!=='running'||ctx.sampleRate!==48000){if(owned)await ctx.close();throw Error('48k speaker output gesture required')}
 await ctx.audioWorklet.addModule(workletUrl);
 const bus=ctx.createGain(),master=ctx.createGain(),stem=new AudioWorkletNode(ctx,'hb-intercom-stem',{numberOfInputs:1,numberOfOutputs:1,outputChannelCount:[2]});bus.connect(master).connect(stem);
 if(testMuted){const mute=ctx.createGain();mute.gain.value=0;stem.connect(mute).connect(ctx.destination)}else stem.connect(ctx.destination);
 const pane=document.createElement('section');pane.className='hb-intercom-display';pane.hidden=true;const grid=document.createElement('div');grid.className='hb-intercom-grid';pane.append(grid);root.append(pane);
 const tracks=new Map();const admitted=x=>!closed&&!!current()&&x?.active?.()===true&&x.context?.sessionId&&Number.isSafeInteger(x.context.epoch);
 const sync=()=>{pane.hidden=!grid.children.length;grid.dataset.count=String(grid.children.length)};
 const detach=sid=>{const x=tracks.get(sid);if(!x)return;tracks.delete(sid);x.release();sync()};
 function record(x,kind,release){const sid=x.publication?.trackSid;if(!sid||tracks.has(sid))throw Error('Duplicate or missing track');tracks.set(sid,{x,kind,release});return()=>detach(sid)}
 const check=(x,kind)=>{if(!admitted(x)||x.track?.mediaStreamTrack?.kind!==kind||x.track.mediaStreamTrack.readyState!=='live'||x.sourceClass!==(kind==='audio'?'intercom':'guest-camera')||!x.participantId)throw Error('Accepted call track required')};
 function attachCallAudio(x){check(x,'audio');const source=ctx.createMediaStreamSource(new MediaStream([x.track.mediaStreamTrack]));const gain=ctx.createGain();source.connect(gain).connect(bus);return record(x,'audio',()=>{source.disconnect();gain.disconnect()})}
 function attachGuestVideo(x){check(x,'video');const cell=document.createElement('div'),video=document.createElement('video');video.autoplay=true;video.playsInline=true;video.muted=true;video.srcObject=new MediaStream([x.track.mediaStreamTrack]);cell.append(video);grid.append(cell);let frames=0,rvfc=null;
 const release=record(x,'video',()=>{if(rvfc!==null)video.cancelVideoFrameCallback?.(rvfc);video.pause();video.srcObject=null;cell.remove()});const next=()=>{if(!admitted(x)||!tracks.has(x.publication.trackSid))return;rvfc=video.requestVideoFrameCallback?.((_,m)=>{frames++;if(frames===1||frames%60===0)onReceipt({...x.context,destinationId,type:'video-presented',trackSid:x.publication.trackSid,frames,width:m.width,height:m.height});next()})};void video.play().then(next).catch(()=>{});sync();return release}
 stem.port.onmessage=e=>{const b=e.data;if(closed||!referenceSourceId||!b?.pcm)return;const active=[...tracks].filter(([,v])=>v.kind==='audio'&&admitted(v.x));if(!active.length)return;const a=active[0][1].x.context;if(active.some(([,v])=>v.x.context.sessionId!==a.sessionId||v.x.context.epoch!==a.epoch))return;
 const stamp=ctx.getOutputTimestamp?.();const estimate=stamp&&stamp.performanceTime>0?stamp.performanceTime+(b.startFrame/b.rate-stamp.contextTime)*1000:null;
 const mapped=Number.isFinite(estimate)?mapOutputClock?.(estimate):null,known=Number.isFinite(mapped?.outputEstimateUtcMs)&&Number.isFinite(mapped?.clockUncertaintyMs)&&mapped.clockUncertaintyMs>=0;
 const key=a.sessionId+':'+a.epoch;if(previous?.key!==key){graphRevision++;previous=null}
 const list=active.map(([trackSid,v])=>({trackSid,participantId:v.x.participantId}));const gap=previous?Math.max(0,b.startFrame-previous.end):0;
 const accepted=onReference({...b,sessionId:a.sessionId,epoch:a.epoch,destinationId,referenceSourceId,participantId:list.length===1?list[0].participantId:null,trackSid:list.length===1?list[0].trackSid:null,tracks:list,graphRevision,format:'f32le-interleaved',sourceClass:'intercom',referenceRole:'call-managed-graph',clockBasis:'browser-digital-graph-output-estimate',outputEstimateUtcMs:known?mapped.outputEstimateUtcMs:null,clockUncertaintyMs:known?mapped.clockUncertaintyMs:null,discontinuityFrames:gap,physicalVerified:false});
 if(accepted!==false)previous={key,end:b.startFrame+b.frames};
 };
 const watchdog=setInterval(()=>{for(const [sid,v]of tracks)if(!admitted(v.x))detach(sid)},100);
 return {attachCallAudio,attachGuestVideo,setGain(v){if(!Number.isFinite(v)||v<0||v>1||closed)throw Error('Invalid gain');master.gain.setTargetAtTime(v,ctx.currentTime,.02)},async close(){if(closed)return;closed=true;clearInterval(watchdog);for(const sid of [...tracks.keys()])detach(sid);pane.remove();stem.port.onmessage=null;stem.port.postMessage({type:'stop'});stem.disconnect();bus.disconnect();master.disconnect();if(owned)await ctx.close()}}
}
