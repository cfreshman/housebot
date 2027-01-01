import {spawn} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {join,resolve} from 'node:path'
import {createInterface} from 'node:readline'
import {open,readFile,writeFile,mkdir,rename,readdir,unlink,mkdtemp,rmdir} from 'node:fs/promises'
import {createReadStream} from 'node:fs'
import {createRoomCaptureStore} from './room-capture-store.mjs'

const here=fileURLToPath(new URL('./',import.meta.url))
const read=async path=>JSON.parse(await readFile(path,'utf8'))
const maybe=async path=>{try{return await read(path)}catch(e){if(e.code!=='ENOENT')throw e;return null}}
const environment={...process.env,CUDA_VISIBLE_DEVICES:'-1',OMP_NUM_THREADS:'1',MKL_NUM_THREADS:'1',OPENBLAS_NUM_THREADS:'1'}
const spawnPython=(python,name,args,output='pipe')=>spawn(python,['-B',join(here,name),...args],{
  windowsHide:true,env:environment,stdio:['pipe',output,output==='pipe'?'ignore':output]})
function exited(child){
 return new Promise((ok,no)=>{
  child.once('error',no)
  child.once('close',code=>code===0?ok():no(Error('CPU worker exited '+code)))
 })
}

export function captureRuntime({folder,owner,python,threads=1}){
 const root=resolve(folder,'scans')
 const store=createRoomCaptureStore({root,owner})
 let processing=false,closed=false
 const queue=new Set()
 const dir=id=>join(root,id)
 const session=id=>join(dir(id),'session.json')
 const status=id=>join(dir(id),'reconstruction','process.json')
 async function schedule(id){
   queue.add(id)
   if(processing)return
   processing=true
   try{
    while(queue.size&&!closed){
     const next=queue.values().next().value
     queue.delete(next)
     const work=join(dir(next),'reconstruction')
     await mkdir(work,{recursive:true})
     if(await maybe(status(next)))continue
     const log=await open(join(work,'mapping.log'),'a',0o600)
     try{
      const child=spawnPython(python,'process.py',[dir(next),String(threads)],log.fd)
      child.stdin.end()
      await exited(child)
     }catch{
      const previous=await maybe(status(next))
      if(previous?.phase!=='failed')await writeFile(status(next),JSON.stringify({phase:'failed',reason:'Check the media runtime and mapping.log'}))
     }finally{await log.close()}
    }
   }finally{processing=false}
 }
 async function list(){
  await mkdir(root,{recursive:true})
  const all=[]
  for(const name of await readdir(root,{withFileTypes:true})){
    if(!name.isDirectory()||!(/^[0-9a-f-]{36}$/).test(name.name))continue
    const s=await maybe(session(name.name))
    if(!s||s.id!==name.name)continue
    const result=await maybe(status(s.id))
    all.push({id:s.id,created:s.created,finished:s.finished,bytes:s.bytes,
     phase:result?.phase??(s.phase==='saved'?(python?'queued':'needs-runtime'):s.phase),
     views:result?.views,pairs:result?.pairs,model:result?.model,reason:result?.reason})
  }
  return all.sort((a,b)=>b.created-a.created)
 }
 const current=async()=> (await list()).find(x=>x.phase==='candidate'&&x.model)
 async function capture(input,ctx){
  const ack=await store({input},ctx)
  if(input.action==='finish'&&ack.phase==='saved'&&python)void schedule(ack.id).catch(()=>{})
  return ack
 }
 async function load(){
  if(!python)return
  for(const scan of (await list()).reverse())if(scan.phase==='queued')void schedule(scan.id).catch(()=>{})
 }
 async function points({id}){
   const scan=(await list()).find(x=>x.id===id&&x.phase==='candidate')
   if(!scan)throw Error('No completed map candidate')
   const file=join(dir(scan.id),'reconstruction','points.ndjson')
   const values=[]
   for await(const line of createInterface({input:createReadStream(file)}))values.push(JSON.parse(line))
   return {frameId:scan.model.frameId,points:values}
 }
 // Called only by the separately authenticated browser ingress. One newest waiting
 // request per source. A new frame or a new map never inherits a prior fit.
 const pending=new Map(),poses=new Map(),epochs=new Map()
 let fitting=false
 async function locate(id,frame){
   if(!python||closed)return
   epochs.set(id,frame.receipt.epoch)
   pending.set(id,frame)
   if(fitting)return
   fitting=true
   try{
    while(pending.size&&!closed){
     const [source,item]=pending.entries().next().value
     pending.delete(source)
     const scan=await current()
     if(!scan)continue
     const last=poses.get(source)
     if(last&&last.imageHash===item.receipt.sha256&&last.frameId===scan.model.frameId&&last.epoch===item.receipt.epoch)continue
     const dest=await mkdtemp(join(root,'fit-')),path=join(dest,'frame.jpg')
     try{
       await writeFile(path,item.bytes,{mode:0o600})
       const child=spawnPython(python,'locate.py',[join(dir(scan.id),'reconstruction'),path])
       let text=''
       child.stdout.setEncoding('utf8');child.stdout.on('data',v=>text+=v);child.stdin.end()
       await exited(child)
       const fit=JSON.parse(text)
       if(!closed&&epochs.get(source)===item.receipt.epoch&&fit.imageHash===item.receipt.sha256&&fit.frameId===scan.model.frameId){
         poses.set(source,{...fit,epoch:item.receipt.epoch,sequence:item.receipt.sequence,observedAt:item.receipt.receivedAt})
       }
     }catch{poses.delete(source)}
     finally{await unlink(path).catch(()=>{});await rmdir(dest).catch(()=>{})}
    }
   }finally{fitting=false}
 }
 function forget(id){epochs.delete(id);pending.delete(id);poses.delete(id)}
 return {capture,list,load,current,points,locate,poses,forget,close(){closed=true;pending.clear();poses.clear();epochs.clear()}}
}

// Long-lived only after an opted-in device sends media. Serializing a private pipe
// preserves the original per-sample acknowledgement order.
export function ingress(python,folder){
 let child=null,lines,closed=false
 let tail=Promise.resolve()
 async function accept(viewerId,meta,body){
  if(closed)throw Error('Closed')
  if(!child){
   const p=child=spawnPython(python,'receiver.py',[folder])
   lines=createInterface({input:p.stdout})[Symbol.asyncIterator]()
   p.once('close',()=>{if(p===child)child=null})
   p.on('error',()=>{});p.stdin.on('error',()=>{})
  }
  const payload=JSON.stringify({viewerId,meta,data:Buffer.from(body).toString('base64')})
  child.stdin.write(payload+'\n')
  const {value,done}=await lines.next()
  if(done)throw Error('Browser ingress unavailable')
  const receipt=JSON.parse(value)
  if(receipt.ok!==true)throw Error('Unsupported sample')
  return receipt
 }
 return {send(...args){const next=tail.then(()=>accept(...args));tail=next.catch(()=>{});return next},
  close(){closed=true;child?.stdin.end()}}
}
