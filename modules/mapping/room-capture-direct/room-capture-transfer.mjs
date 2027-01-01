// One durable queue for original encoder bytes and their contemporaneous telemetry.
const te=new TextEncoder(), block=16384, packetLimit=block*64
const hex=b=>Array.from(new Uint8Array(b),x=>x.toString(16).padStart(2,'0')).join('')
const digest=async b=>hex(await crypto.subtle.digest('SHA-256',b))
const dbp=()=>new Promise((ok,no)=>{
 const r=indexedDB.open('housebot.room-capture.v1',1)
 r.onupgradeneeded=()=>{for(const n of ['sessions','packets'])r.result.createObjectStore(n)}
 r.onsuccess=()=>ok(r.result);r.onerror=()=>no(r.error)
})
const tx=(db,mode,run)=>new Promise((ok,no)=>{
 const t=db.transaction(['sessions','packets'],mode)
 const q=run(t.objectStore('sessions'),t.objectStore('packets'))
 t.oncomplete=()=>ok(q?.result);t.onabort=()=>no(t.error||Error('Local queue interrupted'))
})
function mergeSession(store,id,fields){
 const read=store.get(id)
 read.onsuccess=()=>{if(!read.result)store.transaction.abort();else store.put({...read.result,...fields},id)}
}
export async function roomLink({newClient,identity,notify,clock}){
 const scope=await digest(te.encode(identity)),db=await dbp()
 let current=null,sendJob=null,saveJob=Promise.resolve(),timer=null,closed=false,network='',lastClock=-Infinity
 let peer=null,retryPeer=0,transport='relay',bytesPerSecond=0,metricT=0,metricB=0,directDiagnostic=null
 function detach(){const old=peer;peer=null;old?.close();transport='relay'}
 async function connect(){
   if(peer?.active||closed||performance.now()<retryPeer)return
   detach();retryPeer=performance.now()+60000
   try{
     const {connectPeer}=await import('./room-capture-peer.mjs')
     // Reuse the existing ordinary transfer control lane for direct signaling.
     const channel=await connectPeer((action,extra)=>call(action,extra,0),d=>{directDiagnostic=d;state()})
     if(closed){channel.close();return}
     peer=channel;transport='direct';metricT=performance.now();metricB=current.confirmed;state()
   }catch{detach();state()}
 }
 const lanes=[];let healthy=[0,1,2,3],pending=null,progress=0,fragments=0
 const list=async()=>(await tx(db,'readonly',s=>s.getAll())).filter(x=>x.scope===scope)
 const call=async(action,input={},i=0,id=current.id)=>{
   const c=lanes[i]??=newClient()
   const t0=performance.now(),w0=Date.now()
   const r=await c.request('room.capture',{id,action,...input})
   const t3=performance.now(),w3=Date.now()
   if(action==='clock'||t3-lastClock>1800){
     clock({t0,w0,boxIn:r.boxIn,boxOut:r.boxOut,boxElapsed:r.boxElapsed,t3,w3,
       boxMinusPhoneMs:[r.boxOut-w3,r.boxIn-w0]})
     lastClock=t3
   }
   return r
 }
 const reset=()=>{detach();for(const c of lanes.splice(0))c?.close()}
 const state=()=>notify(current&&{...current,network,progress,fragments,transport,bytesPerSecond,directDiagnostic})
 const put=async()=>{await tx(db,'readwrite',s=>s.put(current,current.id))}
 const enqueue=(obj,blob=new Blob())=>{
   saveJob=saveJob.then(async()=>{
     let offset=0,split=0
     do{
       const seq=current.next
       const header=te.encode(JSON.stringify({...obj,events:split?[]:obj.events,seq,id:current.id,split,blobOffset:offset,blobBytes:blob.size}))
       if(header.length+4>=packetLimit)throw Error('Oversize event block')
       const length=new Uint8Array(4);new DataView(length.buffer).setUint32(0,header.length)
       const chunk=blob.slice(offset,offset+packetLimit-4-header.length)
       const bytes=await new Blob([length,header,chunk]).arrayBuffer(),hash=await digest(bytes)
       const s={...current,next:seq+1,bytes:current.bytes+chunk.size,last:hash}
       await tx(db,'readwrite',(sessions,packets)=>{
         packets.add({seq,hash,bytes},[s.id,seq]);mergeSession(sessions,s.id,{next:s.next,bytes:s.bytes,last:s.last})
       })
       current.next=s.next;current.bytes=s.bytes;current.last=hash
       offset+=chunk.size;split++;state();pump()
     }while(offset<blob.size)
   })
   return saveJob
 }
 async function send(packet){
   const {seq,hash,bytes}=packet,size=bytes.byteLength,n=Math.ceil(size/block)
   // One failed socket must not strand a packet while the others keep succeeding.
   if(pending?.hash!==hash)pending={hash,acked:new Set()}
   const acked=pending.acked;fragments=n
   const sendOne=async (i,k)=>{
     const a=new Uint8Array(bytes,k*block,Math.min(size-k*block,block))
     const data=btoa(String.fromCharCode(...a))
     let timer
     try{
       const deadline=new Promise((_,no)=>{timer=setTimeout(()=>no(Error('Piece timeout')),12000)})
       const r=await Promise.race([call('piece',{seq,hash,part:k,data,size},i),deadline])
       if(!r.committed&&r.piece!==k)throw Error('Wrong acknowledgement')
       acked.add(k);progress=acked.size;network='';if(!closed)state()
     }finally{clearTimeout(timer)}
   }
   while(!closed&&acked.size<n){
     const todo=Array.from({length:n},(_,i)=>i).filter(i=>!acked.has(i))
     let next=0
     await Promise.all(healthy.slice(0,todo.length).map(async i=>{
       while(next<todo.length&&!closed){
         const k=todo[next++]
         try{await sendOne(i,k)}
         catch{lanes[i]?.close();lanes[i]=null;healthy=healthy.filter(x=>x!==i);return}
       }
     }))
     if(healthy.length===0){healthy=[0];throw Error('Reconnect')}
   }
   if(closed)throw Error('Disconnected')
   let response
   try{response=await call('commit',{seq,hash,size},healthy[0])}catch(e){pending=null;progress=fragments=0;throw e}
   progress=fragments=0;pending=null
   return response
 }
 async function drain(){
   const s=current
   let ack=await call('begin',{mime:s.mime})
   if(ack.id!==s.id||ack.next<s.sent||ack.next>s.next)throw Error('Position unavailable')
   while(s.sent<s.next){
     const seq=s.sent
     const packet=await tx(db,'readonly',(_,p)=>p.get([s.id,seq]))
     if(!packet)throw Error('Missing local chunk')
     if(ack.next===seq){
       await connect()
       if(closed)return
       if(peer?.active){
         try{ack=await peer.send(packet)}
         catch{
           directDiagnostic={state:'direct-failed',stage:'packet-confirmation'};detach();retryPeer=performance.now()+30000
           if(closed)return
           ack=await call('begin',{mime:s.mime})
           if(ack.next===seq)ack=await send(packet)
         }
       }else{transport='relay';ack=await send(packet)}
     }
     else{pending=null;progress=fragments=0}
     if(ack.next!==seq+1||ack.last!==packet.hash)throw Error('No receipt')
     await tx(db,'readwrite',(a,b)=>{mergeSession(a,s.id,{sent:ack.next,confirmed:ack.bytes});b.delete([s.id,seq])})
     s.sent=ack.next;s.confirmed=ack.bytes
     const now=performance.now()
     if(!metricT){metricT=now;metricB=s.confirmed}
     else if(now-metricT>=500){bytesPerSecond=Math.round(1000*(s.confirmed-metricB)/(now-metricT));metricT=now;metricB=s.confirmed}
     network='';state()
   }
   if(!s.done||!s.bytes)return
   ack=await call('finish',{last:s.last,next:s.next,bytes:s.bytes,interrupted:s.interrupted})
   if(ack.bytes!==s.bytes||!['saved','interrupted'].includes(ack.phase))throw Error('Pending verification')
   await tx(db,'readwrite',a=>a.delete(s.id))
   s.phase=ack.phase;network='';state();reset()
 }
 function pump(){
   if(sendJob||timer||closed||!current||current.phase)return
   sendJob=drain().catch(()=>{
     for(let i=0;i<4;i++){lanes[i]?.close();lanes[i]=null}network='retry';state()
     if(!closed)timer=setTimeout(()=>{timer=null;pump()},2100)
   }).finally(()=>{sendJob=null;if(!timer&&current&&!current.phase&&(current.sent<current.next||current.done&&current.bytes))pump()})
 }
 return {
  async inventory(){return call('inventory',{},0,crypto.randomUUID())},
  async signal(action,input){return call(action,input,4)},
  async ready(){
    const r=await call('clock',{},0,crypto.randomUUID())
    if(r.version!==1)throw Error('Unavailable')
    return (await list()).sort((a,b)=>a.created-b.created)
  },
  async recover(item){
    if(!item||item.scope!==scope)throw Error('Invalid queue')
    current=item
    if(!item.bytes)return false
    if(!item.done){item.done=true;item.interrupted=true;await put()}
    state();pump();return true
  },
  async start(id,mime){current={id,mime,scope,next:0,sent:0,bytes:0,confirmed:0,created:Date.now()};await put();return call('clock')},
  enqueue,
  async stop(interrupted){await saveJob;current.done=true;current.interrupted=!!interrupted;await tx(db,'readwrite',s=>mergeSession(s,current.id,{done:true,interrupted:current.interrupted}));state();pump()},
  close(){closed=true;clearTimeout(timer);reset();db.close()}
 }
}
