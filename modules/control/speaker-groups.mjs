import { randomUUID } from 'node:crypto';
import { readFile, writeFile, rename } from 'node:fs/promises';

export const speakerGroupSchema={type:'object',additionalProperties:false,required:['action'],properties:{
 action:{type:'string',enum:['status','link','unlink','link_all','unlink_all']},
 device_ids:{type:'array',items:{type:'string'},uniqueItems:true,minItems:1}
}};
export const speakerGroupDescription='Manage synchronized local playback groups. Status lists playback-capable devices and current groups. Link makes exactly the named devices one group; unlink makes one device independent. Link all includes available and future playback-capable devices; unlink all divides all devices into independent groups. A group shares locally originating audio only. Physical output reference taps remain separate.';

export function initialTopology(){return {version:1,revision:0,autoJoinGroup:'default',groups:{default:[]}};}
const validId=x=>typeof x==='string'&&x.length>0&&x.length<=128;
function clone(t){return structuredClone(t)}
function members(t){return Object.values(t.groups).flat()}
function tidy(t){for(const [g,ids] of Object.entries(t.groups))if(!ids.length&&g!==t.autoJoinGroup)delete t.groups[g];return t}
export function validateTopology(t){
 if(!t||t.version!==1||!Number.isSafeInteger(t.revision)||!t.groups||Array.isArray(t.groups)||typeof t.groups!=='object')throw Error('invalid topology');
 if(t.autoJoinGroup!==null&&!Object.hasOwn(t.groups,t.autoJoinGroup))throw Error('missing default group');
 const seen=new Set();
 for(const ids of Object.values(t.groups)){if(!Array.isArray(ids))throw Error('invalid group');for(const id of ids){if(!validId(id)||seen.has(id))throw Error('invalid device partition');seen.add(id)}}
 return t
}
export function enroll(t,registry){
 t=clone(validateTopology(t));const disabled=new Set(registry.filter(d=>d.playback===false).map(d=>d.id));let changed=false;for(const g of Object.keys(t.groups)){const before=t.groups[g].length;t.groups[g]=t.groups[g].filter(id=>!disabled.has(id));if(t.groups[g].length!==before)changed=true}tidy(t);const seen=new Set(members(t));
 for(const d of registry){if(d.playback===true&&validId(d.id)&&!seen.has(d.id)){(t.groups[t.autoJoinGroup??randomUUID()]??=[]).push(d.id);seen.add(d.id);changed=true}}
 if(changed)t.revision++;
 return t;
}
export function status(t,registry){
 return {revision:t.revision,autoJoinGroup:t.autoJoinGroup,groups:Object.entries(t.groups).map(([id,device_ids])=>({id,device_ids:[...device_ids]})),devices:registry.filter(d=>d.playback===true).map(d=>({id:d.id,label:d.label,originCapture:d.originCapture===true,renderEnabled:d.renderEnabled!==false,online:!!d.online,ready:!!d.ready,group:Object.entries(t.groups).find(([,ids])=>ids.includes(d.id))?.[0]??null}))}
}
export function updateTopology(t,registry,{action,device_ids=[]}){
 t=enroll(t,registry);
 const ids=members(t), known=new Set(ids),selected=new Set(device_ids);
 if(!['status','link','unlink','link_all','unlink_all'].includes(action))throw Error('invalid action');
 if(!Array.isArray(device_ids)||selected.size!==device_ids.length||device_ids.some(id=>!known.has(id)))throw Error('unknown or duplicate playback device');
 if((action==='link'&&selected.size<2)||(action==='unlink'&&selected.size!==1)||(['status','link_all','unlink_all'].includes(action)&&selected.size))throw Error('wrong device count');
 if(action==='status')return t;
 t=clone(t);
 if(action==='link_all'){t.groups={default:ids};t.autoJoinGroup='default'}
 else if(action==='unlink_all'){t.groups=Object.fromEntries(ids.map(id=>[randomUUID(),[id]]));t.autoJoinGroup=null}
 else {
   // Keep the existing group identity when a link operation expands a complete group.
   const reusable=action==='link'?Object.entries(t.groups).filter(([,members])=>members.length>=2&&members.every(id=>selected.has(id))).sort((a,b)=>b[1].length-a[1].length)[0]?.[0]:null;
   for(const g of Object.keys(t.groups))t.groups[g]=t.groups[g].filter(id=>!selected.has(id));
   t.groups[reusable??randomUUID()]=[...selected];
 }
 t.revision++;return validateTopology(tidy(t));
}
export function destinations(t,registry,sourceId){
 validateTopology(t);
 const src=registry.find(d=>d.id===sourceId&&d.playback===true&&d.ready&&d.online);
 if(!src)return [];
 const group=Object.values(t.groups).find(ids=>ids.includes(sourceId))??[];
 return registry.filter(d=>group.includes(d.id)&&d.playback===true&&d.ready&&d.online).map(d=>d.id)
}
// Authenticated sender identity comes from the transport, not from packet metadata.
// A physical-output reference or a render/relay packet is NEVER a sender packet.
export function routeSourcePacket(t,registry,authDeviceId,packet,nowMs,{bufferMs=180,maxAgeMs=1000}={}){
 if(packet?.kind!=='local-origin' || packet.sourceId!==authDeviceId || packet.revision!==t.revision || !validId(packet.streamId) || !Number.isSafeInteger(packet.frame)||packet.frame<0||!Number.isFinite(packet.captureTimeMs)||!Number.isFinite(nowMs)||packet.captureTimeMs>nowMs+20||nowMs-packet.captureTimeMs>maxAgeMs)return [];
 const playTimeMs=packet.captureTimeMs+bufferMs;
 if(playTimeMs<=nowMs)return [];
 return destinations(t,registry,authDeviceId).map(destinationId=>({...packet,kind:'render-only',destinationId,playTimeMs}));
}
export async function loadTopology(path){try{return validateTopology(JSON.parse(await readFile(path,'utf8')))}catch(e){if(e.code==='ENOENT')return initialTopology();throw e}}
export async function saveTopology(path,t){validateTopology(t);const tmp=path+'.'+randomUUID()+'.tmp';await writeFile(tmp,JSON.stringify(t,null,2),{mode:0o600});await rename(tmp,path)}


