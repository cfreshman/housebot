/** Isolated proposal for the existing local recorder pipe. No audio samples or
 * per-packet logs retained. Frames are counted only after successful append.
 * One request per orderly close. Never extends a call's authority. */
import {createHash,randomUUID} from 'node:crypto';
export function recordingBarrier(){
 const ledgers=new WeakMap(),pending=new Map();
 function state(call){
  let journal=ledgers.get(call);
  if(!journal){journal={hash:createHash('sha256'),batches:0,frames:0,gaps:0,overlaps:0,ends:new Map(),sealed:false};ledgers.set(call,journal)}
  return journal
 }
 function mark(call,h){
  const j=state(call);if(j.sealed)return false;
  // Same ordered stream and session, per-participant clocks. No raw media.
  const tuple=[h.sessionId,h.epoch,h.destinationId,h.participantId,h.trackSid,h.graphRevision];
  const lane=JSON.stringify(tuple),last=j.ends.get(lane);
  if(last!==undefined){j.gaps+=Math.max(0,h.startFrame-last);j.overlaps+=Math.max(0,last-h.startFrame)}
  j.ends.set(lane,Math.max(last??0,h.startFrame+h.frames));
  j.hash.update(JSON.stringify([...tuple,h.startFrame,h.frames])+'\n');
  j.frames+=h.frames;j.batches++;return true
 }
 function summary(call){
  const j=state(call);
  return {batches:j.batches,frames:j.frames,missingSourceFrames:j.gaps,overlapFrames:j.overlaps,stamp:j.hash.copy().digest('hex')}
 }
 function same(binding,m){return !!binding&&m.sessionId===binding.sessionId&&m.epoch===binding.epoch}
 function receive(call,binding,msg,authorized){
  const valid=!!call&&authorized===true&&same(binding,msg);
  let committed=false,observed;
  if(valid){
   observed=summary(call);
   committed=observed.batches>0&&observed.batches===msg.batches&&observed.frames===msg.frames&&observed.stamp===msg.stamp&&!observed.overlapFrames;
   if(committed)state(call).sealed=true
  }
  return {type:'recording-committed',id:msg.id,sessionId:msg.sessionId,epoch:msg.epoch,committed,
   ...(observed?{batches:observed.batches,frames:observed.frames,missingSourceFrames:observed.missingSourceFrames}:{})}
 }
 function confirm(call,expected,send,active,timeout=700){
  const j=state(call);
  if(j.sealed||!active()||expected!==j.batches||!expected)return Promise.resolve({committed:false,reason:'sender-incomplete'});
  j.sealed=true;
  const id=randomUUID(),{sessionId,epoch}=call.grant,descriptor=summary(call);
  return new Promise(resolve=>{
   const finish=result=>{clearTimeout(timer);pending.delete(id);resolve(result)};
   const timer=setTimeout(()=>finish({committed:false,reason:'receipt-timeout'}),timeout);
   pending.set(id,{call,valid:active,finish,sessionId,epoch,descriptor});
   if(!send({type:'recording-barrier',id,sessionId,epoch,...descriptor}))finish({committed:false,reason:'pipe-unavailable'})
  })
 }
 function accept(call,msg){
  const p=pending.get(msg.id);if(!p)return;
  if(p.call!==call||!p.valid()||!same(p,msg))return p.finish({committed:false,reason:'authority-changed'});
  const committed=msg.committed===true&&p.descriptor.batches===msg.batches&&p.descriptor.frames===msg.frames;
  p.finish({committed,reason:committed?'recorder-accepted':'unconfirmed',batches:msg.batches,frames:msg.frames,missingSourceFrames:msg.missingSourceFrames})
 }
 function cancel(call){for(const p of pending.values())if(p.call===call)p.finish({committed:false,reason:'call-ended'})}
 return {mark,receive,accept,cancel,confirm,sealed:c=>state(c).sealed}
}
