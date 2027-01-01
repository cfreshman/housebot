// Owner-local native route descriptor adapter. readClock and probe are injected
// trusted metadata readers; no frame payload crosses this boundary.
export function createNativeClockSource({routes,readClock,probe,clock=Date.now,maxAgeMs=2500}) {
 const cache=new Map();
 async function inspect(id){
  const r=routes?.[id],c=await readClock(id);
  if(!r||c?.source!==id||typeof c.sourceEpoch!=='string')return null;
  // TsClockProbe schema 1 serializes dict(collections.Counter()). An untouched
  // counter is omitted, and its value is zero; a real reset increments it and
  // rotates sourceEpoch. Only normalize that exact valid producer contract.
  const counts=c.counts;
  if(!counts||typeof counts!=='object'||Array.isArray(counts))return null;
  const epochChanges=Object.hasOwn(counts,'ptsEpochChanges')?counts.ptsEpochChanges:
   c.schema===1&&/^[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}$/.test(c.sourceEpoch)&&Number.isSafeInteger(counts.videoPTS)&&counts.videoPTS>0?0:null;
  if(!Number.isSafeInteger(epochChanges)||epochChanges<0)return null;
  const p=c.videoPTS?.at(-1),prior=c.videoPTS?.at(-2);
  if(!Number.isFinite(p?.arrivalUtcNs)||!Number.isFinite(p?.pts90k)||!Number.isFinite(prior?.pts90k)||prior.pid!==p.pid||p.pts90k===prior.pts90k||c.streams?.[String(p.pid)]?.type!==27)return null;
  const observedAt=p.arrivalUtcNs/1e6;
  if(clock()-observedAt>maxAgeMs||observedAt-clock()>500||!Number.isSafeInteger(r.rtspPort)||r.rtspPort<1024||r.rtspPort>65535||!/^[a-z0-9][a-z0-9-]{0,79}$/.test(r.path))return null;
  return {key:JSON.stringify([c.sourceEpoch,epochChanges,r.rtspPort,r.path,p.pid]),observedAt,r};
 }
 return async id=>{
  const before=await inspect(id);if(!before)return null;
  let d=cache.get(id);
  if(!d||d.key!==before.key){
   const meta=await probe({rtspPort:before.r.rtspPort,path:before.r.path});
   const after=await inspect(id);
   if(!after||after.key!==before.key||meta?.codec!=='h264'||!Number.isSafeInteger(meta.width)||!Number.isSafeInteger(meta.height)||meta.width<1||meta.height<1||meta.width>4096||meta.height>4096)return null;
   d={key:before.key,sourceEpoch:JSON.parse(before.key).slice(0,2).join(':'),codec:meta.codec,width:meta.width,height:meta.height};cache.set(id,d);
  }
  return {sourceId:id,ready:true,audio:false,readCapability:'camera.live.read',layers:{full:{ready:true,sourceEpoch:d.sourceEpoch,codec:d.codec,width:d.width,height:d.height,rtspPort:before.r.rtspPort,path:before.r.path,observedAt:before.observedAt}}};
 }
}
