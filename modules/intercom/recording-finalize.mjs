/** Orderly close for the opted, per-participant recording taps only.
 * No microphone, speaker, transport, or permission changes.
 * Use only before voluntary teardown while the original authority is valid.
 * Revocation, loss of authority or mute still stops immediately.
 */
export function recordingTap({port,allowed,offer}){
 let stopped=false,finishPromise,complete,expected=0,ok=true;
 function abort(){
  if(stopped)return;
  stopped=true;port.onmessage=null;
  try{port.postMessage({type:'stop'})}finally{complete?.(false)}
 }
 port.onmessage=({data})=>{
  if(stopped)return;
  if(!allowed()){abort();return}
  if(data?.type==='recording-finished'){
   if(!finishPromise){abort();return}
   stopped=true;port.onmessage=null;
   complete(ok&&data.nextSequence===expected);return;
  }
  if(!data?.pcm||!Number.isSafeInteger(data.sequence)||data.sequence<expected){ok=false;return}
  if(data.sequence!==expected)ok=false;
  expected=data.sequence+1;
  try{if(offer(data)!==true)ok=false}catch{ok=false}
 };
 return {
  finish(){
   if(finishPromise)return finishPromise;
   if(stopped||!allowed()){abort();return Promise.resolve(false)}
   finishPromise=new Promise(resolve=>{complete=resolve});
   try{port.postMessage({type:'finish-recording'})}catch{abort()}
   return finishPromise;
  },
  abort
 };
}
export async function finishOptedRecording({taps,queue,active,signal,deadlineMs=800}){
 let ended=false,timer,check,notify;
 const cancelled=new Promise(resolve=>{notify=resolve});
 function abort(){
  if(ended)return;
  ended=true;
  for(const tap of taps)tap.abort();
  queue.close();notify({handedOff:false,reason:'cancelled-or-expired'});
 }
 if(!active()||signal?.aborted){abort();return cancelled}
 const allowed=()=>!ended&&!signal?.aborted&&active()===true;
 signal?.addEventListener('abort',abort,{once:true});
 timer=setTimeout(abort,deadlineMs);
 check=setInterval(()=>{if(!allowed())abort()},10);
 try{
  const drain=async()=>{
   const sent=await Promise.all(taps.map(t=>t.finish()));
   if(!allowed())return abort();
   // Do not wait for unrelated sessions. This queue belongs to the ending call.
   const result=await queue.finish();
   if(!allowed())return abort();
   const handedOff=sent.every(Boolean)&&result.handedOff;
   return {handedOff,reason:handedOff?'accepted-by-transport':'incomplete',queue:result};
  };
  return await Promise.race([cancelled,drain()])??await cancelled;
 }finally{
  clearTimeout(timer);clearInterval(check);signal?.removeEventListener('abort',abort);
 }
}
