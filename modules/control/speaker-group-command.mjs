import {readFile,writeFile,mkdir,rename,readdir,unlink,stat} from 'node:fs/promises';
import {join,resolve} from 'node:path';
import {randomUUID} from 'node:crypto';
import {actionResult} from './action-result.mjs';
export {speakerGroupSchema,speakerGroupDescription} from './speaker-groups.mjs';
const allowed=new Set(['status','link','unlink','link_all','unlink_all']);
function valid(args){return args&&allowed.has(args.action)&&Object.keys(args).every(k=>['action','device_ids'].includes(k))&&(!Object.hasOwn(args,'device_ids')||Array.isArray(args.device_ids)&&args.device_ids.every(v=>typeof v==='string'&&v.length&&v.length<=128))}
async function atomic(path,data){const tmp=path+'.'+randomUUID()+'.tmp';await writeFile(tmp,JSON.stringify(data),{mode:0o600,flag:'wx'});await rename(tmp,path)}
export function makeSpeakerGroupCommand({directory,statusPath,timeout=5000}={}){
 const dir=resolve(directory);
 return async args=>{
   if(!valid(args))throw Error('invalid speaker group request');
   const current=JSON.parse(await readFile(statusPath,'utf8'));
   if(Date.now()-current.at>4000)throw Error('speaker group hub is offline');
   if(args.action==='status')return current;
   const requestId=randomUUID(),requestedAtMs=Date.now(),target={deviceIds:args.device_ids??null,scope:'registered-speaker-group'};await mkdir(dir,{recursive:true});
   const input=join(dir,requestId+'.request.json'),output=join(dir,requestId+'.response.json');
   await atomic(input,{requestId,createdAt:requestedAtMs,args});
   const end=Date.now()+timeout;
   while(Date.now()<end){try{const r=JSON.parse(await readFile(output,'utf8'));if(r.requestId!==requestId)throw Error('mismatched command receipt');await unlink(output).catch(()=>{});if(!r.ok)throw Error(r.error);return {...r.state,actionReceipt:actionResult({actionId:requestId,capability:'speaker-group',operation:args.action,target,phase:'completed',requestedAtMs,evidenceKind:'controller-readback',evidenceRefs:[requestId]})};}catch(e){if(e.code!=='ENOENT')throw e}await new Promise(r=>setTimeout(r,50))}
   // Outcome unknown after timeout, do not retry or duplicate a mutation.
   throw Object.assign(Error('speaker group command timed out; check group status before retry'),{actionReceipt:actionResult({actionId:requestId,capability:'speaker-group',operation:args.action,target,phase:'unknown',requestedAtMs,evidenceKind:'none',evidenceRefs:[requestId]})});
 }
}
export function watchSpeakerGroupCommands({directory,command,interval=100}){
 const dir=resolve(directory);let busy=false,closed=false;
 async function poll(){if(busy||closed)return;busy=true;try{
   await mkdir(dir,{recursive:true});for(const name of await readdir(dir)){
     if(!/^[0-9a-f-]{36}\.request\.json$/.test(name))continue;
     const request=join(dir,name),claimed=request+'.claimed',rid=name.slice(0,36),out=join(dir,rid+'.response.json');
     try{if((await stat(request)).size>16384)continue;await rename(request,claimed)}catch{continue}
     let response;try{const msg=JSON.parse(await readFile(claimed,'utf8'));if(msg.requestId!==rid||Date.now()-msg.createdAt>10000||!valid(msg.args))throw Error('invalid or stale group command');response={ok:true,state:await command(msg.args)}}catch(e){response={ok:false,error:e.message}}
     await atomic(out,{requestId:rid,...response});await unlink(claimed);
   }
 }finally{busy=false}}
 const timer=setInterval(()=>poll().catch(()=>{}),interval);return {close(){closed=true;clearInterval(timer)}};
}
