// Existing accepted call graph only. Never opens a microphone, a LiveKit
// participant or an archive. Timestamps are receipt-calibrated sample clocks.
export function createCallRecordingController({library,clock=Date.now,freshMs=5000}){
 let rows=[],last=0,host=null,closed=false;const begun=new Map(),lattices=new Map();
 const exact=(r,a)=>r.id===a.callId&&r.sessionId===a.sessionId&&r.epoch===a.epoch;
 const admitted=(r,a)=>r.sessionId===a.sessionId&&r.epoch===a.epoch;
 const consent=r=>r?.recordingAudio===true&&r?.recordingDisclosure===true;
 const bind=(r,a)=>({...a,callId:r.id});
 const clearClocks=()=>lattices.clear();
 function finish(a,reason,at=clock()){const r=begun.get(a?.callId);if(!r||!exact(r,a))return;begun.delete(a.callId);library.finish(a,reason,at);for(const key of ['room:'+a.callId,'guest:'+a.callId,'guest-topology:'+a.callId])lattices.delete(key)}
 const accepted=()=>rows.filter(r=>r.state==='accepted');
 function current(a){if(closed||!host||host.phase!=='connected'||host.sessionId!==a.sessionId||host.epoch!==a.epoch||clock()-last>freshMs)return null;const all=accepted();return all.length&&all.every(r=>admitted(r,a))?all:null}
 function observe(next,requestedAt=clock()){
  if(!Array.isArray(next)||!Number.isFinite(requestedAt)||requestedAt<last)return;
  const old=accepted();rows=next;last=requestedAt;
  const currentRows=accepted(),sameEpoch=old[0]&&currentRows[0]&&admitted(old[0],currentRows[0]);
  if(!sameEpoch)clearClocks();
  for(const [callId,r]of begun){
   const n=next.find(x=>x.id===callId&&x.sessionId===r.sessionId);
   if(n?.state!=='accepted'){finish({callId,sessionId:r.sessionId,epoch:r.epoch},n?.state||'authority-lost',Number.isSafeInteger(n?.endedAt)?n.endedAt:clock());continue}
   if(n.epoch!==r.epoch){const from={callId,sessionId:r.sessionId,epoch:r.epoch};if(library.rebind(from,n.epoch,clock())){begun.set(callId,{...n,connectedAt:r.connectedAt});clearClocks()}else finish(from,'epoch-unavailable')}
  }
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
 const initialSample=(n,rate,r,at=clock())=>Math.max(0,Math.round((at-r.connectedAt-n*1000/rate)*16));
 function roomLattice(side,gen,start,n,r,receivedAt){if(!Number.isSafeInteger(start)||start<0||!Number.isSafeInteger(n)||n<1)return null;let x=lattices.get(side);if(!x||x.gen!==gen||start<x.start){x={gen,start,base:initialSample(n,16000,r,receivedAt)};lattices.set(side,x)}return x.base+start-x.start}
 // Indexed resampling. Each output uses exactly one contiguous triplet of 48k
 // mono source frames; retain trailing 1/2 frames across ordinary packets.
 // Where a genuine source-index gap breaks a triplet, omit that output and
 // align the next complete triplet to the original source sample lattice.
 function guestLattice(side,key,m,bytes,r){
  let start=m.startFrame;if(!Number.isSafeInteger(start)||start<0||!Number.isSafeInteger(m.frames)||m.frames<1)return null;
  const b=Buffer.from(bytes),mono=new Float64Array(m.frames);
  for(let i=0;i<m.frames;i++){const l=b.readFloatLE(i*8),rr=b.readFloatLE(i*8+4);if(!Number.isFinite(l)||!Number.isFinite(rr))return null;mono[i]=(l+rr)/2}
  let x=lattices.get(side);if(!x||x.key!==key){x={key,origin:start,base:initialSample(m.frames,48000,r),next:start,carry:[],carryStart:start};lattices.set(side,x)}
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
 // Only the local recorder's graceful end path can supply the exclusive
 // source sample boundary. A normal live packet keeps the existing contract.
 let roomEnd=null;
 function uplink(a,f){return appendRoom(a,f,null)}
 function finalRoom(a,f,endFrameExclusive){
  if(!Number.isSafeInteger(endFrameExclusive))return false;
  return appendRoom(a,f,endFrameExclusive)
 }
 function appendRoom(a,f,cut){
  const all=current(a),m=f?.meta,pcm=f?.pcm;
  if(!all||!all.every(consent)||m?.microphonePublished!==true||m.sampleRate!==16000||m.channels!==1||
     !(pcm instanceof Uint8Array)||m.sessionId!==a.sessionId||m.epoch!==a.epoch||m.micGeneration!==a.micGeneration)return false;
  if(roomEnd&&admitted(roomEnd,a))return false;
  const terminal=cut!==null,count=terminal?cut-m.frameStart:1280;
  if(!Number.isSafeInteger(m.frameStart)||m.frameStart<0||count<1||count>1280||pcm.byteLength!==count*2)return false;
  if(terminal&&(!a.micId||a.micId!==host.micId||m.micId!==host.micId||a.micGeneration!==host.micGeneration||
     a.policy!==host.policy||m.policy!==host.policy||!Number.isFinite(m.frameEndMs)))return false;
  // One resident uplink on the group timeline. If any guest has no recording
  // disclosure, room echo could contain their speech; omit this interval.
  const r=all.slice().sort((x,y)=>x.id.localeCompare(y.id))[0],b=bind(r,a);if(!begun.has(r.id))return false;
  // Owner-local stamp for the original full packet, before any render confirmation.
  // Authorization freshness always uses the current clock. Never read timing from the page.
  const at=f.roomReceivedAt;
  if(at!==undefined&&(!Number.isFinite(at)||at>clock()||clock()-at>freshMs||at<begun.get(r.id).connectedAt))return false;
  const startSample=roomLattice('room:'+r.id,a.micGeneration,m.frameStart,at===undefined?count:1280,begun.get(r.id),at);if(startSample===null)return false;
  const accepted=library.append(b,'room',{startSample,pcm});
  if(terminal&&accepted)roomEnd={sessionId:a.sessionId,epoch:a.epoch};
  return accepted;
 }
 function downlink(a,m,bytes){
  const all=current(a),r=all?.find(x=>x.participantId===m?.participantId);
  const side='guest:'+r?.id,topology='guest-topology:'+r?.id;
  if(!r||!begun.has(r.id)||!consent(r)||r.moderatedMuted===true||typeof r.participantId!=='string'||m?.sessionId!==a.sessionId||m.epoch!==a.epoch||m.sourceClass!=='intercom'||m.format!=='f32le-interleaved'||m.rate!==48000||m.channels!==2||!Array.isArray(m.tracks)||m.tracks.length!==1||m.participantId!==r.participantId||m.tracks[0].participantId!==r.participantId||m.trackSid!==m.tracks[0].trackSid||!Number.isSafeInteger(m.graphRevision)||m.graphRevision<0||!Number.isSafeInteger(m.frames)||m.frames<1||m.frames>2048||!(bytes instanceof Uint8Array)||bytes.length!==m.frames*8)return false;
  // Independent exact opted decoded stems for solo and group; playback source
  // deadlines/backpressure never control recording. No aggregate duplicates.
  if(m.sourceRole!=='accepted-remote-recording-stem')return false;
  const key=String(m.sourceRole??'reference')+':'+String(m.graphRevision)+':'+m.trackSid,prev=lattices.get(topology);
  if(prev?.key!==key){if(prev&&m.graphRevision<=prev.revision)return false;lattices.set(topology,{key,revision:m.graphRevision});lattices.delete(side)}
  const part=guestLattice(side,key,m,bytes,begun.get(r.id));if(!part)return false;
  return library.append(bind(r,a),'guest',part);
 }
 return {observe,state,uplink,finalRoom,downlink,end(a,reason='host-ended'){for(const [callId,r]of begun)if(r.sessionId===a?.sessionId&&r.epoch===a?.epoch)library.state?.({callId,sessionId:r.sessionId,epoch:r.epoch},false,clock());host=null;clearClocks();const r=rows.find(x=>x.id===a?.callId&&x.sessionId===a?.sessionId);if(r?.state!=='accepted')finish(a,reason)},close(){closed=true;for(const [callId,r]of begun)finish({callId,sessionId:r.sessionId,epoch:r.epoch},'interrupted');library.close()}};
}








