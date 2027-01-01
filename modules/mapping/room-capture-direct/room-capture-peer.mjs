export async function connectPeer(signal){
 if(typeof RTCPeerConnection!=='function')throw Error('No direct transport')
 const pc=new RTCPeerConnection({iceServers:[]})
 const dc=pc.createDataChannel('housebot.room.v1',{ordered:true})
 let live=true,renew=null,pending=null,lease
 const delay=ms=>new Promise(r=>setTimeout(r,ms))
 const close=()=>{
   if(!live)return
   live=false;clearInterval(renew)
   pending?.fail();pending=null;dc.close();pc.close()
 }
 const waitFor=async(test,ms)=>{
   const t=performance.now();while(live&&!test()&&performance.now()-t<ms)await delay(35)
   if(!live||!test())throw Error('Local connection unavailable')
 }
 dc.onclose=close;dc.onerror=close
 pc.onconnectionstatechange=()=>{if(['closed','failed'].includes(pc.connectionState))close()}
 dc.onmessage=e=>{
   try{const r=JSON.parse(e.data)
     if(!pending||r.next!==pending.seq+1||r.last!==pending.hash||!r.committed)throw Error()
     pending.done(r);pending=null
   }catch{close()}
 }
 try{
   await pc.setLocalDescription(await pc.createOffer())
   await waitFor(()=>pc.iceGatheringState==='complete',3200)
   const answer=await signal('direct-open',{sdp:pc.localDescription.sdp})
   if(typeof answer?.sdp!=='string'||!answer.lease)throw Error('No peer')
   lease=answer.lease
   await pc.setRemoteDescription({type:'answer',sdp:answer.sdp})
   await waitFor(()=>dc.readyState==='open',4500)
   renew=setInterval(async()=>{try{if(!(await signal('direct-heartbeat',{lease})).live)close()}catch{close()}},11000)
 }catch(e){close();throw e}
 async function send(packet){
   if(!live||pending)throw Error('No direct connection')
   const {bytes,seq,hash}=packet
   const chunk=Math.min(32768,pc.sctp?.maxMessageSize||16384)
   await waitFor(()=>dc.bufferedAmount<800000,6500)
   return new Promise((resolve,reject)=>{
     const timeout=setTimeout(close,11000)
     pending={seq,hash,fail(){clearTimeout(timeout);reject(Error('Packet not confirmed'))},done(value){clearTimeout(timeout);resolve(value)}}
     try{
       dc.send(JSON.stringify({size:bytes.byteLength,hash,seq}))
       for(let start=0;start<bytes.byteLength;start+=chunk)dc.send(new Uint8Array(bytes,start,Math.min(chunk,bytes.byteLength-start)))
     }catch{close()}
   })
 }
 return {send,close,get active(){return live&&dc.readyState==='open'}}
}
