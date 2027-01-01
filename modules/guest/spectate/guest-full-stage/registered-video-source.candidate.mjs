// Source-only adapter for the existing owner Guest read worker. No network or media reads.
// Trusted registry readers provide exact current registration receipts; untrusted guest input
// never selects a URL, port, codec, source epoch or layer endpoint.
const idOk=x=>typeof x==='string'&&/^[a-z0-9][a-z0-9-]{0,79}$/.test(x);
const supported=new Set(['h264','vp8']);
const same=(a,b)=>a.sourceId===b.sourceId&&a.op===b.op&&a.layer===b.layer&&a.sourceEpoch===b.sourceEpoch&&a.codec===b.codec&&a.width===b.width&&a.height===b.height&&a.rtspPort===b.rtspPort&&a.path===b.path;
export function createRegisteredVideoSource({lookup,clock=Date.now,maxAgeMs=5000}){
 if(typeof lookup!=='function')throw Error('Registry reader required');
 return async ({op,sourceId,layer='full'})=>{
  if(!idOk(sourceId)||!['camera.live.read','kiosk.live.read'].includes(op)||!['full','thumbnail'].includes(layer))return null;
  const r=await lookup(sourceId),v=r?.layers?.[layer],now=clock();
  // No inference from JPEG, no resizing by pretending width metadata changed.
  if(!r||r.sourceId!==sourceId||r.readCapability!==op||r.ready!==true||r.audio!==false||!v||v.ready!==true||!supported.has(v.codec)||typeof v.sourceEpoch!=='string'||!v.sourceEpoch||v.sourceEpoch.length>200||!Number.isFinite(v.observedAt)||now-v.observedAt>maxAgeMs||v.observedAt-now>500||!Number.isSafeInteger(v.width)||v.width<1||v.width>4096||!Number.isSafeInteger(v.height)||v.height<1||v.height>4096||!Number.isSafeInteger(v.rtspPort)||v.rtspPort<1024||v.rtspPort>65535||!idOk(v.path))return null;
  return Object.freeze({sourceId,op,layer,sourceEpoch:v.sourceEpoch,codec:v.codec,width:v.width,height:v.height,rtspPort:v.rtspPort,path:v.path,transport:'registered-loopback-rtsp'});
 };
}
// Controller consumes *exact* current capabilities, not legacy activeRealGrantIds alone.
// Long polling can exceed lease duration: use dedicated authenticated lease renewal,
// not an invented continuation. Existing publisher must enforce expiration locally.
export function createPublisherLease({resolveSource,clock=Date.now,ttlMs=1500}){
 if(typeof resolveSource!=='function'||!Number.isSafeInteger(ttlMs)||ttlMs<100||ttlMs>5000)throw Error('Invalid lease configuration');
 const live=new Map(), retired=new Set();
 const exact=(cap,b,owner)=>cap?.ownerId===owner&&cap.op===b.op&&cap.resource===b.sourceId&&typeof cap.grantId==='string'&&cap.grantId.length>0&&cap.expiresAt>clock();
 async function renew({ownerId,epoch,binding,capabilities}){
  if(!ownerId||!epoch||retired.has(epoch)||!binding||!Array.isArray(capabilities))return false;
  const a=capabilities.filter(c=>exact(c,binding,ownerId));
  const current=await resolveSource({op:binding.op,sourceId:binding.sourceId,layer:binding.layer});
  const prior=live.get(epoch);
  if(prior&&prior.expiresAt<=clock()){live.delete(epoch);retired.add(epoch);return false;}
  // Any previously admitted viewer losing this exact source must rotate old epoch/key.
  // Never extend old media epoch merely because another viewer remains authorized.
  if(!current||!same(binding,current)||!a.length||(prior&&(!same(prior.binding,binding)||prior.ownerId!==ownerId||prior.grantIds.some(g=>!a.some(c=>c.grantId===g))))){live.delete(epoch);retired.add(epoch);return false}
  live.set(epoch,{ownerId,binding,grantIds:[...new Set(a.map(c=>c.grantId))],expiresAt:Math.min(clock()+ttlMs,...a.map(c=>c.expiresAt))});
  return true;
 }
 function allowed(epoch){const p=live.get(epoch);if(!p)return false;if(p.expiresAt<=clock()){live.delete(epoch);retired.add(epoch);return false;}return true;}
 return {renew,allowed,stop:epoch=>{retired.add(epoch);return live.delete(epoch)}};
}

