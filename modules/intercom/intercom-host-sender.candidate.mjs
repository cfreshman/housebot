// Accepted host PCM -> actual WebAudio MediaStreamTrack for LiveKit.
// The injected owner-local subscribe function supplies only selective host-lane
// PCM; no browser microphone, archive, or speaker destination is touched here.
export async function createHostPcmMic(context,{admission,subscribe,AudioContextClass=globalThis.AudioContext,active}){
 if(context.role!=='resident'||!context.active()||typeof subscribe!=='function'||typeof active!=='function'||!active(admission)||admission.sessionId!==context.sessionId||admission.epoch!==context.epoch||admission.policy!==context.mode)throw Error('Accepted host PCM admission required');
 const ac=new AudioContextClass({sampleRate:48000});await ac.resume();
 const dst=ac.createMediaStreamDestination(),sources=new Set();let closed=false,off=null,next=0,last=null,lastGeneration=null,received=0,dropped=0,meter={n:0,age:0,max:0,lead:0,queue:0};
 // Only count complete 16 kHz samples of an existing, scheduled buffer.
 // currentTime is the Web Audio graph cursor. It is neither wall-clock nor ADC time.
 let stamps=[],finished=[],cut=false;
 function progress(terminal=false){
  const t=Math.round(ac.currentTime*ac.sampleRate);
  while(stamps.length){
   const x=stamps[0],n=Math.floor((t-x.at)*16000/ac.sampleRate);
   if(n<1280&&!terminal)break;
   if(n>0)finished.push({id:x.id,endFrameExclusive:x.first+Math.min(1280,n)});
   stamps.shift()
  }
 }
 function roomCursor(id=null){
  if(closed||cut||!context.active()||!active(admission))return null;
  progress(!!id);
  if(id)cut=true;
  const ends=finished;finished=[];
  return ends.length||id?{id,ends}:null
 }
 const clear=()=>{progress();stamps=[];for(const source of sources){try{source.stop();source.disconnect()}catch{}}sources.clear();next=0;last=null};
 const release=()=>{if(closed)return;closed=true;try{off?.()}catch{}clear();for(const track of dst.stream.getTracks())track.stop();void ac.close().catch(()=>{})};
 function ingest(frame){
  if(closed||!context.active()||!active(admission)){release();return false}
  const m=frame?.meta,pcm=frame?.pcm;
  if(!m||m.sessionId!==context.sessionId||m.epoch!==context.epoch||m.micId!==admission.micId||m.micGeneration!==admission.micGeneration||m.policy!==context.mode||m.sampleRate!==16000||m.channels!==1||m.microphonePublished!==true||!Number.isSafeInteger(m.frameStart)||!(pcm instanceof Uint8Array)||pcm.byteLength!==2560){dropped++;return false}
  const t=ac.currentTime;
  if(lastGeneration!==null&&lastGeneration!==m.micGeneration||last!==null&&m.frameStart!==last+1280)clear();
  lastGeneration=m.micGeneration;
  if(next>t+.16||sources.size>=3){dropped++;return false}
  const view=new DataView(pcm.buffer,pcm.byteOffset,pcm.byteLength),b=ac.createBuffer(1,1280,16000),out=b.getChannelData(0);
  for(let i=0;i<1280;i++)out[i]=view.getInt16(i*2,true)/32768;
  const src=ac.createBufferSource();src.buffer=b;src.connect(dst);sources.add(src);src.onended=()=>{sources.delete(src);src.disconnect()};
  next=Math.max(next,t+.015);
  const captureAge=Date.now()-m.frameEndMs;
  if(Number.isFinite(captureAge)&&captureAge>=0&&captureAge<10000){meter.n++;meter.age+=captureAge;meter.max=Math.max(meter.max,captureAge);meter.lead+=(next-t)*1000;meter.queue+=Number.isFinite(m.queueAgeMs)?Math.max(0,m.queueAgeMs):0}
  src.start(next);
  if(!cut&&frame.roomStamp)stamps.push({id:frame.roomStamp,first:m.frameStart,at:Math.round(next*ac.sampleRate)});
  next+=.08;last=m.frameStart;received++;return true;
 }
 try{off=await subscribe(admission,ingest,roomCursor);if(closed||!active(admission)||!context.active())throw Error('Call ended before PCM subscription');return {track:dst.stream.getAudioTracks()[0],sourceId:admission.micId,sessionId:context.sessionId,epoch:context.epoch,policy:context.mode,release,stats:()=>({received,dropped,closed}),takeLatency:()=>{const m=meter;meter={n:0,age:0,max:0,lead:0,queue:0};return m.n?{n:m.n,age:Math.round(m.age/m.n),max:Math.round(m.max),lead:Math.round(m.lead/m.n),queue:Math.round(m.queue/m.n),dropped}:null}}}catch(e){release();throw e}
}
// This is the actual SDK sender and controller wiring; only the accepted grant
// from the owner controller can start it, never incoming request notification.
export async function joinAcceptedHost({joinIntercom,sdk,grant,admission,isAccepted,subscribeHostPcm,attachCallAudio,attachGuestVideo,refreshRoster,onReceipt,onState}){
 if(grant?.role!=='resident'||grant.sessionId!==admission?.sessionId||grant.epoch!==admission?.epoch||!isAccepted(admission))throw Error('Resident acceptance required');
 let mic=null,timer=null,stopped=false,busy=false;
 const media=await joinIntercom({sdk,grant,current:()=>isAccepted(admission),mode:admission.policy,denoise:admission.denoise===true,createCallMic:async c=>mic=await createHostPcmMic(c,{admission,subscribe:subscribeHostPcm,active:isAccepted}),attachCallAudio,attachGuestVideo,refreshRoster,onReceipt,onState});
 timer=setInterval(async()=>{
  if(stopped||!isAccepted(admission)||mic?.stats().closed){clearInterval(timer);return}
  if(busy)return;busy=true;
  try{
   const m=mic?.takeLatency();if(m)onReceipt?.({type:'uplink-latency',reason:`n=${m.n};age=${m.age};max=${m.max};lead=${m.lead};queue=${m.queue};drop=${m.dropped}`});
   const pubs=media.room?.localParticipant?.audioTrackPublications;
   const track=pubs&&[...pubs.values()].find(x=>x.track?.mediaStreamTrack===mic?.track)?.track;
   const stats=await track?.getRTCStatsReport?.();
   if(stats&&!stopped&&isAccepted(admission)){
    let sent=0,bytes=0,rtt=null;
    stats.forEach(x=>{if(x.type==='outbound-rtp'&&x.kind==='audio'){sent+=Number(x.packetsSent)||0;bytes+=Number(x.bytesSent)||0}if(x.type==='remote-inbound-rtp'&&x.kind==='audio'&&Number.isFinite(x.roundTripTime))rtt=Math.round(x.roundTripTime*1000)});
    if(Number.isSafeInteger(sent)&&Number.isSafeInteger(bytes))onReceipt?.({type:'uplink-rtp',reason:`pk=${sent};by=${bytes};rtt=${rtt??'na'}`});
   }
  }catch{}finally{busy=false}
 },1000);timer.unref?.();
 return {...media,close:async(...args)=>{stopped=true;clearInterval(timer);return media.close(...args)}};
}
