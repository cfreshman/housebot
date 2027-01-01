// Browser-side paired RPC adapter. Dedicated connection for bounded binary PCM
// pulls, separate from UI/control and no unencrypted media relay.
export function createOwnerIntercomRpc({controlClient,newClient}){
 const map={
 'owner-real-intercom-list':'list','owner-real-intercom-decision':'decision','owner-real-intercom-grant':'grant','owner-real-intercom-end':'end','owner-real-intercom-host-status':'host.status'
 };
 let serial=Promise.resolve();const ctrl=(op,input)=>{const p=serial.then(()=>controlClient.request(op,input));serial=p.catch(()=>{});return p};
 const ownerRpc=(path,input)=>{const op=map[path];if(!op)throw Error('Unsupported owner operation');return ctrl('intercom.owner.'+op,input)};
 let refLease=null,refClient=null,refBusy=false,clockFit=null;
 return {ownerRpc,async fitOutputClock(){const c=newClient();try{await c.connect();const rows=[];for(let i=0;i<3;i++){const a=performance.now(),v=await c.request('intercom.owner.clock',{}),b=performance.now();rows.push({base:v.utcMs-(a+b)/2,uncertainty:(b-a)/2+1})}clockFit=rows.sort((a,b)=>a.uncertainty-b.uncertainty)[0]}finally{c.close()}},mapOutputClock(t){return clockFit?{outputEstimateUtcMs:clockFit.base+t,clockUncertaintyMs:clockFit.uncertainty}:null},offerReference(r){if(!refLease||refBusy||r.frames>2048||!(r.pcm instanceof ArrayBuffer))return false;refBusy=true;const {pcm,...meta}=r;const payload=btoa(String.fromCharCode(...new Uint8Array(pcm)));void(async()=>{try{refClient??=newClient();await refClient.request('intercom.owner.reference.push',{leaseId:refLease,meta,pcm:payload})}catch{refClient?.close();refClient=null}finally{refBusy=false}})();return true},selectMic:async choice=>ctrl('intercom.owner.mic.select',{micId:choice?.micId??null}),
 async openHostPcm(admission,ingest){
  const c=newClient();await c.connect();let active=true;
  const r=await c.request('intercom.owner.pcm.open',{...admission});const id=r.leaseId;refLease=id;
  const pull=async()=>{while(active){try{const f=await c.request('intercom.owner.pcm.pull',{leaseId:id});if(!active)break;if(f.kind==='intercom-pcm')ingest({meta:f.meta,pcm:f.bytes})}catch{active=false;break}}c.close()};
  void pull();return()=>{active=false;if(refLease===id){refLease=null;refClient?.close();refClient=null}const closeClient=newClient();void closeClient.request('intercom.owner.pcm.close',{leaseId:id}).catch(()=>{}).finally(()=>closeClient.close());c.close()};
 }};
}
