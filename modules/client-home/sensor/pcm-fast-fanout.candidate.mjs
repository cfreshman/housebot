export function createFastPcmFanout({send,maxInflight=4,now=Date.now,onDrop=()=>{}}){
 let inflight=0,closed=false,sent=0,dropped=0;
 const snapshot=()=>({inflight,sent,dropped});
 function offer(meta,bytes){if(closed||typeof send!=='function')return false;
  if(inflight>=maxInflight){dropped+=meta.sampleCount;onDrop({reason:'fast-inflight',...snapshot()});return false}
  inflight++;const data=bytes.slice();const at=now();
  Promise.resolve().then(()=>send(meta,data)).then(r=>{if(r?.ok!==true||r.sourceId!==meta.sourceId||r.epoch!==meta.epoch||r.sequence!==meta.sequence||r.accepted!==true)throw Error('Fast packet not consumed');sent+=meta.sampleCount}).catch(()=>{dropped+=meta.sampleCount;onDrop({reason:'fast-unavailable',ageMs:now()-at,...snapshot()})}).finally(()=>{inflight--;data.fill(0)});
  return true;
 }
 return {offer,snapshot,close(){closed=true}};
}
