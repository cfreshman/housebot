// Owner RPC only. No public listener or new credentials. Acknowledgements follow a durable manifest.
import {mkdir,open,readFile,rename,statfs,lstat,unlink} from 'node:fs/promises'
import {join} from 'node:path'
import {createHash} from 'node:crypto'
import {performance} from 'node:perf_hooks'
const partSize=16384, sha=b=>createHash('sha256').update(b).digest('hex')
const check=v=>{if(!v)throw Error('Invalid room capture')}
const syncWrite=async(file,bytes,at=0,trim=true)=>{
 const f=await open(file,at===0&&trim?'w':'r+')
 try{
   for(let i=0;i<bytes.length;){const v=await f.write(bytes,i,bytes.length-i,at+i);check(v.bytesWritten);i+=v.bytesWritten}
   if(trim){await f.truncate(at+bytes.length);await f.sync()}
 }finally{await f.close()}
}
const atomic=async(file,json)=>{await syncWrite(file+'.pending',Buffer.from(JSON.stringify(json)));await rename(file+'.pending',file)}
async function existing(file){try{return JSON.parse(await readFile(file,'utf8'))}catch(e){if(e.code==='ENOENT')return null;throw e}}
import {makeDirect} from './room-direct.mjs'
import {validatePartialCapture} from './room-capture-partial.mjs'
export function createRoomCaptureStore({root,owner,spatial=null,authorized=async ctx=>ctx.active()}){
 const direct=makeDirect(),binary=Symbol('authenticated packet')
 const jobs=new Map(),partials=new Map()
 const removeExact=async(dir,name)=>{const path=join(dir,name);try{const info=await lstat(path);check(info.isFile()&&!info.isSymbolicLink());await unlink(path)}catch(e){if(e.code!=='ENOENT')throw e}}
 const removeOriginals=async(dir,video)=>{await removeExact(dir,'partial-original-'+video);await removeExact(dir,'partial-original-timeline.jsonl')}
 async function processPart(input,session,dir,file,op){
   const {seq,part,data,size,hash}=input
   check(Number.isSafeInteger(seq)&&seq>=0&&/^[a-f0-9]{64}$/.test(hash))
   if(seq===session.next-1&&hash===session.last)return {committed:true}
   check(seq===session.next&&session.phase==='receiving')
   const block=join(dir,'incoming.part')
   if(op==='piece'){
     check(Number.isSafeInteger(part)&&part>=0&&typeof data==='string'&&data.length<=21848&&/^[A-Za-z0-9+/]+=*$/.test(data))
     const raw=Buffer.from(data,'base64')
     check(raw.length>0&&raw.length<=partSize&&Number.isSafeInteger(size)&&size>0&&size<=partSize*64&&raw.length===Math.min(size-part*partSize,partSize))
     try{await syncWrite(block,raw,part*partSize,false)}catch(e){if(e.code!=='ENOENT')throw e;await syncWrite(block,Buffer.alloc(0));await syncWrite(block,raw,part*partSize,false)}
     return {piece:part}
   }
   check((op==='commit'||op===binary)&&Number.isSafeInteger(size)&&size>=4&&size<=partSize*64)
   const packet=op===binary?input.bytes:(await readFile(block)).subarray(0,size)
   check(packet.length===size&&sha(packet)===hash)
   const n=packet.readUInt32BE()
   check(n>0&&n<=size-4)
   const m=JSON.parse(packet.subarray(4,n+4).toString('utf8')),video=packet.subarray(n+4)
   check(m.seq===seq&&m.id===session.id&&Number.isFinite(m.mono)&&Number.isFinite(m.utc)&&Array.isArray(m.events))
   if(seq===0){
    const targets=m.events.find(r=>Array.isArray(r)&&r[0]==='open')?.[2]?.speakerCheck
    session.speakerCheck=Array.isArray(targets)?targets.filter(x=>typeof x==='string'&&x.length<=127):[]
   }
   const line=Buffer.from(JSON.stringify({record:m,boxUtcMs:Date.now(),offset:session.bytes,length:video.length,wireSha256:hash,sha256:sha(video)})+'\n')
   if(video.length)await syncWrite(join(dir,session.video),video,session.bytes)
   await syncWrite(join(dir,'timeline.jsonl'),line,session.indexBytes)
   session.bytes+=video.length;session.indexBytes+=line.length;session.next++;session.last=hash;session.updated=Date.now()
   await atomic(file,session)
   if(op!==binary)await syncWrite(block,Buffer.alloc(0))
   return {committed:true}
 }
 async function act(input,identity,active){
   const {id,action}=input,dir=join(root,id),file=join(dir,'session.json')
   const space=async()=>{const disk=await statfs(root);return disk.bavail*disk.bsize}
   if(action==='inventory')return spatial?await spatial.inventory():{devices:[]};
   if(action==='clock'){await mkdir(root,{recursive:true});return {version:1,free:await space()}}
   let s=await existing(file)
   if(action==='discard'){
     check(active());if(s)check(s.owner===identity&&['receiving','discarded'].includes(s.phase));
     direct.close(id,identity);spatial?.cancel(id);const partial=partials.get(id);if(partial){partial.controller.abort();await partial.promise.catch(()=>{});partials.delete(id)}
     if(!s||s.phase!=='discarded'){
       await mkdir(dir,{recursive:true});const now=Date.now();s={format:'housebot.room-capture.v1',owner:identity,id,phase:'discarded',created:s?.created??now,updated:now,discarded:now,next:0,bytes:0,indexBytes:0,last:null,reason:'owner-discarded-before-save'};await atomic(file,s);
     }
     for(const name of ['video.mp4','video.webm','timeline.jsonl','incoming.part','partial-video.mp4','partial-video.webm','partial-timeline.jsonl','partial-receipt.json','partial-original-video.mp4','partial-original-video.webm','partial-original-timeline.jsonl'])await removeExact(dir,name)
     return {id,phase:'discarded',bytes:0}
   }
   check(s?.phase!=='discarded');
   if(action==='interrupt'){if(s){check(s.owner===identity&&s.phase==='receiving'&&active());s.interruptedObserved=true;await atomic(file,s)}spatial?.cancel(id);return {id,interrupted:true,phase:'receiving'}}
   if(!s){
     check(action==='begin'&&typeof input.mime==='string'&&/^video\/(mp4|webm)(?:;.*)?$/i.test(input.mime)&&input.mime.length<192)
     check(active())
     await mkdir(dir,{recursive:true})
     s={format:'housebot.room-capture.v1',owner:identity,id,phase:'receiving',created:Date.now(),next:0,bytes:0,indexBytes:0,
         mime:input.mime,video:input.mime.toLowerCase().startsWith('video/mp4')?'video.mp4':'video.webm',timeline:'timeline.jsonl',exposureVerified:false,poseVerified:false}
     await atomic(file,s)
     if(spatial)await spatial.save(dir).catch(()=>{})
   }
   check(s.owner===identity&&active())
   if(spatial&&['speaker-prepare','speaker-send','speaker-result'].includes(action)){check(!s.interruptedObserved);return spatial.sample(input,s,dir,active)}
   let result={}
   if(action==='finish'){
     check(input.saveRequested===true);direct.close(id,identity);spatial?.cancel(id);
     if(s.phase==='interrupted'&&s.partial){check(input.interrupted===true&&input.next===s.partial.sourceNext&&input.bytes===s.partial.sourceBytes&&input.last===s.partial.sourceLast);await removeOriginals(dir,s.video);return {id,phase:'interrupted',bytes:s.bytes,sourceBytes:s.partial.sourceBytes,partialUsable:true}}
     check(input.next===s.next&&input.bytes===s.bytes&&s.bytes>0&&input.last===s.last);if(s.interruptedObserved)check(input.interrupted===true)
     if(s.phase==='receiving'){
       if(input.interrupted===true){
         check(input.partialWindow?.basis==='performance-monotonic'&&Number.isFinite(input.partialWindow.startMono)&&Number.isFinite(input.partialWindow.lastVideoMono)&&input.partialWindow.lastVideoMono>input.partialWindow.startMono);
         const key=JSON.stringify([s.next,s.bytes,s.last,input.partialWindow]);let job=partials.get(id);
         if(!job){const controller=new AbortController();job={key,controller,result:null};partials.set(id,job);job.promise=validatePartialCapture({dir,session:{...s},partialWindow:input.partialWindow,signal:controller.signal}).then(value=>{job.result=value},()=>{job.result={usable:false}});return {id,phase:'receiving',bytes:s.bytes,partialPending:true}}
         check(job.key===key);if(!job.result)return {id,phase:'receiving',bytes:s.bytes,partialPending:true};const out=job.result;partials.delete(id);if(!out.usable)return {id,phase:'receiving',bytes:s.bytes,partialUsable:false};
         check(active()&&s.phase==='receiving'&&['video.mp4','video.webm'].includes(s.video)&&out.videoPath===join(dir,'partial-'+s.video)&&out.timelinePath===join(dir,'partial-timeline.jsonl')&&out.receiptPath===join(dir,'partial-receipt.json')&&Number.isSafeInteger(out.bytes)&&out.bytes>0&&Number.isSafeInteger(out.next)&&out.next>0);
         const originalVideo=join(dir,s.video),originalTimeline=join(dir,'timeline.jsonl'),savedVideo=join(dir,'partial-original-'+s.video),savedTimeline=join(dir,'partial-original-timeline.jsonl');const ov=await lstat(out.videoPath),ot=await lstat(out.timelinePath);check(ov.isFile()&&!ov.isSymbolicLink()&&ov.size===out.bytes&&ot.isFile()&&!ot.isSymbolicLink()&&ot.size===out.indexBytes);
         const moves=[];const move=async(from,to)=>{await rename(from,to);moves.push([from,to])};const sourceBytes=s.bytes,sourceNext=s.next,sourceLast=s.last;
         try{await move(originalVideo,savedVideo);await move(originalTimeline,savedTimeline);await move(out.videoPath,originalVideo);await move(out.timelinePath,originalTimeline);const committed={...s,phase:'interrupted',finished:Date.now(),bytes:out.bytes,indexBytes:out.indexBytes,next:out.next,partial:{sourceBytes,sourceNext,sourceLast,receipt:'partial-receipt.json'}};await atomic(file,committed);s=committed}catch(e){for(const [from,to] of moves.reverse())await rename(to,from);throw e}
         await removeOriginals(dir,s.video);await removeExact(dir,'incoming.part');return {id,phase:'interrupted',bytes:s.bytes,sourceBytes,partialUsable:true}
       }
       s.phase='saved';s.finished=Date.now();await atomic(file,s)
     }
   }else if(action!=='begin')result=await processPart(input,s,dir,file,action)
   return {id,next:s.next,bytes:s.bytes,last:s.last,phase:s.phase,...result}
 }
 return async function handle({input},ctx){
   const arrived=Date.now(),mono=performance.now(),device=owner()
   check(device&&ctx.active()&&input&&typeof input.id==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(input.id))
   const identity=sha(JSON.stringify([device,ctx.viewerId??null]))
   if(['discard','interrupt'].includes(input.action))check(await authorized(ctx))
   if(input.action==='direct-open'||input.action==='direct-heartbeat'){
     const s=await existing(join(root,input.id,'session.json'))
     const allowed=async()=>ctx.active()&&owner()===device&&await authorized(ctx)
     check(s&&s.owner===identity&&s.phase==='receiving'&&await allowed())
     if(input.action==='direct-heartbeat')return {live:direct.heartbeat(input,identity),boxIn:arrived,boxOut:Date.now()}
     const result=await direct.open(input,identity,allowed,m=>handle({input:{id:input.id,action:binary,seq:m.seq,hash:m.hash,size:m.size,bytes:m.bytes}},ctx))
     return {...result,boxIn:arrived,boxOut:Date.now()}
   }
   const id=input.id,job=(jobs.get(id)||Promise.resolve()).catch(()=>{}).then(()=>act(input,identity,ctx.active))
   jobs.set(id,job)
   try{const out=await job;return {...out,boxIn:arrived,boxOut:Date.now(),boxElapsed:performance.now()-mono}}
   finally{if(jobs.get(id)===job)jobs.delete(id)}
 }
}

