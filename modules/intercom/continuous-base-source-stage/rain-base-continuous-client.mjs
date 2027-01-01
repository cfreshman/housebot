/** Base continuous native output client over one fixed enrolled SSH command.
 * No caller-provided destination/command/credential; accepted authority and
 * existing owner-selected output are injected by the base system.
 */
import {spawn as spawnProcess} from 'node:child_process';
import {once} from 'node:events';
export function createRainBaseContinuousClient({argv,selectedOutput,currentAdmission,spawn=spawnProcess,verifyOnly=false}){
 if(!Array.isArray(argv)||!argv.length||argv.some(v=>typeof v!=='string')||typeof selectedOutput!=='function'||typeof currentAdmission!=='function')throw Error('Fixed existing base route required');
 let proc=null,opening=null,job=null,closed=false,admitting=false,lastFailure=null;
 const same=(a,b)=>!!a&&!!b&&b.accepted===true&&a.sessionId===b.sessionId&&a.epoch===b.epoch;
 const retire=(reason=null)=>{if(reason)lastFailure=reason;const p=proc;proc=null;job=null;if(p){p.stdin.destroy();p.kill()}};
 async function warm(){
  if(closed)throw Error('Base output closed');
  if(proc&&!proc.exitCode&&!proc.killed){if(opening)await opening;return}
  retire();const p=spawn(argv[0],argv.slice(1),{stdio:['pipe','pipe','ignore'],windowsHide:true});proc=p;let buffer='',wait=[],queued=[];
  p.stdout.setEncoding('utf8');
  p.on('error',()=>{if(proc===p)retire('transport-error')});p.stdin.on('error',()=>{if(proc===p)retire('transport-write')});
  const fail=()=>{if(proc===p&&!lastFailure)lastFailure='transport-exit';for(const x of wait)x.reject(Error('Base output interrupted'));wait=[];queued=[];if(proc===p){proc=null;job=null}};
  p.on('exit',fail);p.stdout.on('data',chunk=>{buffer+=chunk;if(buffer.length>16384){retire();return}let i;while((i=buffer.indexOf('\n'))>=0){const line=buffer.slice(0,i);buffer=buffer.slice(i+1);let x;try{x=JSON.parse(line)}catch{retire();return}if(x.state==='interrupted'&&['source-gap','source-eof','invalid-pcm','native-backpressure','native-output-exit','native-output-failure','output-unavailable','unknown'].includes(x.reason))lastFailure=x.reason;if(wait.length)wait.shift().resolve(x);else if(queued.length<8)queued.push(x);else{retire();return}}});
  p.receive=ms=>{if(queued.length)return Promise.resolve(queued.shift());return new Promise((resolve,reject)=>{const w={resolve:x=>{clearTimeout(timer);resolve(x)},reject:e=>{clearTimeout(timer);reject(e)}};const timer=setTimeout(()=>{wait=wait.filter(x=>x!==w);reject(Error('Base output deadline'))},ms);wait.push(w)})};
  opening=(async()=>{const h=await p.receive(5000);if(h.state!=='session-ready'||h.version!==1||h.rate!==48000||h.channels!==2||h.format!=='f32le')throw Error('Base output handshake')})();
  try{await opening}catch(e){retire();throw e}finally{opening=null}
 }
 async function open(admission){
  if(!same(admission,currentAdmission())||!admission.accepted||selectedOutput()!=='rain-speaker'||job||admitting)throw Error('Exact accepted Rain output required');
  admitting=true;try{await warm();const p=proc;if(!same(admission,currentAdmission())||selectedOutput()!=='rain-speaker')throw Error('Base admission ended');
  p.stdin.write(verifyOnly?'V':'P');const ready=await p.receive(5000);
  if(ready.state!=='ready'||ready.rate!==48000||ready.channels!==2||ready.format!=='f32le'||!same(admission,currentAdmission())){retire();throw Error('Base output not ready')}
  const state={admission:{...admission},first:null,frames:0};job=state;lastFailure=null;
  return {
   write({samples}){
    if(job!==state||proc!==p||!same(admission,currentAdmission())||selectedOutput()!=='rain-speaker'){if(job===state)retire();return false}
    if(!(samples instanceof Float32Array)||!samples.length||samples.length%2||samples.length>4096||!samples.every(v=>Number.isFinite(v)&&Math.abs(v)<=1.001)||p.stdin.writableLength>16384)return false;
    const data=Buffer.from(samples.buffer,samples.byteOffset,samples.byteLength),length=Buffer.alloc(4);length.writeUInt32BE(data.length);
    p.stdin.write(Buffer.concat([length,data]));state.frames+=samples.length/2;
    if(!state.first)state.first=p.receive(3000).then(x=>{if(x.state!==(verifyOnly?'first-pcm-verified':'first-pcm-submitted'))throw Error('Base first PCM not confirmed');return x}).catch(e=>{if(job===state)retire(lastFailure??'first-pcm-unconfirmed');throw e});
    // Avoid unhandled rejection while a long call continues; status remains
    // unavailable on failure and the failed bytes are never replayed.
    state.first.catch(()=>{});
    return true
   },
   first:()=>state.first,
   async finishVerify(){if(!verifyOnly||job!==state||!state.first)throw Error('Fixture only');p.stdin.write(Buffer.alloc(4));await state.first;const result=await p.receive(5000),end=await p.receive(1000);if(result.state!=='verified-no-playback'||result.frames!==state.frames||end.state!=='job-complete'){retire();throw Error('Verification unconfirmed')}job=null;return result},
   close(){if(job===state)retire()} // revoke/cancel: no draining stale call audio
  }
  }catch(e){retire();throw e}finally{admitting=false}
 }
 return {warm,open,close(){closed=true;retire()},status:()=>({ready:!!proc,active:!!job,failure:lastFailure})}
}
