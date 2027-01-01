// Existing configured Housebot storage paths and cached provider receipts. Never publish a mount path.
import {stat,statfs,readFile,writeFile,rename,unlink} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {join,win32,posix} from 'node:path';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
const run=promisify(execFile);
export function humanVolumeLabel(value){
 if(typeof value!=='string'||/[\x00-\x1f\x7f/\\]/.test(value))return null;
 const label=value.trim();if(!label||label.length>64)return null;
 if(/^[A-Za-z]:$/.test(label))return label.toUpperCase();
 if(/^[^:]+ \([A-Za-z]:\)$/.test(label))return label.slice(0,-3)+label.slice(-3).toUpperCase();
 return label.includes(':')?null:label;
}
let labelCache={key:'',at:0,labels:new Map(),pending:null};
// Read only the drive labels of volumes already selected by actual storage-use paths.
export async function windowsVolumeLabels(letters,{exec=run,clock=Date.now}={}){
 const drives=[...new Set(letters.map(x=>String(x).toUpperCase()).filter(x=>/^[A-Z]$/.test(x)))].sort(),key=drives.join(',');
 if(!key)return new Map();
 if(labelCache.key===key&&labelCache.pending)return labelCache.pending;
 if(labelCache.key===key&&clock()-labelCache.at<120000)return labelCache.labels;
 const record={key,at:clock(),labels:new Map(),pending:null};labelCache=record;
 const filter=drives.map(x=>"DeviceID='"+x+":'").join(" OR ");
 record.pending=(async()=>{
  try{const command='Get-CimInstance -ClassName Win32_LogicalDisk -Filter "'+filter+'" -ErrorAction SilentlyContinue | Select-Object DeviceID,VolumeName | ConvertTo-Json -Compress';
   const {stdout}=await exec('powershell.exe',['-NoProfile','-NonInteractive','-Command',command],{windowsHide:true,timeout:3000,maxBuffer:32768});
   const value=JSON.parse(String(stdout)),rows=Array.isArray(value)?value:[value];
   for(const row of rows){const id=String(row?.DeviceID||'').toUpperCase(),drive=/^[A-Z]:$/.test(id)?id[0]:'',label=humanVolumeLabel(row?.VolumeName);if(drives.includes(drive)&&label)record.labels.set(drive,label)}
  }catch{}
  finally{record.at=clock();record.pending=null}
  return record.labels
 })();return record.pending;
}
// POSIX fallback is only the basename of the actual device mount, never its path.
async function mountDisplay(path,device,fsStat,pathOps){
 let cursor=path;
 for(;;){const parent=pathOps.dirname(cursor);if(parent===cursor)return 'Root volume';
  try{const info=await fsStat(parent);if(info.dev!==device.dev)return humanVolumeLabel(pathOps.basename(cursor))||'Volume'}
  catch{return humanVolumeLabel(pathOps.basename(cursor))||'Volume'}
  cursor=parent;
 }
}
export async function localStorageVolumes(paths,{fsStat=stat,fsSize=statfs,platform=process.platform,readVolumeLabels=windowsVolumeLabels}={}){
 const isWindows=platform==='win32',pathOps=isWindows?win32:posix,groups=new Map();
 for(const entry of paths){
  if(typeof entry.path!=='string'||!entry.path)continue;
  try{const path=pathOps.resolve(entry.path),device=await fsStat(path),f=await fsSize(path),total=f.blocks*f.bsize,free=f.bavail*f.bsize;
   if(!Number.isSafeInteger(total)||!Number.isSafeInteger(free)||total<=0||free<0||free>total)continue;
   const root=pathOps.parse(path).root,identity=device.dev===0?root.toLowerCase():String(device.dev);
   if(groups.has(identity))continue;
   const drive=isWindows&&/^[A-Za-z]:[\\/]$/.test(root)?root[0].toUpperCase():null;
   groups.set(identity,{path,device,drive,total,free})
  }catch{}
 }
 const selected=[...groups.values()];let labels=new Map();
 if(isWindows){try{labels=await readVolumeLabels(selected.map(x=>x.drive).filter(Boolean))}catch{}}
 const projected=await Promise.all(selected.map(async v=>({label:isWindows?(humanVolumeLabel(labels.get(v.drive))||(v.drive?v.drive+':':'Network volume')):await mountDisplay(v.path,v.device,fsStat,pathOps),drive:v.drive,total:v.total,free:v.free})));
 const counts=new Map();for(const v of projected){const k=v.label.toLowerCase();counts.set(k,(counts.get(k)||0)+1)}
 return projected.map(({label,drive,total,free})=>({label:drive&&counts.get(label.toLowerCase())>1?label.slice(0,58)+' ('+drive+':)':label,total,free}));
}
export function summaryProjection({providerUsage,volumes,roomScanStatus},now=Date.now()){
 const sample=providerUsage?.codex,w=sample?.value?.windows?.find(x=>x.minutes===10080),providers={};
 if(Number.isFinite(sample?.at)&&w&&Number.isFinite(w.remaining)&&w.remaining>=0&&w.remaining<=100&&Number.isFinite(w.resetsAt))providers.codex={at:sample.at,value:{windows:[{minutes:10080,remaining:w.remaining,resetsAt:w.resetsAt}]}};
 // The configured storage paths select volumes. A media playback host capacity receipt
 // alone does not establish storage use and is not included in this projection.
 return {providers,volumes:[...volumes],roomScanStatus};
}
export async function existingRoomScanStatus(state,{fsStat=stat}={}){
 try{if(!(await fsStat(state)).isDirectory())return 'unknown'}catch{return 'unknown'}
 // Same canonical Station world projection and current measured-room receipt, not guessed geometry.
 const names=['station-room.json','calibration/current-room-candidate-preview/receipt.json','calibration','reconstruction'];
 for(const name of names){try{await fsStat(join(state,name));return 'unknown'}catch(e){if(e.code!=='ENOENT')return 'unknown'}}
 return 'missing';
}

