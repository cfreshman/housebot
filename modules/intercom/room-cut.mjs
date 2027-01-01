// Trusted owner process only. Pending PCM is the same array sent to the
// resident. The resident returns indices only, never samples or authority.
import {randomUUID} from 'node:crypto';
export function roomCut({current,store,finalRoom,send,receipt=()=>{},clock=Date.now,authorityFreshMs=5000}){
 const pending=new Map();let request=null,sealed=false,last=null,gap=false;
 function finish(ok,reason){
  const q=request;request=null;sealed=true;pending.clear();
  if(q){clearTimeout(q.timer);q.resolve({committed:ok,reason});receipt(ok?'room-committed':'room-incomplete',{roomReason:reason})}
 }
 function reset(){
  if(request)finish(false,'admission-changed');
  pending.clear();last=null;sealed=false;gap=false;
 }
 function offer(a,f){
  if(sealed||request||current()!==a)return null;
  const m=f.meta;
  if(!Number.isSafeInteger(m.frameStart)||m.frameStart<0||!Number.isSafeInteger(m.frameStart+1280)||
     m.microphonePublished!==true||m.channels!==1||m.sampleRate!==16000||!Number.isFinite(m.frameEndMs)||
     !['sessionId','epoch','micId','micGeneration','policy'].every(k=>a[k]===m[k])||
     !(f.pcm instanceof Uint8Array)||f.pcm.byteLength!==2560)return null;
  // No longer than the host authority lifetime. Missing returns are
  // incomplete, never inferred as a valid completed packet.
  for(const [id,p]of pending)if(clock()-p.at>p.freshMs){pending.delete(id);gap=true}
  const id=randomUUID();pending.set(id,{a,f,at:clock(),freshMs:authorityFreshMs});return id
 }

 function decline(id){if(id&&pending.delete(id))gap=true}
 function accept(msg){
  const a=current(),terminal=!!msg?.id;
  if(sealed||!a||!Array.isArray(msg?.ends)||terminal&&(!request||request.id!==msg.id||request.a!==a||!request.active()))return false;
  const parts=[];let cursor=last;
  for(const [i,x] of msg.ends.entries()){
   const p=pending.get(x?.id),m=p?.f?.meta,end=x?.endFrameExclusive;
   if(!p||p.a!==a||clock()-p.at>authorityFreshMs||!Number.isSafeInteger(end)||end<=m.frameStart||end>m.frameStart+1280||
     cursor!==null&&m.frameStart<cursor||end!==m.frameStart+1280&&(!terminal||i!==msg.ends.length-1))return false;
   cursor=end;parts.push([p,x.id,end])
  }
  for(const [p,id,end]of parts){
   pending.delete(id);
   const n=end-p.f.meta.frameStart;
   if(last!==null&&p.f.meta.frameStart!==last)gap=true;
   if(current()!==a||request&&!request.active()){reset();return false}
   let ok=false;
   try{
    ok=n===1280?store(a,{...p.f,roomReceivedAt:p.at}):finalRoom(a,{roomReceivedAt:p.at,meta:{...p.f.meta,frameEndMs:p.f.meta.frameEndMs-(1280-n)/16},pcm:p.f.pcm.subarray(0,n*2)},end)
   }catch{}
   if(ok!==true)gap=true;
   last=end
  }
  if(terminal)finish(!gap&&last!==null,gap?'storage-or-source-gap':last===null?'no-rendered-samples':'stored');
  return true
 }
 function end(callId,active=()=>true,deadlineMs=800){
  const a=current();
  if(!a||a.callId!==callId||!active()||sealed)return Promise.resolve({committed:false,reason:'no-current-room'});
  if(request)return request.result;
  const id=randomUUID();let resolve;
  const result=new Promise(r=>resolve=r);
  request={a,id,active,result,resolve,timer:setTimeout(()=>finish(false,'timeout'),deadlineMs)};
  if(!send({type:'room-end',sessionId:a.sessionId,epoch:a.epoch,id}))finish(false,'unavailable');
  return result;
 }
 return {offer,decline,accept,end,reset}
}



