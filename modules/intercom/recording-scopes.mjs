/** One receipt boundary per accepted remote tap. A departure must not seal
 * another guest's recording or a replacement publication on reconnect. */
import {recordingBarrier} from './recording-barrier.mjs';
export function recordingScopes(){
 const journal=recordingBarrier(),calls=new WeakMap();
 const key=m=>JSON.stringify([m.participantId,m.trackSid,m.graphRevision]);
 function bind(c,h,create=false){
  if(!c||!h||!h.participantId||!h.trackSid||!Number.isSafeInteger(h.graphRevision))return null;
  if(!calls.has(c)){if(!create)return null;calls.set(c,new Map())}
  const lanes=calls.get(c),id=key(h);
  if(create&&!lanes.has(id))lanes.set(id,{grant:c.grant||c.admission,last:h});
  return lanes.get(id)
 }
 const tag=h=>({participantId:h.participantId,trackSid:h.trackSid,graphRevision:h.graphRevision});
 return {
  mark(c,h){return journal.mark(bind(c,h,true),h)},
  sealed(c,h){const lane=bind(c,h);return lane&&journal.sealed(lane)},
  accept(c,msg){journal.accept(bind(c,msg),msg)},
  cancel(c){for(const lane of calls.get(c)?.values()||[])journal.cancel(lane);calls.delete(c)},
  confirm(c,msg,send,active){
   const lane=bind(c,msg);if(!lane||!active())return Promise.resolve({committed:false,reason:'not-current'});
   return journal.confirm(lane,msg.batches,m=>send({...m,...tag(msg)}),active)
  },
  receive(c,msg,active){
   const lane=bind(c,msg);
   const ack=journal.receive(lane,c?.admission,msg,!!(lane&&active(lane.last)));
   if(ack.committed)lane.ack=ack;
   return {...ack,...tag(msg)}
  },
  confirmed(c,expected){
   const acks=[...(calls.get(c)?.values()||[])];
   return expected.length>0&&expected.every(id=>acks.some(x=>x.last.participantId===id&&x.ack?.committed))&&acks.every(x=>x.ack?.committed)
  }
 }
}
