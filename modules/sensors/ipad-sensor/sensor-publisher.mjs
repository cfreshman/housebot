import {monitorEventLoopDelay} from 'node:perf_hooks';
import {writeFile,rename} from 'node:fs/promises';
import {join} from 'node:path';
import {SensorWorkQueue,mediaControl} from './sensor-priority.mjs';
import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';
import {prefix,unprefix,openFrame,sealFrame,MAX_MEDIA_BYTES} from './sensor-protocol.mjs';
function startArchiveWorker({python,script,state,onStartup,onMediaTimeout}){
 const child=spawn(python,['-B',script,state],{windowsHide:true,stdio:['pipe','pipe','inherit']});
 let pending=new Map(),serial=0,stopped=false,markClosed,lastReason=null,lastOperation=null,readyState=false,resolveReady,rejectReady;
 const closed=new Promise(resolve=>markClosed=resolve);
 const ready=new Promise((resolve,reject)=>{resolveReady=resolve;rejectReady=reject});
 // A worker can fail before a request arrives. Observe the readiness rejection
 // here as well as in execute, without masking the original error.
 ready.catch(()=>{});
 const startupTimer=setTimeout(()=>fail(Error('Sensor archive worker startup timeout'),'startup-timeout'),90000);
 function fail(e,reason='child-unavailable'){
  if(stopped)return;lastReason=reason;stopped=true;clearTimeout(startupTimer);
  if(!readyState)rejectReady(e);
  for(const p of pending.values()){clearTimeout(p.timer);if(!p.expired)p.reject(e)}pending.clear();
  // Wait for the actual child to close before permitting a replacement.
  child.kill();
 }
 child.on('error',e=>fail(e));
 child.stdin.on('error',e=>fail(e));
 child.on('close',()=>{fail(Error('Sensor archive worker stopped'));markClosed()});
 const rl=createInterface({input:child.stdout,crlfDelay:Infinity});
 rl.on('line',line=>{
  if(stopped)return;
  let message;try{message=JSON.parse(line)}catch(e){fail(e,'invalid-worker-protocol');return}
  if(!readyState){
   if(message.type==='worker-startup'&&typeof message.stage==='string'&&Number.isFinite(message.elapsedMs)){
    onStartup?.(message);return;
   }
   if(message.type!=='worker-ready'||message.version!==2){fail(Error('Sensor archive worker readiness missing'),'invalid-worker-protocol');return}
   readyState=true;clearTimeout(startupTimer);resolveReady();return;
  }
  const p=pending.get(message.lane);if(!p||p.id!==message.id||!message.reply){fail(Error('Unexpected sensor archive response'),'invalid-worker-protocol');return}
  pending.delete(message.lane);clearTimeout(p.timer);if(!p.expired)p.resolve(message.reply);
 });
 async function execute(viewerId,meta,body){
  if(stopped||body.length>MAX_MEDIA_BYTES)throw Error('Sensor archive backpressure');
  await ready;
  const lane=mediaControl({meta})?'media':'ingest';if(stopped||pending.has(lane))throw Error('Sensor archive backpressure');
  const operation=lane==='media'?meta.type:meta?.type==='sample'?(meta.format==='f32le'?'pcm':'camera'):meta?.type==='register'?'register':meta?.type==='sensor-diagnostic'?'diagnostic':'other';
  const id=++serial;
  return new Promise((resolve,reject)=>{
   const p={id,resolve,reject,operation,expired:false,timer:null};
   p.timer=setTimeout(()=>{const detail={lane,operation,at:Date.now()};if(lane==='media'){p.expired=true;reject(Error('Sensor media control timeout'));onMediaTimeout?.(detail)}else {lastOperation=detail;fail(Error('Sensor archive worker timeout'),'timeout')}},15000);
   pending.set(lane,p);
   child.stdin.write(JSON.stringify({id,lane,viewerId,meta,body:Buffer.from(body).toString('base64')})+'\n',e=>{if(e)fail(e)});
  });
 }
 return {execute,ready,closed,failed:()=>stopped,reason:()=>lastReason,lastOperation:()=>lastOperation,close(){fail(Error('Sensor archive closed'),'closed');child.stdin.end()}};
}

