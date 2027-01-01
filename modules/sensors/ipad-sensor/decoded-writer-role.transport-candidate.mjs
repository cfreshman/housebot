// Additive role on the already existing owner-local browser-fast named pipe.
// Capability minted by exact owner-paired sensor-audio epoch controller,
// never exposed to remote sensor or Guest. No independent listener.
import {randomBytes,timingSafeEqual} from 'node:crypto';
import {createOwnerRtcDecodedGate} from './owner-rtc-decoded-gate.transport-candidate.mjs';
const iscap=s=>typeof s==='string'&&/^[0-9a-f]{64}$/.test(s);
const eq=(a,b)=>iscap(a)&&iscap(b)&&timingSafeEqual(Buffer.from(a,'hex'),Buffer.from(b,'hex'));
export function createDecodedWriterRole({authorize,sendToSharedPipe}){
 const epochs=new Map();
 const gate=createOwnerRtcDecodedGate({authorize,send:sendToSharedPipe});
 async function openEpoch(grant){
  if(!(await authorize(grant)))throw Error('owner source epoch denied');
  await gate.install(grant);
  const capability=randomBytes(32).toString('hex'),a={grant,capability,socket:null};epochs.set(capability,a);
  return capability;
 }
 function closeEpoch(grant){
  for(const [k,a] of epochs)if(a.grant.sourceId===grant.sourceId&&a.grant.epoch===grant.epoch){epochs.delete(k);a.socket?.destroy();gate.remove(a.grant)}
 }
 function accept(socket,credential){
  if(!iscap(credential))return false;
  const a=[...epochs.values()].find(x=>eq(x.capability,credential));
  if(!a||a.socket)return false;
  a.socket=socket;let buf='',inflight=0,closed=false,chain=Promise.resolve();
  socket.on('close',()=>{closed=true;if(a.socket===socket)a.socket=null});
  const write=x=>{if(!closed&&!socket.destroyed&&socket.writableLength<32768)socket.write(JSON.stringify(x)+'\n')};
  socket.on('data',chunk=>{
   buf+=chunk.toString('utf8');if(buf.length>65536){socket.destroy();return}
   let i;while((i=buf.indexOf('\n'))>=0){const line=buf.slice(0,i);buf=buf.slice(i+1);
    let row;try{row=JSON.parse(line)}catch{socket.destroy();return}
    if(row.type!=='owner-rtc-decoded'||typeof row.pcm!=='string'||row.pcm.length>49152||!row.meta){socket.destroy();return}
    if(inflight>=3){write({accepted:false,reason:'decoded-writer-backpressure',receiverGeneration:row.meta.receiverGeneration,sequence:row.meta.sequence});continue}
    inflight++;
    // Ordered bounded admission. Exact stale/duplicate/epoch checks in gate.
    chain=chain.then(async()=>{if(closed)return;const body=Buffer.from(row.pcm,'base64');const ack=await gate.offer(a.grant,row.meta,body);body.fill(0);write({...ack,receiverGeneration:row.meta.receiverGeneration,sequence:row.meta.sequence})}).catch(()=>write({accepted:false,reason:'decoded-writer-unavailable',receiverGeneration:row.meta.receiverGeneration,sequence:row.meta.sequence})).finally(()=>inflight--);
   }
  });
  write({type:'owner-rtc-writer-authenticated'});return true;
 }
 function clear(){for(const a of [...epochs.values()])closeEpoch(a.grant)}
 return{openEpoch,closeEpoch,accept,clear};
}


