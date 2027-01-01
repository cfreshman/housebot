import {readFile} from 'node:fs/promises';
import {isAbsolute} from 'node:path';
const UUID=/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/i, SHA=/^[a-f0-9]{64}$/i;
export function validScheduledLease(lease,now){
 return !!(lease&&lease.active===true&&typeof lease.diagnosticId==="string"&&UUID.test(lease.diagnosticId)&&typeof lease.wavSha256==="string"&&SHA.test(lease.wavSha256)&&Number.isFinite(lease.expiresAt)&&lease.expiresAt>now&&lease.expiresAt-now<18000);
}
/** Existing owner-local diagnostic lease, never starts playback. No PCM
 * when absent/invalid/expired. Expiry tested on each frame, bounded poll
 * delay for explicit release; existing consumer independently checks lease.
 */
export function createScheduledDiagnosticGate({path,clock=Date.now,read=readFile}){
 if(path!==null&&!isAbsolute(path))throw Error('exact owner-local diagnostic lease path required');
 let lease=null,pending=false,lastError=null;
 async function refresh(){
  if(pending||!path)return;pending=true;
  try{const x=JSON.parse(await read(path,'utf8'));lease=validScheduledLease(x,clock())?x:null;lastError=null}
  catch(e){lease=null;lastError=e.code==='ENOENT'?null:'unavailable'}finally{pending=false}
 }
 return {refresh,active:()=>validScheduledLease(lease,clock()),status:()=>({active:validScheduledLease(lease,clock()),lastError})};
}

