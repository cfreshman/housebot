import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';
import {fileURLToPath} from 'node:url';
const script=fileURLToPath(new URL('./native_host.py',import.meta.url));
const same=(a,b)=>a?.sessionId===b?.sessionId&&a?.epoch===b?.epoch;
export function createNativeHostSession({python,vendor,origin,owner,bridge,openOutput,onReceipt=()=>{},launch=spawn}){
 if(typeof python!=='string'||typeof vendor!=='string'||new URL(origin).protocol!=='wss:'||typeof openOutput!=='function')throw Error('Native host runtime required');
 let call=null;
 const status=()=>call?{phase:call.phase,ready:call.phase==='connected',sessionId:call.admission.sessionId,epoch:call.admission.epoch}:{phase:'idle',ready:false};
 const send=(x,value)=>{if(x.closed||!x.child?.stdin?.writable||x.child.stdin.writableLength>32768)return false;return x.child.stdin.write(JSON.stringify(value)+'\n')};
 async function close(){
  const x=call;call=null;if(!x||x.closed)return;
  x.off?.();bridge.end(owner);try{await x.output?.close()}catch{}
  if(x.child?.stdin?.writable){try{x.child.stdin.end(JSON.stringify({op:'end'})+'\n')}catch{}}
  x.closed=true;const p=x.child;
  if(p&&p.exitCode===null){await Promise.race([x.exited,new Promise(r=>setTimeout(r,1200))]);if(p.exitCode===null&&!p.killed)p.kill()}
 }
 async function start(grant,admission,{synthetic=false}={}){
  if(!grant?.accepted||grant.role!=='resident'||!same(grant,admission)||!['call-only','all-known'].includes(admission.policy)||typeof admission.micId!=='string'||!Number.isSafeInteger(admission.micGeneration))throw Error('Exact accepted native host required');
  if(call&&same(call.admission,admission))return status();
  await close();const x={admission,phase:'connecting',closed:false,off:null,output:null,child:null,connected:false,published:false};call=x;
  try{
   x.output=await openOutput({admission,synthetic,onReference:(meta,pcm)=>{if(call===x&&same(meta,admission))void bridge.reference(owner,admission,meta,pcm).catch(()=>{})}});
   if(call!==x)throw Error('Ended');
   const c=launch(python,['-B',script],{env:{...process.env,PYTHONPATH:vendor},stdio:['pipe','pipe','ignore'],windowsHide:true});x.child=c;
   x.exited=new Promise(r=>c.once('exit',r));
   c.on('error',()=>{if(call===x){x.phase='unavailable';void close()}});c.stdin.on('error',()=>{if(call===x)void close()});
   const line=createInterface({input:c.stdout,crlfDelay:Infinity});line.on('error',()=>{if(call===x)void close()});
   line.on('line',raw=>{if(call!==x||x.closed)return;if(raw.length>32768)return void close();let m;try{m=JSON.parse(raw)}catch{return void close()}
    if(m.kind==='room-connected')x.connected=true;
    if(m.kind==='local-audio-published'){
     x.published=true;x.phase=x.connected?'connected':'unavailable';
     if(x.connected)void bridge.subscribe(owner,admission,f=>{if(call===x&&x.published)send(x,{op:'pcm',meta:f.meta,pcm:Buffer.from(f.pcm).toString('base64')})}).then(off=>{if(call===x)x.off=off;else off()}).catch(()=>void close());
    }
    if(m.kind==='guest-pcm'&&!synthetic&&x.phase==='connected'){
     const peer=grant.participants?.find(p=>p.participantId===m.participantId&&p.role==='guest');
     if(peer&&m.sampleRate===48000&&m.channels===1&&m.frames===960&&typeof m.pcm==='string'&&m.pcm.length===2560){const b=Buffer.from(m.pcm,'base64');if(b.length===1920)x.output.offer({participantId:m.participantId,pcm:b,sequence:m.sequence});}
    }else if(['prepared','room-connected','local-audio-published','local-pcm-count','guest-pcm-count','mic-gap','transport-disconnected','unavailable','closed'].includes(m.kind)){const event={kind:m.kind,at:m.at,frames:m.frames,samples:m.samples,reason:m.reason};onReceipt(event)}
    if(['transport-disconnected','unavailable','closed'].includes(m.kind)){x.phase='unavailable';void close()}
   });
   c.once('exit',()=>{if(call===x){x.phase='unavailable';void close()}});
   await bridge.activate(owner,admission);
   if(call!==x||!send(x,{op:'start',grant,admission,synthetic,trustedOrigin:origin}))throw Error('Native host start unavailable');
   return status();
  }catch(e){await close();throw e}
 }
 function roster(grant){const x=call;if(!x||!same(grant,x.admission)||!grant.accepted||grant.role!=='resident')return false;return send(x,{op:'roster',sessionId:x.admission.sessionId,epoch:x.admission.epoch,participants:grant.participants})}
 return {start,close,status,roster};
}
