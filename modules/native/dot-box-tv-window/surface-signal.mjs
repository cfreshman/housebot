import {randomBytes,randomUUID,timingSafeEqual} from 'node:crypto';
import {writeFile,rename,appendFile} from 'node:fs/promises';
const src='kiosk-surface',localPort=/^http:\/\/127\.0\.0\.1:[0-9]{4,5}$/;
export function createSurfaceSignal({extensionId,whipOrigin,apiOrigin,registryFile,onError=()=>{}}){
 if(!/^[a-p]{32}$/.test(extensionId||'')||!localPort.test(whipOrigin)||!localPort.test(apiOrigin))throw Error('Explicit local media service and dedicated enrolled extension required');
 const extensionOrigin='chrome-extension://'+extensionId,eventFile=registryFile+'.events.jsonl';
 let armedUntil=0,armedManaged=false,token=null,session=null,queue=Promise.resolve(),closed=false;
 function serial(fn){const job=queue.then(fn);queue=job.catch(()=>{});return job}
 function event(kind,reason,s=session){void appendFile(eventFile,JSON.stringify({at:Date.now(),kind,reason:String(reason||'').slice(0,200),session:s?.id??null})+'\n').catch(()=>{})}
 function armEnrollment(ms=60000,managed=false){armedUntil=Date.now()+Math.min(ms,60000);armedManaged=managed===true;event('enrollment-armed',armedManaged?'owner approved managed dedicated action':'owner approved normal action');return {expiresAt:armedUntil,extensionOrigin}}
 function authorized(req){if(req.headers.origin!==extensionOrigin||!token)return false;const a=Buffer.from(String(req.headers.authorization||'')),b=Buffer.from('Bearer '+token);return a.length===b.length&&timingSafeEqual(a,b)}
 async function publish(doc){const tmp=registryFile+'.new';await writeFile(tmp,JSON.stringify({sourceId:src,...doc}),{mode:0o600});await rename(tmp,registryFile)}
 async function local(base,path,opts={}){return fetch(base+path,{...opts,redirect:'error',signal:AbortSignal.timeout(8000)})}
 async function stop(reason='controller shutdown'){
  const s=session;session=null;event('stopped',reason,s);
  if(s){await local(whipOrigin,s.location,{method:'DELETE'}).catch(()=>{});await local(apiOrigin,'/v3/config/paths/delete/'+s.path,{method:'DELETE'}).catch(()=>{})}
  await publish({ready:false,receivedAt:Date.now(),reason})
 }
 function respond(res,status,value){
  res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store','Access-Control-Allow-Origin':extensionOrigin,'Access-Control-Allow-Headers':'Authorization, Content-Type','Access-Control-Allow-Methods':'POST, OPTIONS'});res.end(status===204?undefined:JSON.stringify(value))
 }
 function document(s,ready,telemetry='encoder-heartbeat'){
  return {ready,path:s.path,session:s.id,receivedAt:Date.now(),...s.stats,kind:'display-surface',captureKind:'dedicated-tab-video',audio:false,telemetry}
 }
 async function mediaState(s){
  const r=await local(apiOrigin,'/v3/paths/get/'+s.path);
  if(!r.ok)return null;
  const a=await r.json();const bytes=a?.bytesReceived;
  const advanced=a?.ready===true&&Number.isFinite(bytes)&&bytes>(s.lastBytes??0);
  if(advanced){s.lastBytes=bytes;s.lastMediaAt=Date.now()}
  return {ready:a?.ready===true,advanced}
 }
 async function operation(m,res){
  if(closed)throw Error('Surface controller closing');
  if(m.type==='surface-publish-offer'){
   if(session)await stop('replaced by new publication');
   const sdp=m.sdp;if(typeof sdp!=='string'||sdp.length>14000||!sdp.startsWith('v=0')||!/a=sendonly/.test(sdp)||sdp.split(/\r?\n/).filter(x=>x.startsWith('m=')).length!==1||!sdp.includes('m=video '))throw Error('Only a video-only dedicated tab offer accepted');
   const mediaPath='browser-session-'+randomUUID().replaceAll('-',''),id=randomUUID();
   const add=await local(apiOrigin,'/v3/config/paths/add/'+mediaPath,{method:'POST',headers:{'Content-Type':'application/json'},body:'{"source":"publisher"}'});if(!add.ok)throw Error('Surface path creation rejected');
   try{const r=await local(whipOrigin,'/'+mediaPath+'/whip',{method:'POST',headers:{'Content-Type':'application/sdp'},body:sdp});if(r.status!==201)throw Error('Surface WHIP rejected');const u=new URL(r.headers.get('location')||'',whipOrigin+'/'+mediaPath+'/whip');if(u.origin!==whipOrigin||!u.pathname.startsWith('/'+mediaPath+'/whip/')||u.search||u.hash)throw Error('Invalid local WHIP response');
    const now=Date.now();session={id,path:mediaPath,location:u.pathname,at:now,lastMediaAt:now,lastBytes:0,stats:{framesEncoded:0}};event('opened','WHIP accepted',session);await publish(document(session,false));respond(res,200,{ok:true,session:id,sdp:await r.text()});
   }catch(e){await local(apiOrigin,'/v3/config/paths/delete/'+mediaPath,{method:'DELETE'}).catch(()=>{});session=null;throw e}return;
  }
  if(!session||m.session!==session.id)throw Error('Unknown surface session');
  if(m.type==='surface-publish-stop'){await stop(typeof m.reason==='string'?m.reason:'publisher explicit stop');respond(res,200,{ok:true});return}
  if(m.type==='surface-publish-status'){
   const s=session;
   if(!Number.isSafeInteger(m.framesEncoded)||m.framesEncoded<0||!Number.isSafeInteger(m.width)||m.width<1||m.width>8192||!Number.isSafeInteger(m.height)||m.height<1||m.height>8192)throw Error('Invalid encoder receipt');
   // Actual RTP byte advancement and encoder stats are distinct. Stale control
   // must never delete a path with advancing actual media.
   const media=await mediaState(s);
   s.at=Date.now();s.stats={width:m.width,height:m.height,framesEncoded:m.framesEncoded,encoderImplementation:typeof m.encoderImplementation==='string'?m.encoderImplementation.slice(0,160):null};
   const stalled=Date.now()-s.lastMediaAt>12000;
   const ready=media?.ready===true&&s.stats.framesEncoded>0&&Date.now()-s.lastMediaAt<10000;
   await publish(document(s,ready));respond(res,200,{ok:true,ready,mediaStalled:stalled});return;
  }
  throw Error('Unknown surface request');
 }
 async function handle(req,res){
  const path=new URL(req.url,'http://127.0.0.1:18778').pathname;if(!['/surface-signal','/surface-enroll'].includes(path))return false;
  if(req.headers.origin!==extensionOrigin){if(path==='/surface-enroll')event('enrollment-refused','extension origin missing or mismatched');res.writeHead(403).end();return true}
  if(req.method==='OPTIONS'){respond(res,204,{});return true}if(req.method!=='POST'){respond(res,405,{ok:false});return true}
  try{
   if(path==='/surface-enroll'){
    const parts=[];let size=0;for await(const c of req){size+=c.length;if(size>128)throw Error('Enrollment request oversized');parts.push(c)}const body=size?JSON.parse(Buffer.concat(parts).toString()):{};if(!body||typeof body!=='object'||Array.isArray(body)||Object.keys(body).some(k=>k!=='managed')||(Object.hasOwn(body,'managed')&&body.managed!==true))throw Error('Invalid enrollment request');await serial(async()=>{if(Date.now()>armedUntil||body.managed===true&&!armedManaged)throw Error('Owner enrollment not armed');armedUntil=0;armedManaged=false;token=randomBytes(32).toString('hex');event('enrollment-accepted','exact extension origin');respond(res,200,{ok:true,token,endpoint:'http://127.0.0.1:18778/surface-signal'})});return true;
   }
   if(!authorized(req))throw Error('Surface enrollment required');
   const chunks=[];let n=0;for await(const c of req){n+=c.length;if(n>32768)throw Error('Signal packet oversized');chunks.push(c)}const m=JSON.parse(Buffer.concat(chunks).toString());
   await serial(()=>operation(m,res));return true;
  }catch(e){event('signal-error',e.message);onError(e);if(!res.headersSent)respond(res,403,{ok:false,error:e.message});return true}
 }
 let supervising=false;
 const timer=setInterval(()=>{
  if(!session||supervising||closed||Date.now()-session.at<10000)return;supervising=true;
  void serial(async()=>{
   const s=session;if(!s||Date.now()-s.at<10000)return;
   try{
    const media=await mediaState(s);
    if(media?.ready===true&&media.advanced&&s.stats.framesEncoded>0){event('heartbeat-holdover','actual media ingress advancing',s);await publish(document(s,true,'media-ingress-holdover'));return}
    if(Date.now()-s.lastMediaAt>30000&&Date.now()-s.at>30000)await stop('publisher heartbeat and actual media ingress expired');
   }catch(e){event('supervisor-read-error',e.message,s)}
  }).finally(()=>{supervising=false})
 },2000);timer.unref();
 return {armEnrollment,handle,async close(){closed=true;clearInterval(timer);await serial(()=>stop())}};
}



