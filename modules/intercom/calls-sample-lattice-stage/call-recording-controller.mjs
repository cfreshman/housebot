// Existing accepted call graph only. Never opens a microphone, a LiveKit
// participant or an archive. Timestamps are receipt-calibrated sample clocks.
export function createCallRecordingController({library,clock=Date.now,freshMs=5000}){
 let rows=[],last=0,host=null,closed=false;const begun=new Map(),lattices=new Map();
 const exact=(r,a)=>r.id===a.callId&&r.sessionId===a.sessionId&&r.epoch===a.epoch;
 const clearClocks=()=>lattices.clear();
 function finish(a,reason,at=clock()){const r=begun.get(a?.callId);if(!r||!exact(r,a))return;begun.delete(a.callId);library.finish(a,reason,at);clearClocks()}
 const accepted=()=>rows.filter(r=>r.state==='accepted');
 function current(a){if(closed||!host||host.phase!=='connected'||host.sessionId!==a.sessionId||host.epoch!==a.epoch||clock()-last>freshMs)return null;const all=accepted();if(all.length!==1||!exact(all[0],a)||!begun.has(a.callId))return null;return all[0]}
 function observe(next,requestedAt=clock()){
  if(!Array.isArray(next)||!Number.isFinite(requestedAt)||requestedAt<last)return;
  const oldMembers=accepted().map(r=>r.id).sort().join('|');rows=next;last=requestedAt;if(accepted().map(r=>r.id).sort().join('|')!==oldMembers)clearClocks();
  for(const [callId,r]of begun){const n=next.find(x=>exact(x,{callId,sessionId:r.sessionId,epoch:r.epoch}));if(n?.state!=='accepted')finish({callId,sessionId:r.sessionId,epoch:r.epoch},n?.state||'authority-lost',Number.isSafeInteger(n?.endedAt)?n.endedAt:clock())}
  if(host?.phase==='connected')connected(host);
 }
 function connected(a){
  if(closed||!a||a.phase!=='connected')return;host={...a};for(const r of accepted()){
   if(r.sessionId!==a.sessionId||r.epoch!==a.epoch||!Number.isSafeInteger(r.acceptedAt))continue;
   if(begun.has(r.id)){library.state?.({callId:r.id,sessionId:r.sessionId,epoch:r.epoch},true,clock());continue}
   const readyAt=Math.max(r.acceptedAt,clock());
   if(library.begin({...r,connectedAt:readyAt,recordingAudio:r.recordingAudio===true,recordingDisclosure:r.recordingDisclosure===true}))begun.set(r.id,{...r,connectedAt:readyAt});
  }
 }
 function state(a){if(!a)return;const old=host;host={...a};if(a.phase==='connected')connected(a);else if(old?.phase==='connected'){for(const [callId,r]of begun)if(r.sessionId===old.sessionId&&r.epoch===old.epoch)library.state?.({callId,sessionId:r.sessionId,epoch:r.epoch},false,clock());clearClocks()}}
 // First packet aligns the received sample lattice to local receipt time.
 // Subsequent frame indexes preserve true discontinuities instead of compressing
 // lost packets. Absolute cross-source alignment is approximate, not exposure time.
 const initialSample=(n,rate,r)=>Math.max(0,Math.round((clock()-r.connectedAt-n*1000/rate)*16));
 function roomLattice(gen,start,n,r){if(!Number.isSafeInteger(start)||start<0||!Number.isSafeInteger(n)||n<1)return null;let x=lattices.get('room');if(!x||x.gen!==gen||start<x.start){x={gen,start,base:initialSample(n,16000,r)};lattices.set('room',x)}return x.base+start-x.start}
 // Indexed resampling. Each output uses exactly one contiguous triplet of 48k
 // mono source frames; retain trailing 1/2 frames across ordinary packets.
 // Where a genuine source-index gap breaks a triplet, omit that output and
 // align the next complete triplet to the original source sample lattice.
 function guestLattice(key,m,bytes,r){
  let start=m.startFrame;if(!Number.isSafeInteger(start)||start<0||!Number.isSafeInteger(m.frames)||m.frames<1)return null;
  const b=Buffer.from(bytes),mono=new Float64Array(m.frames);
  for(let i=0;i<m.frames;i++){const l=b.readFloatLE(i*8),rr=b.readFloatLE(i*8+4);if(!Number.isFinite(l)||!Number.isFinite(rr))return null;mono[i]=(l+rr)/2}
  let x=lattices.get('guest');if(!x||x.key!==key){x={key,origin:start,base:initialSample(m.frames,48000,r),next:start,carry:[],carryStart:start};lattices.set('guest',x)}
  let from=0;
  if(start<x.next){from=x.next-start;if(from>=m.frames)return null;start=x.next}
  if(start>x.next){x.carry=[];const skip=(3-((start-x.origin)%3))%3;from+=skip;start+=skip}
  // A short packet can end before the next aligned group. Keep expected
  // source end, and skip the remaining alignment on the subsequent packet.
  const sourceEnd=m.startFrame+m.frames;
  if(from>=m.frames){x.next=sourceEnd;x.carry=[];x.carryStart=start;return null}
  if(!x.carry.length){const skip=(3-((start-x.origin)%3))%3;from+=skip;start+=skip;if(from>=m.frames){x.next=sourceEnd;x.carryStart=start;return null}x.carryStart=start}
  const first=x.carryStart;
  const values=x.carry.concat(Array.from(mono.subarray(from))),n=Math.floor(values.length/3),pcm=Buffer.alloc(n*2);
  for(let i=0;i<n;i++){const value=(values[i*3]+values[i*3+1]+values[i*3+2])/3;pcm.writeInt16LE(Math.round(Math.max(-1,Math.min(1,value))*32767),i*2)}
  x.carry=values.slice(n*3);x.carryStart=first+n*3;x.next=sourceEnd;
  return n?{startSample:x.base+(first-x.origin)/3,pcm}:null;
 }
 function uplink(a,f){
  const r=current(a),m=f?.meta,pcm=f?.pcm;if(!r||r.recordingAudio!==true||r.recordingDisclosure!==true||m?.microphonePublished!==true||m?.sampleRate!==16000||m?.channels!==1||!(pcm instanceof Uint8Array)||pcm.byteLength!==2560||m.sessionId!==a.sessionId||m.epoch!==a.epoch||m.micGeneration!==a.micGeneration)return false;
  const startSample=roomLattice(a.micGeneration,m.frameStart,1280,begun.get(a.callId));if(startSample===null)return false;
  return library.append(a,'room',{startSample,pcm});
 }
 function downlink(a,m,bytes){
  const r=current(a);if(!r||r.recordingAudio!==true||r.recordingDisclosure!==true||typeof r.participantId!=='string'||m?.sessionId!==a.sessionId||m.epoch!==a.epoch||m.sourceClass!=='intercom'||m.format!=='f32le-interleaved'||m.rate!==48000||m.channels!==2||!Array.isArray(m.tracks)||m.tracks.length!==1||m.participantId!==r.participantId||m.tracks[0].participantId!==r.participantId||m.trackSid!==m.tracks[0].trackSid||!Number.isSafeInteger(m.frames)||m.frames<1||m.frames>2048||!(bytes instanceof Uint8Array)||bytes.length!==m.frames*8){lattices.delete('guest-topology');lattices.delete('guest');return false}
  // One existing decoded remote stem only. Never record a mixed guest graph.
  // Drop the first block after a graph/track change (a worklet buffer could
  // contain the previous topology). This is visible as missing timeline audio.
  const key=String(m.graphRevision)+':'+m.trackSid;const prev=lattices.get('guest-topology');if(prev!==key){lattices.set('guest-topology',key);lattices.delete('guest');return false}
  const part=guestLattice(key,m,bytes,begun.get(a.callId));if(!part)return false;
  return library.append(a,'guest',part);
 }
 return {observe,state,uplink,downlink,end(a,reason='host-ended'){for(const [callId,r]of begun)if(r.sessionId===a?.sessionId&&r.epoch===a?.epoch)library.state?.({callId,sessionId:r.sessionId,epoch:r.epoch},false,clock());host=null;clearClocks();const r=rows.find(x=>exact(x,a));if(r?.state!=='accepted'||reason==='authority-terminal'||reason==='session-changed')finish(a,reason)},close(){closed=true;for(const [callId,r]of begun)finish({callId,sessionId:r.sessionId,epoch:r.epoch},'interrupted');library.close()}};
}





