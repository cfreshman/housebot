// Existing local Housebot storage paths and cached provider receipts, no host discovery.
import {stat,statfs} from 'node:fs/promises';
import {join,parse,resolve} from 'node:path';
export async function localStorageVolumes(paths,{fsStat=stat,fsSize=statfs}={}){
 const groups=new Map();
 for(const entry of paths){
  if(typeof entry.path!=='string'||!entry.path)continue;
  try{const path=resolve(entry.path),device=await fsStat(path),f=await fsSize(path),total=f.blocks*f.bsize,free=f.bavail*f.bsize;
   if(!Number.isSafeInteger(total)||!Number.isSafeInteger(free)||total<=0||free<0||free>total)continue;
   const root=parse(path).root,identity=device.dev===0?root.toLowerCase():String(device.dev),old=groups.get(identity);if(old){if(!old.names.includes(entry.label))old.names.push(entry.label);continue}
   groups.set(identity,{names:[entry.label],total,free});
  }catch{}
 }
 return [...groups.values()].map(v=>({label:'Main · '+v.names.join(' / '),total:v.total,free:v.free}));
}
export function summaryProjection({providerUsage,volumes,rainStorage,roomScanStatus},now=Date.now()){
 const sample=providerUsage?.codex,w=sample?.value?.windows?.find(x=>x.minutes===10080),providers={};
 if(Number.isFinite(sample?.at)&&w&&Number.isFinite(w.remaining)&&w.remaining>=0&&w.remaining<=100&&Number.isFinite(w.resetsAt))providers.codex={at:sample.at,value:{windows:[{minutes:10080,remaining:w.remaining,resetsAt:w.resetsAt}]}};
 const remote=rainStorage?.value;const actual=[...volumes];if(!rainStorage?.error&&Number.isFinite(rainStorage?.at)&&now-rainStorage.at<=120000&&Number.isSafeInteger(remote?.total)&&Number.isSafeInteger(remote?.free)&&remote.total>0&&remote.free>=0&&remote.free<=remote.total)actual.push({label:'Media host',total:remote.total,free:remote.free});
 return {providers,volumes:actual,roomScanStatus};
}
export async function existingRoomScanStatus(state,{fsStat=stat}={}){
 try{if(!(await fsStat(state)).isDirectory())return 'unknown'}catch{return 'unknown'}
 // Same canonical Station world projection and current measured-room receipt, not guessed geometry.
 const names=['station-room.json','calibration/current-room-candidate-preview/receipt.json','calibration','reconstruction'];
 for(const name of names){try{await fsStat(join(state,name));return 'unknown'}catch(e){if(e.code!=='ENOENT')return 'unknown'}}
 return 'missing';
}
