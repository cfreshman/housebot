import {readFile,writeFile,rename} from 'node:fs/promises';
import {join} from 'node:path';
import {actionResult} from '../../control/action-result.mjs';
// Owner-local, exact-source PAUSE only. Never starts capture or grants permissions.
export function capturePause(execute,{state,now=Date.now}){
 const command=join(state,'browser-capture-pause-command.json'),receipt=join(state,'browser-capture-pause-receipt.json');
 const claimed=new Map();let cached=null,cachedAt=-Infinity;
 async function read(p){try{return JSON.parse(await readFile(p,'utf8'))}catch{return null}}
 async function current(id){if(now()-cachedAt>=500){cached=await read(command);cachedAt=now()}const c=cached;return c?.sourceId===id&&/^browser-[a-f0-9]{24}$/.test(id)&&/^[0-9a-f-]{36}$/.test(c.requestId||'')&& c.operation==='pause'&&Number.isFinite(c.createdAt)&&now()-c.createdAt>=-1000&&now()-c.createdAt<120000?c:null}
 return async (viewer,meta,body)=>{
  if(meta.type==='capture-pause-receipt'){
   const c=await current(meta.sourceId),a=claimed.get(meta.sourceId);
   if(body.length||!c||a?.viewer!==viewer||a.requestId!==c.requestId||meta.requestId!==c.requestId||meta.tracksLive!==0||meta.transportActive!==false)return {ok:false,error:'No matching claimed pause'};
   const receivedAt=now();const r={sourceId:meta.sourceId,requestId:c.requestId,phase:'stopped',tracksLive:0,transportActive:false,receivedAt,actionReceipt:actionResult({actionId:c.requestId,capability:'capture-pause',operation:'pause',target:{sourceId:meta.sourceId},phase:'completed',requestedAtMs:c.createdAt,reportedAtMs:receivedAt,evidenceKind:'endpoint-report',evidenceRefs:[c.requestId],matched:true})};
   const tmp=receipt+'.'+c.requestId+'.new';await writeFile(tmp,JSON.stringify(r),{mode:0o600});await rename(tmp,receipt);claimed.delete(meta.sourceId);return {ok:true,type:'capture-pause-ack',...r};
  }
  const r=await execute(viewer,meta,body);
  // Only a successfully accepted camera/microphone sample can be targeted;
  // no source enumeration or viewer impersonation.
  if(meta.type!=='sample'||r?.ok!==true||r.type!=='sample-receipt'||r.sourceId!==meta.sourceId||r.epoch!==meta.epoch||r.sequence!==meta.sequence)return r;
  const c=await current(r.sourceId);if(!c)return r;
  const done=await read(receipt);if(done?.requestId===c.requestId)return r;
  claimed.set(r.sourceId,{viewer,requestId:c.requestId});
  return {...r,capturePause:{sourceId:r.sourceId,requestId:c.requestId}};
 };
}
