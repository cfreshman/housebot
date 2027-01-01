import {createHash} from 'node:crypto';import {DatabaseSync} from 'node:sqlite';import {readFile,stat} from 'node:fs/promises';import {join} from 'node:path';
const id=x=>typeof x==='string'&&/^browser-[a-f0-9]{24}$/.test(x);
export function createOwnedBrowserSourceLookup({database,state,clock=Date.now,openDb=path=>new DatabaseSync(path,{readOnly:true})}){
 return async (viewerId,sourceId)=>{
  if(typeof viewerId!=='string'||!viewerId||!id(sourceId))return null;
  let d;
  try{
   d=openDb(database);const row=d.prepare('SELECT ownerHash,kind,last FROM source WHERE id=?').get(sourceId);
   const ownerHash=createHash('sha256').update(viewerId,'utf8').digest('hex');
   if(!row||row.ownerHash!==ownerHash||row.kind!=='camera'||!Number.isFinite(row.last)||Math.abs(clock()-row.last*1000)>5000)return null;
   const path=join(state,'local-camera-sensors',sourceId+'.json'),s=await stat(path);
   if(!s.isFile()||s.size>32768)return null;
   const r=JSON.parse(await readFile(path,'utf8'));const at=Date.parse(r.lastReceivedAt);
   if(r.schema!==1||r.id!==sourceId||r.kind!=='camera'||!['paired-browser-e2e','paired-browser-dual','paired-browser-webrtc'].includes(r.transport)||typeof r.streamEpoch!=='string'||!Number.isSafeInteger(r.lastSequence)||!Number.isFinite(at)||clock()-at>5000||at-clock()>500)return null;
   return {sourceId,kind:'camera',sourceEpoch:r.streamEpoch,observedAt:at,width:r.width,height:r.height};
  }catch{return null}finally{try{d?.close()}catch{}}
 }
}
