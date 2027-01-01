import{createHash}from'node:crypto';import{DatabaseSync}from'node:sqlite';import{readFile,stat}from'node:fs/promises';import{join}from'node:path';
const id=x=>typeof x==='string'&&/^browser-[a-f0-9]{24}$/.test(x);
export function createOwnedPairedMicLookup({database,state,clock=Date.now,openDb=path=>new DatabaseSync(path,{readOnly:true})}){
 return async(viewerId,sourceId)=>{if(typeof viewerId!=='string'||!viewerId||!id(sourceId))return null;let d;try{
  d=openDb(database);const row=d.prepare('SELECT ownerHash,kind,last FROM source WHERE id=?').get(sourceId),ownerHash=createHash('sha256').update(viewerId,'utf8').digest('hex');
  if(!row||row.ownerHash!==ownerHash||row.kind!=='microphone'||!Number.isFinite(row.last)||Math.abs(clock()-row.last*1000)>5000)return null;
  const p=join(state,'browser-sensors.json'),s=await stat(p);if(!s.isFile()||s.size>1048576)return null;const r=JSON.parse(await readFile(p,'utf8')).sources.find(x=>x.id===sourceId&&x.kind==='microphone'),at=Date.parse(r?.lastReceivedAt),diag=r?.lastDiagnostic;
  if(r?.transport!=='paired-browser-e2e'||r.formatVerified!==true||typeof r.formatEpoch!=='string'||!Number.isFinite(at)||clock()-at>5000||at-clock()>500||diag?.trackState!=='live'||diag?.trackEnabled!==true||diag?.trackMuted===true)return null;
  return {viewerId,sourceId,kind:'microphone',sourceEpoch:r.formatEpoch,observedAt:at,shareActive:true,sampleRate:r.sampleRate,channels:r.channels,clockProvenance:'paired accepted browser sample receipt; not ADC clock'};
 }catch{return null}finally{try{d?.close()}catch{}}}
}