/* Existing local NWS weather projection, optional private installation settings only.
 * No new provider, no new endpoint; caller supplies existing summary cadence. */
export const WEATHER_INTERVAL=15*60000;
export function weatherConfig(value){
 if(value?.provider!=='NWS'||typeof value.label!=='string'||!value.label.trim()||!Number.isFinite(value.latitude)||Math.abs(value.latitude)>90||!Number.isFinite(value.longitude)||Math.abs(value.longitude)>180||typeof value.stationId!=='string'||!/^[-A-Z0-9]+$/.test(value.stationId))return null;
 return {label:value.label.trim(),latitude:value.latitude,longitude:value.longitude,stationId:value.stationId,provider:'NWS'};
}
export function createStationWeather({readConfig,fetchImpl=fetch,now=Date.now}){
 let key=null,config=null,weather=null,error=false,lastAttempt=null,hourlyURL=null,pointsAt=0,busy=null;
 async function nws(url){if(!url.startsWith('https://api.weather.gov/'))throw Error('invalid NWS URL');const r=await fetchImpl(url,{headers:{'User-Agent':'StationLocalDashboard/1.0','Accept':'application/geo+json'},signal:AbortSignal.timeout(8000),redirect:'error'});if(!r.ok)throw Error('NWS unavailable');return r.json()}
 async function refresh(c,identity){
  try{
   let hourly=hourlyURL,stamp=pointsAt;
   if(!hourly||now()-stamp>86400000){const p=await nws('https://api.weather.gov/points/'+c.latitude+','+c.longitude);hourly=p.properties?.forecastHourly;if(typeof hourly!=='string'||!/^https:\/\/api\.weather\.gov\/gridpoints\/[A-Z]{3}\/\d+,\d+\/forecast\/hourly$/.test(hourly))throw Error('NWS hourly forecast unavailable');stamp=now()}
   const [f,o]=await Promise.allSettled([nws(hourly),nws('https://api.weather.gov/stations/'+c.stationId+'/observations/latest')]);
   if(f.status!=='fulfilled')throw Error('NWS hourly forecast unavailable');
   const periods=(f.value.properties?.periods||[]).filter(p=>Date.parse(p.endTime)>now()&&Number.isFinite(p.temperature)).slice(0,6).map(p=>({at:Date.parse(p.startTime),temp:p.temperature,unit:p.temperatureUnit==='C'?'C':'F',desc:String(p.shortForecast||'')}));
   const obs=o.status==='fulfilled'?o.value.properties:null;const current=Number.isFinite(obs?.temperature?.value)?Math.round(obs.temperature.value*9/5+32):null;
   if(key!==identity)return;
   hourlyURL=hourly;pointsAt=stamp;weather={at:now(),location:c.label,current,currentUnit:'F',observedAt:Date.parse(obs?.timestamp||''),description:String(obs?.textDescription||''),periods,source:'NWS'};error=false;
  }catch{if(key===identity)error=true}
 }
 async function snapshot(state,{settle=false}={}){
  let next=null;try{next=weatherConfig(await readConfig(state))}catch{}
  const nextKey=next?JSON.stringify(next):null;
  if(nextKey!==key){key=nextKey;config=next;weather=null;error=false;hourlyURL=null;pointsAt=0;lastAttempt=null;busy=null}
  if(!config)return {configured:false};
  if(!busy&&(lastAttempt===null||now()-lastAttempt>=WEATHER_INTERVAL)){lastAttempt=now();const identity=key;const p=refresh(config,identity);busy=p;p.finally(()=>{if(busy===p)busy=null})}
  if(settle&&busy)await busy;
  return {configured:true,location:config.label,source:'NWS',value:weather,error,loading:!weather&&!error};
 }
 return {snapshot};
}

export function normalizeSolarTheme(value){
 if(!value||!['fluctuating','sun','custom'].includes(value.mode))return null;
 if(value.mode==='custom'&&(!Number.isFinite(value.hue)||value.hue<0||value.hue>360))return null;
 return {mode:value.mode,hue:value.mode==='custom'?Math.round(value.hue):null};
}
export async function readStationTheme(state){
 try{const value=normalizeSolarTheme(JSON.parse(await readFile(join(state,'station-theme.json'),'utf8')));return value}catch(e){if(e.code==='ENOENT')return {mode:'fluctuating',hue:null};return null}
}
export async function writeStationTheme(state,input){
 const value=normalizeSolarTheme(input);if(!value)throw Error('Invalid Station color');const target=join(state,'station-theme.json'),tmp=target+'.'+randomUUID()+'.tmp';
 try{await writeFile(tmp,JSON.stringify(value)+'\n',{flag:'wx',mode:0o600});await rename(tmp,target);return value}finally{await unlink(tmp).catch(()=>{})}
}