// The paired publisher owns the WebSocket and controls. Only replace the
// failed child. Retry an interrupted immutable sample once with the exact
// original identity; never reissue arbitrary device actions.
export function localIngest(options){
 const {state}=options
 let current=null,stopped=false,restart=null,finish,attempt=0,errors=0,phase='starting',lastFailure=null,startupStage=null,startupElapsedMs=null,lastMediaTimeout=null
 const closed=new Promise(resolve=>finish=resolve)
 let publishing=Promise.resolve()
 function status(next,reason){
  phase=next
  if(reason){errors++;lastFailure={at:Date.now(),reason,...(current?.lastOperation()?{operation:current.lastOperation()}: {})}}
  const dest=join(state,'browser-ingest-worker-health.json'),tmp=dest+'.'+process.pid+'.tmp'
  const msg=JSON.stringify({at:Date.now(),pid:process.pid,phase,attempt,errors,lastFailure,lastMediaTimeout,startupStage,startupElapsedMs})
  publishing=publishing.then(()=>writeFile(tmp,msg)).then(()=>rename(tmp,dest)).catch(()=>{})
 }
 function start(){
  if(stopped)throw Error('Sensor ingestion closed')
  if(current)return current
  clearTimeout(restart);restart=null;attempt++
  startupStage=null;startupElapsedMs=null
  const worker=startArchiveWorker({...options,onStartup:m=>{if(current!==worker||stopped)return;startupStage=m.stage;startupElapsedMs=m.elapsedMs;status("starting")},onMediaTimeout:m=>{if(current===worker&&!stopped){lastMediaTimeout=m;status(phase)}}})
  current=worker;status('starting')
  worker.ready.then(()=>{if(current===worker&&!stopped)status("ready")},()=>{})
  worker.closed.then(()=>{
   if(stopped||current!==worker)return
   status('restarting',worker.reason());current=null
   // Wait for a new operation or automatically replay the durable backlog.
   restart=setTimeout(()=>{if(!stopped&&!current)start()},1000)
   restart.unref?.()
  })
  return worker
 }
 async function execute(viewerId,meta,body){
  const worker=start()
  let reply
  try{reply=await worker.execute(viewerId,meta,body)}
  catch(e){
   if(stopped||!worker.failed()||meta?.type!=='sample')throw e
   await worker.closed
   if(stopped)throw e
   if(current===worker){status('restarting',worker.reason());current=null}
   reply=await start().execute(viewerId,meta,body)
  }
  if(phase!=='ready'&&!stopped)status('ready')
  return reply
 }
 function close(){
  if(stopped)return
  stopped=true;clearTimeout(restart);current?.close();current=null
  status('closed');finish()
 }
 start();return {execute,closed,close}
}

