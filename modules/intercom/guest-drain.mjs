/** Browser-side recording only. End the detached track's own queue. No
 * wait on a refused admission. A reconnect gets a new tap generation. */
import {recordingTap} from './recording-finalize.mjs';
import {confirmBeforeRelease} from './confirm-before-release.mjs';
import {createRecordingStemQueue} from './recording-stem-queue.mjs';
export function createGuestDrain({req,active,report=()=>{}}){
 const entries=new Set(),pending=new Set(),completed=[];
 let closed=false,ending=null,closingAll=false;
 function bind({port,binding,eligible,detach,onPacket=()=>{}}){
  if(closed||ending||!eligible())throw Error('Recording unavailable');
  const valid=()=>!closed&&active(binding)&&eligible();
  const stop=new AbortController();
  // One queue entry per 1,024-frame, 48 kHz worklet block. Match the
  // existing 800 ms freshness window instead of dropping at 256 ms.
  const maxAgeMs=800,maxFrames=Math.ceil(maxAgeMs*48/1024);
  const queue=createRecordingStemQueue({allowed:valid,maxAgeMs,maxFrames,send:async packet=>{
   const {pcm,...meta}=packet;
   return req('recording-stem',{meta,pcm:btoa(String.fromCharCode(...new Uint8Array(pcm)))},500)
  }});
  const tap=recordingTap({port,allowed:valid,offer:b=>{onPacket();return queue.offer({...b,...binding,sourceCreatedUtcMs:Date.now()})}});
  let done=null,released=false;
  function dispose(){
   if(released)return;released=true;entries.delete(entry);
   tap.abort();queue.close();detach();
  }
  function abort(){stop.abort();dispose()}
  function finish(){
   if(done)return done;
   if(released||!valid()){abort();return Promise.resolve({committed:false,reason:'inactive'})}
   // Stop the worklet now. The already captured partial block and the queue
   // remain eligible only under this same current grant.
   const signal=type=>{if(!closingAll&&valid())void req('receipt',{type,trackSid:binding.trackSid,participantId:binding.participantId,reason:String(binding.graphRevision)},500).catch(()=>{})};
   signal('recording-tap-ending');
   done=confirmBeforeRelease({taps:[tap],queue,active:valid,signal:stop.signal,
    commit:batches=>req('recording-barrier',{sessionId:binding.sessionId,epoch:binding.epoch,participantId:binding.participantId,trackSid:binding.trackSid,graphRevision:binding.graphRevision,batches},760)
   }).catch(()=>({committed:false,reason:'failed'})).then(r=>{
    const result={committed:r.committed===true,reason:r.receipt?.reason||r.reason,missingSourceFrames:r.receipt?.missingSourceFrames??null};
    if(!result.committed)signal('recording-tap-incomplete');
    completed.push(result);report({...result,status:queue.status()});return result
   }).finally(()=>{pending.delete(done);dispose()});
   pending.add(done);return done
  }
  const entry={finish,abort,allowed:valid};entries.add(entry);
  return entry
 }
 async function finishAll(){
  if(ending)return ending;
  closingAll=true;ending=(async()=>{
   const list=[...entries];for(const e of list)e.finish();
   await Promise.all([...pending]);
   return {committed:!closed&&completed.length>0&&completed.every(x=>x.committed)}
  })();return ending
 }
 return {bind,finishAll,accepting:()=>!closed&&!ending,close(){closed=true;for(const e of [...entries])e.abort()},pending:()=>pending.size};
}

