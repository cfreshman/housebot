import {recordingScopes} from './recording-scopes.mjs';
import {hostMeetingRoster} from './host-meeting-presentation.mjs';
import {createWarmHostCutoutWorker} from './warm-host-cutout-worker.mjs';
import {registeredCutoutSources} from './registered-cutout-sources.mjs';
import net from 'node:net';
import {randomBytes,timingSafeEqual} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
const local='http://127.0.0.1:18778',pipe=String.raw`\\.\pipe\housebot-intercom-kiosk-v1`;
const id=v=>typeof v==='string'&&v.length>0&&v.length<=160;
const files=new Map([['host-cutout-track.mjs','text/javascript'],['host-video-room.mjs','text/javascript'],['guest-drain.mjs','text/javascript'],['confirm-before-release.mjs','text/javascript'],['recording-finalize.mjs','text/javascript'],['kiosk-intercom-page.mjs','text/javascript'],['recording-stem-queue.mjs','text/javascript'],['intercom-host-sender.candidate.mjs','text/javascript'],['intercom-browser.candidate.mjs','text/javascript'],['intercom-playback-graph.mjs','text/javascript'],['intercom-stem.worklet.js','text/javascript'],['intercom-display.css','text/css'],['group-meeting-view.mjs','text/javascript'],['group-meeting-view.css','text/css'],['host-meeting-presentation.mjs','text/javascript'],['livekit-client.umd.js','text/javascript']]);
const safeEqual=(a,b)=>typeof a==='string'&&Buffer.byteLength(a)===Buffer.byteLength(b)&&timingSafeEqual(Buffer.from(a),Buffer.from(b));
export function createKioskIntercom({tokenFile,assets,pageFile,sdkFile,destinationId='box-hdmi',referenceSourceId,pipePath=pipe,localOrigin=local,openView,closeView,canPresent=()=>true,clock=Date.now}){
 if(!id(destinationId)||!id(referenceSourceId)||typeof openView!=='function'||typeof closeView!=='function')throw Error('Exact selected kiosk route required');
 const origin=new URL(localOrigin);if(origin.protocol!=='http:'||origin.hostname!=='127.0.0.1'||origin.pathname!=='/')throw Error('Loopback only');const token=readFileSync(tokenFile,'utf8').trim();if(!/^[a-f0-9]{64}$/i.test(token))throw Error('Local owner capability unavailable');
 let hostConfig=null,warmWorker=null;try{const v=JSON.parse(readFileSync(join(assets,'host-cutout-config.json'),'utf8'));if(v.enabled===true){hostConfig=v;warmWorker=createWarmHostCutoutWorker(v)}}catch{}
  const barrier=recordingScopes();
 // The owner preview shares the single warm model. A call always takes precedence.
 let debug=null;
 function closeDebug(){const old=debug;debug=null;old?.worker?.close()}
 function debugActive(p){if(debug!==p||call||closed||!connected)return false;const now=clock();for(const [id,until] of p.clients)if(now>=until)p.clients.delete(id);return p.clients.size>0}
 async function debugPull(m){if(!/^[a-f0-9-]{36}$/i.test(m.id||'')||!['full','face'].includes(m.mode)||!hostConfig)return{active:false};if(m.close===true){debug?.clients.delete(m.id);if(debug&&!debugActive(debug))closeDebug();return{active:false}}if(call){const p=call.hostWorker;return p?p.pull(Number.isSafeInteger(m.after)?m.after:-1):{active:true,frame:{type:'empty',generation:0}}}
  if(!debug||debug.mode!==m.mode||!debugActive(debug)){closeDebug();debug={mode:m.mode,clients:new Map(),worker:null,starting:null}}
  const p=debug;p.clients.set(m.id,clock()+7000);
  if(!p.worker){if(!p.starting)p.starting=(async()=>{if(!warmWorker||warmWorker.stats().exit!==null){warmWorker?.close();warmWorker=createWarmHostCutoutWorker(hostConfig)}const sources=await registeredCutoutSources(hostConfig);if(!debugActive(p))return;p.worker=warmWorker.start({sources,mode:p.mode,session:p,active:()=>debugActive(p)})})().finally(()=>{p.starting=null});await p.starting}
  return debugActive(p)&&p.worker?p.worker.pull(Number.isSafeInteger(m.after)?m.after:-1):{active:false}}
 let socket=null,buffer='',connected=false,closed=false,call=null,queue=[],retry=null,waiters=new Set(),serial=Promise.resolve(),heartbeat=null;
 const send=x=>{if(!connected||!socket||socket.destroyed||socket.writableLength>65536)return false;socket.write(JSON.stringify(x)+'\n');return true}
 const wake=()=>{for(const f of waiters)f();waiters.clear()};
 const key=x=>x?.sessionId+':'+x?.epoch;
 const recording=m=>{const r=m?.recording,ids=Array.isArray(r?.participantIds)?r.participantIds.filter(x=>typeof x==='string'&&x.length>0&&x.length<=160):[];return {mode:r?.mode==='group'?'group':'solo',participantIds:ids}};
 const presentation=m=>hostMeetingRoster(m.grant,m.presentation)?.participants.map(p=>({participantId:p.participantId}))||[];
 const validCall=m=>m?.type==='call'&&m.grant?.ok===true&&m.grant?.accepted===true&&m.grant?.role==='resident'&&id(m.grant.sessionId)&&Number.isSafeInteger(m.grant.epoch)&&m.grant.sessionId===m.admission?.sessionId&&m.grant.epoch===m.admission?.epoch&&id(m.admission.micId)&&Number.isSafeInteger(m.admission.micGeneration)&&['call-only','all-known'].includes(m.admission.policy);
 // The accepted call owns one existing warm worker. Prime it as soon as the
 // accepted video grant arrives, not when the browser finishes mounting. One
 // in-flight source lookup is shared by all concurrent pull requests.
 function stopCallCutout(c){if(!c)return;c.hostStarting=null;c.hostWorker?.close();c.hostWorker=null}
 function callCutoutAllowed(c){return call===c&&connected&&!!c.grant.hostVideo&&!!hostConfig&&['full','face'].includes(c.hostViewMode)}
 async function ensureCallCutout(c){
  if(!callCutoutAllowed(c))return null;if(c.hostWorker)return c.hostWorker;if(c.hostStarting)return c.hostStarting.promise;
  const job={mode:c.hostViewMode};c.hostStarting=job;
  job.promise=(async()=>{try{
   if(!warmWorker||warmWorker.stats().exit!==null){if(c.hostWarmRetried)return null;c.hostWarmRetried=true;warmWorker?.close();warmWorker=createWarmHostCutoutWorker(hostConfig)}
   const sources=await registeredCutoutSources(hostConfig);
   if(!callCutoutAllowed(c)||c.hostStarting!==job||c.hostViewMode!==job.mode)return null;
   c.hostWorker=warmWorker.start({sources,mode:job.mode,session:c.grant,active:x=>callCutoutAllowed(c)&&x.sessionId===c.grant.sessionId&&x.epoch===c.grant.epoch&&c.hostViewMode===job.mode});return c.hostWorker
  }finally{if(c.hostStarting===job)c.hostStarting=null}})();return job.promise
 }
 async function end(reason){const old=call;stopCallCutout(old);barrier.cancel(old);call=null;queue=[];wake();if(old){send({type:'receipt',sessionId:old.grant.sessionId,epoch:old.grant.epoch,receipt:{type:'kiosk-closed',reason}});if(old.responses?.size)await Promise.all([...old.responses]);await closeView(old.cookie).catch(()=>{})}}
 function dispatch(m){
  if(m.type==='ready'&&m.destinationId===destinationId&&m.referenceSourceId===referenceSourceId){connected=true;send({type:'state',ready:canPresent()||!!call});clearInterval(heartbeat);heartbeat=setInterval(()=>send({type:'state',ready:canPresent()||!!call,...(call?{sessionId:call.grant.sessionId,epoch:call.grant.epoch,phase:call.phase??'unavailable'}:{})}),1000);heartbeat.unref?.();return}
  if(!connected)return;
  if(m.type==='recording-committed'){barrier.accept(call,m);return}
  if(m.type==='finish-recording'&&call&&key(call.grant)===key(m)){
   call.finishId=m.id;wake();return
  }
  if(m.type==='call'&&validCall(m)&&m.destinationId===destinationId&&m.referenceSourceId===referenceSourceId){
   serial=serial.then(async()=>{if(closed||!connected)return;if(call&&key(call.grant)===key(m.grant)){call.grant=m.grant;call.admission=m.admission;const mode=['full','face','none'].includes(m.hostViewMode)?m.hostViewMode:'full';if(call.hostViewMode!==mode||!call.grant.hostVideo)stopCallCutout(call);call.hostViewMode=mode;call.recording=recording(m);call.presentation=presentation(m);void ensureCallCutout(call).catch(()=>{});wake();return}closeDebug();await end('session-changed');if(!canPresent()){send({type:'state',ready:true,sessionId:m.grant.sessionId,epoch:m.grant.epoch,phase:'unavailable'});return}
    const c={grant:m.grant,admission:m.admission,hostViewMode:['full','face','none'].includes(m.hostViewMode)?m.hostViewMode:'full',hostWorker:null,baseOutput:m.baseOutput==='rain-speaker'?'rain-speaker':null,recording:recording(m),presentation:presentation(m),cookie:randomBytes(32).toString('hex'),createdAt:clock()};call=c;void ensureCallCutout(c).catch(()=>{});try{await openView(c.cookie);send({type:'receipt',sessionId:c.grant.sessionId,epoch:c.grant.epoch,receipt:{type:'kiosk-page-open'}})}catch{await end('display-unavailable')}}).catch(()=>{});return
  }
  if(m.type==='room-end'&&call&&key(m)===key(call.grant)&&id(m.id)){call.roomEnd=m.id;wake();return}
  if(m.type==='end'&&call&&m.sessionId===call.grant.sessionId&&m.epoch===call.grant.epoch){serial=serial.then(()=>end('call-ended'));return}
  if(m.type==='pcm'&&call&&m.meta?.sessionId===call.grant.sessionId&&m.meta?.epoch===call.grant.epoch&&typeof m.pcm==='string'&&m.pcm.length===3416){if(queue.length>=2)queue.shift();queue.push({meta:m.meta,pcm:m.pcm,...(m.roomStamp?{roomStamp:m.roomStamp}:{})});wake()}
 }
 function start(){
  if(closed||socket)return;const s=net.createConnection(pipePath);socket=s;buffer='';let authTimer=setTimeout(()=>{if(!connected)s.destroy()},3000);s.setEncoding('utf8');
  s.on('connect',()=>s.write(JSON.stringify({type:'hello',token,destinationId})+'\n'));
  s.on('data',chunk=>{buffer+=chunk;let i;while((i=buffer.indexOf('\n'))>=0){if(i>262144){s.destroy();return}const line=buffer.slice(0,i);buffer=buffer.slice(i+1);try{dispatch(JSON.parse(line))}catch{s.destroy();return}}if(buffer.length>262144)s.destroy()});
  s.on('error',()=>{});s.on('close',()=>{clearTimeout(authTimer);if(socket!==s)return;socket=null;connected=false;clearInterval(heartbeat);heartbeat=null;serial=serial.then(()=>end('owner-link-lost'));if(!closed)retry=setTimeout(start,1000)});
 }
 function authorized(req){const cookie=(req.headers.cookie||'').split(';').map(s=>s.trim()).find(s=>s.startsWith('hb_kiosk_call='))?.slice(14);return !!call&&connected&&safeEqual(cookie,call.cookie)&&req.headers.host===origin.host&&['127.0.0.1','::ffff:127.0.0.1','::1'].includes(req.socket.remoteAddress)}
 const json=(res,v,status=200)=>{res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});res.end(JSON.stringify(v))};
 async function body(req){let n=0;const chunks=[];for await(const x of req){n+=x.length;if(n>32768)throw Error('bounded');chunks.push(x)}return JSON.parse(Buffer.concat(chunks))}
 async function handle(req,res){
  const u=new URL(req.url,origin);if(!u.pathname.startsWith('/intercom/'))return false;
  if(u.pathname==='/intercom/owner-cutout-preview'){
   if(req.method!=='POST'||req.headers.host!==origin.host||!['127.0.0.1','::ffff:127.0.0.1','::1'].includes(req.socket.remoteAddress)||!safeEqual(req.headers['x-housebot-owner-preview'],token)){res.writeHead(403,{'Cache-Control':'no-store'}).end();return true}
   try{json(res,await debugPull(await body(req)))}catch{json(res,{active:false},503)}return true
  }
  if(!authorized(req)){res.writeHead(403,{'Cache-Control':'no-store'}).end();return true}
  const c=call,f=u.pathname.slice('/intercom/'.length),method=req.method;
  if(method==='GET'&&f===''){
   let origin;try{const w=new URL(c.grant.audio.url);if(w.protocol!=='wss:'&&!(w.protocol==='ws:'&&w.hostname==='127.0.0.1'))throw Error();origin=w.origin}catch{res.writeHead(403).end();return true}
   res.writeHead(200,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self' "+origin+"; media-src 'self' blob:; worker-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",'Permissions-Policy':'camera=(), microphone=()','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff'});
   res.end('<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/intercom/intercom-display.css"><link rel="stylesheet" href="/intercom/group-meeting-view.css"><link rel="stylesheet" href="/intercom/kiosk-intercom.css"><script src="/intercom/livekit-client.umd.js" defer></script><script type="module" src="/intercom/kiosk-intercom-page.mjs"></script></head><body><main id="call"><p id="status" role="status">Connecting intercom...</p><button id="join" hidden>Join accepted call</button></main></body></html>');return true
  }
  if(method==='GET'&&f==='kiosk-intercom.css'){res.writeHead(200,{'Content-Type':'text/css','Cache-Control':'no-store'});res.end('html,body,#call{margin:0;width:100%;height:100%;background:black;color:white}#call{position:relative;display:grid;place-items:center;font:24px system-ui}#status,#join{z-index:21}#join[hidden]{display:none}');return true}
  if(method==='GET'&&files.has(f)){try{const path=f==='kiosk-intercom-page.mjs'?pageFile:f==='livekit-client.umd.js'?sdkFile:join(assets,f);const bytes=readFileSync(path);res.writeHead(200,{'Content-Type':files.get(f),'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});res.end(bytes)}catch{res.writeHead(404).end()}return true}
  if(req.headers.origin!==origin.origin||req.headers['x-housebot-intercom']!=='1'||method!=='POST'){res.writeHead(403).end();return true}
  try{
   if(f==='cutout-pull'){const m=await body(req);if(!callCutoutAllowed(c)){json(res,{active:false});return true}const worker=await ensureCallCutout(c);if(!worker||!callCutoutAllowed(c)||worker!==c.hostWorker){json(res,{active:false});return true}json(res,worker.pull(Number.isSafeInteger(m.after)?m.after:-1));return true}
    if(f==='state'){json(res,{active:true,grant:c.grant,admission:c.admission,destinationId,referenceSourceId,baseOutput:c.baseOutput,recording:c.recording,presentation:c.presentation,hostViewMode:c.hostViewMode});return true}
   if(f==='clock'){json(res,{utcMs:clock()});return true}
   if(f==='pull'){
    const {room}=await body(req);
    if(call!==c||!connected){json(res,{active:false},410);return true}
    if(room&&Array.isArray(room.ends)&&(!room.id||room.id===c.roomEnd)){
     const ends=room.ends.map(v=>({id:v?.id,endFrameExclusive:v?.endFrameExclusive}));
     if(ends.every(v=>id(v.id)&&Number.isSafeInteger(v.endFrameExclusive))&&send({type:'room-progress',sessionId:c.grant.sessionId,epoch:c.grant.epoch,id:room.id||null,ends})&&room.id)c.roomEnd=null
    }
    if(!queue.length&&!c.roomEnd&&!c.finishId)await new Promise(r=>{const done=()=>{clearTimeout(t);waiters.delete(done);r()};const t=setTimeout(done,120);waiters.add(done)});if(call!==c||!connected){json(res,{active:false},410);return true}json(res,{active:true,finishId:c.finishId,frame:queue.shift()??null,...(c.roomEnd?{roomEnd:c.roomEnd}:{})});return true}
   if(f==='finished-recording'){
    const m=await body(req);
    if(call!==c||!c.finishId||c.finishId!==m.id)throw Error('No current finish request');
    const accepted=send({type:'finished-recording',id:m.id,committed:m.committed===true,destinationId,sessionId:c.grant.sessionId,epoch:c.grant.epoch});
    c.finishId=null;json(res,{accepted});return true
   }
   if(f==='recording-barrier'){
    const m=await body(req);
    if(call!==c||c.phase!=='connected'||c.grant.sessionId!==m.sessionId||c.grant.epoch!==m.epoch||
       !c.recording?.participantIds?.includes(m.participantId))throw Error('Expired session');
    const replies=c.responses??=new Set();
    let release,id;
    const pending=new Promise(resolve=>{release=resolve});replies.add(pending);
    const settled=ok=>{
     if(!replies.delete(pending))return;
     clearTimeout(timer);
     if(id)send({type:'recording-receipt-written',id,destinationId,sessionId:c.grant.sessionId,epoch:c.grant.epoch,ok});
     release();
    };
    const timer=setTimeout(()=>settled(false),800);
    res.once('finish',()=>settled(true));res.once('close',()=>settled(false));
    const reply=await barrier.confirm(c,m,data=>{id=data.id;return send({...data,destinationId})},()=>connected&&call===c&&c.phase==='connected');
    if(!res.destroyed)json(res,reply);return true
   }
   if(f==='recording-stem'){const m=await body(req),h=m.meta;if(call!==c||barrier.sealed(c,h)||!['solo','group'].includes(c.recording?.mode)||!c.recording.participantIds.includes(h?.participantId)||h?.sessionId!==c.grant.sessionId||h?.epoch!==c.grant.epoch||h?.destinationId!==destinationId||h?.sourceRole!=='accepted-remote-recording-stem'||!Array.isArray(h?.tracks)||h.tracks.length!==1||h.tracks[0].participantId!==h.participantId||h.tracks[0].trackSid!==h.trackSid||typeof m.pcm!=='string'||m.pcm.length>22000)throw Error('recording stem binding');
    // Best effort, below ordinary live audio. Never let history traffic fill
    // the primary pipe backlog or block speaker/reference delivery.
    const accepted=socket?.writableLength<8192&&send({type:'recording-stem',meta:h,pcm:m.pcm});if(accepted)barrier.mark(c,h);json(res,{accepted});return true}
   if(f==='source'){const m=await body(req);if(call!==c||c.baseOutput!=='rain-speaker'||m.meta?.sessionId!==c.grant.sessionId||m.meta?.epoch!==c.grant.epoch||m.meta?.destinationId!==destinationId||m.meta?.sourceRole!=='accepted-remote-audio'||typeof m.pcm!=='string'||m.pcm.length>22000)throw Error('base source binding');json(res,{accepted:send({type:'source',meta:m.meta,pcm:m.pcm})});return true}
   if(f==='reference'){const m=await body(req);if(call!==c||c.baseOutput||m.meta?.sessionId!==c.grant.sessionId||m.meta?.epoch!==c.grant.epoch||m.meta?.destinationId!==destinationId||m.meta?.referenceSourceId!==referenceSourceId||typeof m.pcm!=='string'||m.pcm.length>22000)throw Error('reference binding');json(res,{accepted:send({type:'reference',meta:m.meta,pcm:m.pcm})});return true}
   if(f==='receipt'){const m=await body(req);if(call!==c||typeof m.type!=='string'||m.type.length>64)throw Error('receipt');if(m.type==='connected'||m.type==='waiting-gesture'||m.type==='unavailable'){c.phase=m.type;send({type:'state',ready:true,sessionId:c.grant.sessionId,epoch:c.grant.epoch,phase:m.type})}const fields={type:m.type};for(const k of ['frames','width','height','trackSid','participantId','remoteParticipantId','connection','reason'])if(typeof m[k]==='string'&&m[k].length<=160||Number.isFinite(m[k]))fields[k]=m[k];json(res,{accepted:send({type:'receipt',sessionId:c.grant.sessionId,epoch:c.grant.epoch,destinationId,receipt:fields})});return true}
  }catch{json(res,{accepted:false},400);return true}
  res.writeHead(404).end();return true
 }
 return {start,handle,active:()=>!!call,async suspend(){await serial;await end('view-changed')},async close(){closed=true;closeDebug();warmWorker?.close();clearTimeout(retry);clearInterval(heartbeat);socket?.destroy();await serial;await end('controller-closed')}}
}