export async function startSensorPublisher({url,ticket,admit,viewerKeys,execute,fastControl=null,WebSocketImpl=globalThis.WebSocket,onState=()=>{},timingState=null}){
 const auth=await ticket(),ws=new WebSocketImpl(url);ws.binaryType='arraybuffer';let chain=Promise.resolve(),queued=0;
 let windowAt=Date.now(),timing={},timingWrite=Promise.resolve(),depthMax={control:0,pcm:0,camera:0,media:0};
 // Aggregate timing only. Do not record request data, IDs or grants.
 const loop=timingState?monitorEventLoopDelay({resolution:20}):null;
 loop?.enable();
 let wire={high:0,waitMaxMs:0,authMaxMs:0},renewals={count:0,waitMaxMs:0,serviceMaxMs:0,matched:0,ready:0};
 function observeTiming(t){
  if(!timingState)return;
  if(t.renewal){renewals.count++;renewals.waitMaxMs=Math.max(renewals.waitMaxMs,t.waitMs);renewals.serviceMaxMs=Math.max(renewals.serviceMaxMs,t.serviceMs)}
  const k=t.class,m=timing[k]??={count:0,errors:0,waitSumMs:0,serviceSumMs:0,waitMaxMs:0,serviceMaxMs:0};
  m.count++;if(!t.ok)m.errors++;m.waitSumMs+=t.waitMs;m.serviceSumMs+=t.serviceMs;m.waitMaxMs=Math.max(m.waitMaxMs,t.waitMs);m.serviceMaxMs=Math.max(m.serviceMaxMs,t.serviceMs);
  for(const key of Object.keys(depthMax))depthMax[key]=Math.max(depthMax[key],t.depths[key]??0);
  const at=Date.now();if(at-windowAt<5000)return;
  const dest=join(timingState,'browser-ingest-queue-health.json'),tmp=dest+'.'+process.pid+'.tmp';
  const eventLoop=loop?.count?{p99Ms:loop.percentile(99)/1e6,maxMs:loop.max/1e6}:null;
  const summary=JSON.stringify({at,pid:process.pid,windowMs:at-windowAt,classes:timing,depthMax,eventLoop,wire,renewals});
  loop?.reset();wire={high:0,waitMaxMs:0,authMaxMs:0};renewals={count:0,waitMaxMs:0,serviceMaxMs:0,matched:0,ready:0};
  windowAt=at;timing={};depthMax={control:0,pcm:0,camera:0,media:0};
  timingWrite=timingWrite.then(()=>writeFile(tmp,summary)).then(()=>rename(tmp,dest)).catch(()=>{});
 }
 const scheduler=new SensorWorkQueue({execute:({viewerId,meta,body})=>execute(viewerId,meta,body),onTiming:observeTiming});
 const closed=new Promise(resolve=>ws.addEventListener('close',()=>{loop?.disable();scheduler.close();void fastControl?.close();onState('offline');resolve()}));ws.addEventListener('error',()=>ws.close());
 ws.addEventListener('message',e=>{if(queued>=32)return ws.close();queued++;const arrived=performance.now();wire.high=Math.max(wire.high,queued);chain=chain.then(async()=>{
 wire.waitMaxMs=Math.max(wire.waitMaxMs,performance.now()-arrived);
 if(typeof e.data==='string'){const m=JSON.parse(e.data);if(m.type==='ready'){onState('connected');return}if(m.type==='admit'){let a;try{a=await admit(m.input)}catch{};if(ws.readyState===1)ws.send(JSON.stringify({type:'admission',id:m.id,ok:!!a,...(a?{viewerId:a.viewerId}:{})}));return}return}
 const authStart=performance.now();
 const {id:viewerId,bytes}=unprefix(e.data),keys=await viewerKeys(viewerId);wire.authMaxMs=Math.max(wire.authMaxMs,performance.now()-authStart);if(!keys)return;let packet;
 try{packet=await openFrame(keys,bytes,'request','phone')}catch{return}
 // Authentication/decryption still follows wire order; queue only already
 // authorized plaintext work, never block parsing on a disk ACK. Correlation
 // IDs preserve independent response delivery and PCM arrival order.
 const work={viewerId,meta:packet.meta,body:packet.body};void (fastControl?.handles(work)?fastControl.submit(work):scheduler.submit(work)).catch(()=>({ok:false,error:'Local sensor archive backlog or unavailable'})).then(async receipt=>{
 const response=receipt?.meta??receipt;
 if(packet.meta.type==='video-status'&&response?.ok===true&&response.sourceId===packet.meta.sourceId&&response.epoch===packet.meta.epoch){
  renewals.matched++;if(response.inboundVideo?.ready===true)renewals.ready++
 }
 const sealed=await sealFrame(keys,packet.id,'response',receipt?.meta??receipt,receipt?.body??new Uint8Array());if(ws.readyState===1)ws.send(prefix(viewerId,sealed))}).catch(()=>ws.close());
 }).catch(()=>ws.close()).finally(()=>queued--)});
 await new Promise((resolve,reject)=>{const timer=setTimeout(()=>{ws.close();reject(Error('Sensor publisher timeout'))},5000);ws.addEventListener('open',()=>{clearTimeout(timer);ws.send(JSON.stringify({type:'auth',ticket:auth.ticket}));resolve()});ws.addEventListener('error',()=>{clearTimeout(timer);reject(Error('Sensor publisher unavailable'))})});
 return {close:()=>ws.close(),closed};
}




