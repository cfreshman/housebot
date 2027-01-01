import {readFile,writeFile,rename} from 'node:fs/promises';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import {DatabaseSync} from 'node:sqlite';
const id=x=>typeof x==='string'&&/^browser-[a-f0-9]{24}$/.test(x);
const uuid=x=>typeof x==='string'&&/^[0-9a-f-]{36}$/.test(x);
// Exact owner relation from existing paired source registry; no raw media.
// Keep read-only DB handle and run only for active owner camera pause command.
export function samePairedCameraOwner({state,openDb=path=>new DatabaseSync(path,{readOnly:true})}){
 let db=null;
 return async(viewer,target,via)=>{
  if(typeof viewer!=='string'||!id(target)||!id(via))return false;
  try{if(!db){const p=JSON.parse(await readFile(join(state,'historical-sensor-policy.json'),'utf8'));if(typeof p.remoteIngestRoot!=='string')return false;db=openDb(join(p.remoteIngestRoot,'browser-sensor-receipts.sqlite'))}
   const hash=createHash('sha256').update(viewer).digest('hex');const rs=db.prepare('SELECT id,kind,ownerHash FROM source WHERE id IN (?,?)').all(target,via);const t=rs.find(x=>x.id===target),v=rs.find(x=>x.id===via);
   return t?.kind==='camera'&&t.ownerHash===hash&&v?.ownerHash===hash;
  }catch{return false}
 }
}
export function capturePause(execute,{state,now=Date.now,owns=samePairedCameraOwner({state})}){
 const command=join(state,'browser-capture-pause-command.json'),receipt=join(state,'browser-capture-pause-receipt.json');
 const claimed=new Map();let cached=null,cachedAt=-Infinity;
 async function read(p){try{return JSON.parse(await readFile(p,'utf8'))}catch{return null}}
 async function current(){if(now()-cachedAt>=500){cached=await read(command);cachedAt=now()}const c=cached;return c&&id(c.sourceId)&&uuid(c.requestId)&&['pause','pause-device-cameras'].includes(c.operation)&&Number.isFinite(c.createdAt)&&now()-c.createdAt>=-1000&&now()-c.createdAt<120000?c:null}
 return async(viewer,meta,body)=>{
  if(meta.type==='capture-pause-receipt'){
   const c=await current(),a=c&&claimed.get(c.requestId);
   if(body.length||!c||a?.viewer!==viewer||meta.sourceId!==c.sourceId||meta.requestId!==c.requestId||meta.tracksLive!==0||meta.transportActive!==false)return{ok:false,error:'No matching claimed pause'};
   if(c.operation==='pause-device-cameras'&&(meta.operation!==c.operation||meta.cameraSlotsChecked!==2||meta.pendingCameraRequests!==0||meta.micPreserved!==true||!(await owns(viewer,c.sourceId,a.via))))return{ok:false,error:'No verified device-camera stop'};
   const r={sourceId:c.sourceId,requestId:c.requestId,operation:c.operation,phase:'stopped',tracksLive:0,transportActive:false,...(c.operation==='pause-device-cameras'?{cameraSlotsChecked:2,pendingCameraRequests:0,micPreserved:true,deliveredVia:a.via}:{}),receivedAt:now()};
   const tmp=receipt+'.'+c.requestId+'.new';await writeFile(tmp,JSON.stringify(r),{mode:0o600});await rename(tmp,receipt);claimed.delete(c.requestId);return{ok:true,type:'capture-pause-ack',...r}
  }
  const r=await execute(viewer,meta,body);
  if(meta.type!=='sample'||r?.ok!==true||r.type!=='sample-receipt'||r.sourceId!==meta.sourceId||r.epoch!==meta.epoch||r.sequence!==meta.sequence)return r;
  const c=await current();if(!c)return r;
  if(c.operation==='pause'&&c.sourceId!==r.sourceId)return r;
  if(c.operation==='pause-device-cameras'&&!(await owns(viewer,c.sourceId,r.sourceId)))return r;
  const done=await read(receipt);if(done?.requestId===c.requestId)return r;
  if(!claimed.has(c.requestId))claimed.clear();claimed.set(c.requestId,{viewer,via:r.sourceId});
  return {...r,capturePause:{sourceId:c.sourceId,requestId:c.requestId,operation:c.operation}}
 }
}


