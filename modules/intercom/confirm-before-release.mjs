/** The caller owns teardown. Only voluntary closes with a still-current admission
 * can finish. Never retry recording after authority ends. */
import {finishOptedRecording} from './recording-finalize.mjs';
export async function confirmBeforeRelease({taps,queue,active,signal,commit,deadlineMs=800}){
 const started=performance.now(),valid=()=>!signal?.aborted&&active()===true;
 const handoff=await finishOptedRecording({taps,queue,active,signal,deadlineMs});
 const left=deadlineMs-(performance.now()-started);
 if(!handoff.handedOff||!valid()||left<=0)return {committed:false,reason:'not-handed-off',handoff};
 let timer,check;
 try{
  const cancelled=new Promise(resolve=>{
   const fail=()=>resolve({committed:false,reason:'authority-lost-or-timeout'});
   timer=setTimeout(fail,left);check=setInterval(()=>{if(!valid())fail()},10)
  });
  const result=await Promise.race([cancelled,commit(handoff.queue.sentRequests)]);
  if(!valid()||!result?.committed)return {committed:false,reason:result?.reason||'unconfirmed',handoff};
  return {committed:true,handoff,receipt:result}
 }catch{return {committed:false,reason:'receipt-unavailable',handoff}}
 finally{clearTimeout(timer);clearInterval(check)}
}

