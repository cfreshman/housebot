import {readFile,writeFile,rename,open,unlink} from 'node:fs/promises';
import {join,resolve} from 'node:path';import {randomUUID} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {actionResult} from '../../control/action-result.mjs';
const names={command:'browser-capture-pause-command.json',receipt:'browser-capture-pause-receipt.json',registry:'browser-sensors.json',lock:'browser-capture-pause.lock'};
async function read(p){try{return JSON.parse(await readFile(p,'utf8'))}catch(e){if(e.code==='ENOENT')return null;throw e}}
export async function list(state){
 const snapshot=await read(join(state,names.registry));
 return (snapshot?.sources||[]).filter(s=>['camera','microphone'].includes(s.kind)).map(({id,kind,status,lastReceivedAt})=>({id,kind,status,lastReceivedAt}));
}
export async function status(state){
 const command=await read(join(state,names.command)),receipt=await read(join(state,names.receipt));
 if(!command)return {phase:'idle'};
 const confirmed=receipt?.requestId===command.requestId&&receipt.sourceId===command.sourceId&&receipt.phase==='stopped';
 const reportedAtMs=Date.now(),expired=reportedAtMs-command.createdAt>=120000,phase=confirmed?'stopped':expired?'expired':'queued';
 return {sourceId:command.sourceId,requestId:command.requestId,phase,actionReceipt:confirmed&&receipt.actionReceipt?.actionId===command.requestId&&receipt.actionReceipt.phase==='completed'?receipt.actionReceipt:actionResult({actionId:command.requestId,capability:'capture-pause',operation:'pause',target:{sourceId:command.sourceId},phase:confirmed?'completed':expired?'unknown':'requested',requestedAtMs:command.createdAt,reportedAtMs,evidenceKind:confirmed?'endpoint-report':'none',evidenceRefs:[command.requestId],matched:confirmed?true:null})};
}
export async function queuePause(state,sourceId){
 if(!/^browser-[a-f0-9]{24}$/.test(sourceId))throw Error('Exact browser source ID required');
 const path=join(state,names.lock),fd=await open(path,'wx');
 try{
  const source=(await list(state)).find(s=>s.id===sourceId);
  if(!source||source.status!=='live')throw Error('Source is not registered and live');
  if((await status(state)).phase==='queued')throw Error('Another pause is awaiting a receipt');
  const command={sourceId,requestId:randomUUID(),operation:'pause',createdAt:Date.now()},tmp=join(state,names.command+'.'+command.requestId+'.new');
  await writeFile(tmp,JSON.stringify(command),{flag:'wx',mode:0o600});await rename(tmp,join(state,names.command));
  return {sourceId,requestId:command.requestId,phase:'queued',actionReceipt:actionResult({actionId:command.requestId,capability:'capture-pause',operation:'pause',target:{sourceId},phase:'requested',requestedAtMs:command.createdAt,evidenceRefs:[command.requestId]})};
 }finally{await fd.close();await unlink(path)}
}
if(process.argv[1]&&resolve(process.argv[1])===resolve(fileURLToPath(import.meta.url))){
 const [state,action,source]=process.argv.slice(2);
 try{
  if(!state||!['list','status','pause'].includes(action))throw Error('Usage: node pause-owner.mjs STATE_DIR list|status|pause [SOURCE_ID]');
  if(action==='pause'&&!source)throw Error('Exact source required');
  console.log(JSON.stringify(action==='list'?await list(state):action==='status'?await status(state):await queuePause(state,source)));
 }catch(e){console.error(e.message);process.exitCode=1}
}
