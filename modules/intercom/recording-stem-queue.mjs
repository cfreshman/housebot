/** Existing accepted recording lane; bounded and independent of live speaker transport.
 * No recognition, new capture, storage or consent changes. */
export function createRecordingStemQueue({allowed,send,clock=Date.now,wait=ms=>new Promise(r=>setTimeout(r,ms)),maxFrames=12,maxAgeMs=800,onStatus=()=>{}}){
 const lanes=new Map();let closed=false,finishing=false,done,resolveDone,lastReport=0;const counts={offered:0,sent:0,sentRequests:0,denied:0,stale:0,overflow:0,backpressure:0,transport:0};
 function report(force=false){const now=clock();if(force||now-lastReport>=1000){lastReport=now;onStatus({...counts,queued:[...lanes.values()].reduce((n,x)=>n+x.queue.length,0)})}}
 const valid=r=>!closed&&allowed(r.participantId,r)===true;
 function lane(r){const k=JSON.stringify([r.sessionId,r.epoch,r.participantId,r.trackSid,r.graphRevision]);let x=lanes.get(k);if(!x){x={queue:[],busy:false};lanes.set(k,x)}return [k,x]}
 function settle(){
  if(!finishing||lanes.size||!resolveDone)return;
  const resolve=resolveDone;resolveDone=null;
  resolve({...counts,handedOff:!closed&&counts.sent===counts.offered&&!counts.overflow&&!counts.denied&&!counts.stale});
 }
 async function drain(k,x){
  if(x.busy)return;x.busy=true;
  try{
   while(x.queue.length&&!closed){
    const r=x.queue[0],age=clock()-r.sourceCreatedUtcMs;
    if(!valid(r)){counts.denied++;x.queue.shift();continue}
    if(!Number.isFinite(age)||age< -20||age>maxAgeMs){counts.stale++;x.queue.shift();continue}
    const next=x.queue[1],nextAge=next?clock()-next.sourceCreatedUtcMs:Infinity;
    let batch=r,n=1;
    if(next&&valid(next)&&nextAge>=-20&&nextAge<=maxAgeMs&&r.startFrame+r.frames===next.startFrame&&r.frames+next.frames<=2048){
     const bytes=new Uint8Array(r.pcm.byteLength+next.pcm.byteLength);bytes.set(new Uint8Array(r.pcm));bytes.set(new Uint8Array(next.pcm),r.pcm.byteLength);
     batch={...r,frames:r.frames+next.frames,pcm:bytes.buffer};n=2;
    }
    let result;
    try{result=await send(batch)}catch{counts.transport+=n;await wait(20);report();continue}
    if(result?.accepted===true||result===true){counts.sent+=n;counts.sentRequests++;x.queue.splice(0,n)}
    else{counts.backpressure++;await wait(20)}
    report();
   }
  }finally{x.busy=false;if(!x.queue.length||closed)lanes.delete(k);settle();report()}
 }
 return {
  offer(r){
   if(finishing||!r||!valid(r)||!(r.pcm instanceof ArrayBuffer)||!Number.isSafeInteger(r.frames)||r.frames<1||r.frames>2048||r.pcm.byteLength!==r.frames*8||!Number.isFinite(r.sourceCreatedUtcMs)){counts.denied++;return false}
   counts.offered++;const [k,x]=lane(r);if(x.queue.length>=maxFrames){counts.overflow++;report();return false}
   x.queue.push(r);void drain(k,x);report();return true
  },
  finish(){
   if(!done){finishing=true;done=new Promise(resolve=>{resolveDone=resolve});settle()}
   return done
  },
  close(){closed=true;for(const x of lanes.values()){counts.denied+=x.queue.length;x.queue.length=0}lanes.clear();settle();report(true)},
  status(){return {...counts,queued:[...lanes.values()].reduce((n,x)=>n+x.queue.length,0)}}
 }
}

