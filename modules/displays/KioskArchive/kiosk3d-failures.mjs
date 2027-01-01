import {readFile,writeFile,readdir,mkdir,rename,rm} from 'node:fs/promises'
import {join,resolve,relative,sep} from 'node:path'
import {createHash,randomUUID} from 'node:crypto'
import {Readable} from 'node:stream'
const ids=/^run-[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/
const terminalPattern=/^(failed|[a-z0-9-]+-rejected)$/
const stagePattern=/^[a-z0-9-]+$/
const names=new Set(['viewset/guide.png','viewset/sheet.png','viewset/original-sheet.png','viewset/mirror-candidate-sheet.png','ming.png','opposite.png','reconstruction/paint-albedo-0.png','reconstruction/paint-albedo-1.png','reconstruction/paint-albedo-2.png','reconstruction/paint-albedo-3.png','reconstruction/preview.png','reconstruction/contact_sheet.png','full-turntable.png','thumbnail.jpg'])
const digest=b=>createHash('sha256').update(b).digest('hex')
const text=x=>typeof x==='string'?x:null
const score=x=>Number.isFinite(x)&&x>=0&&x<=1?x:null
const mime=n=>n==='thumbnail.jpg'?'image/jpeg':'image/png'
const recordName='failure.json'
const bodyMax=48*1024*1024 // bounded authenticated request; current visual assets are far smaller
export function openKiosk3DFailures(root=process.env.KIOSK3D_FAILURE_ROOT||'E:/turtle-hares/kiosk3d-failures'){
 root=resolve(root)
 const routeDir=id=>join(root,id)
 async function detail(id){
  if(!ids.test(id||''))return null
  try{const row=JSON.parse(await readFile(join(routeDir(id),recordName),'utf8'))
    return row.id===id&&row.status==='failed'?row:null
  }catch{return null}
 }
 async function catalogue(query=''){
  const list=await readdir(root,{withFileTypes:true}).catch(e=>{if(e.code==='ENOENT')return [];throw e}),out=[]
  for(const d of list){if(!d.isDirectory()||!ids.test(d.name))continue
   const r=await detail(d.name);if(!r)continue
   if(query&&![r.title,r.stage,r.terminal,r.id].some(x=>x?.toLocaleLowerCase().includes(query.toLocaleLowerCase())))continue
   out.push({id:r.id,title:r.title,at:r.at,failed:true,stage:r.stage,terminal:r.terminal,thumbnail:r.images.find(x=>x.name==='thumbnail.jpg')||null})
  }
  return out.sort((a,b)=>b.at-a.at)
 }
 async function media(id,name){
  if(!names.has(name))return null
  const row=await detail(id),meta=row?.images.find(x=>x.name===name)
  if(!meta)return null
  try{const bytes=await readFile(join(routeDir(id),name));if(bytes.length!==meta.bytes||digest(bytes)!==meta.sha256)return null
   return {...meta,mime:mime(name),stream:()=>Readable.from([bytes])}
  }catch{return null}
 }
 async function ingest(payload,rawSha){
  const p=payload
  if(p?.version!==1||p.status!=='failed'||!ids.test(p.id)||!terminalPattern.test(p.terminal)||!stagePattern.test(p.stage)||!text(p.title)||!Number.isSafeInteger(p.at)||p.at<=0||!Array.isArray(p.images))throw Error('Invalid failure metadata')
  const hasVersion=p.generationVersion!==undefined||p.promptSha256!==undefined
  if(hasVersion&&(!['image-first-mlx-pbr-v1','exact-view-repair-v1','measured-angle-v3','blocking-repair'].includes(p.generationVersion)||typeof p.promptSha256!=='string'||!/^[a-f0-9]{64}$/.test(p.promptSha256)))throw Error('Invalid generation version evidence')
  const prior=await detail(p.id)
  if(prior){if(prior.receiptSha256!==rawSha)throw Error('Receipt conflicts with immutable failure');return {ok:true,id:p.id,sha256:rawSha}}
  const images=[],seen=new Set(),buffers=new Map()
  for(const f of p.images){
   if(!names.has(f.name)||seen.has(f.name)||typeof f.data!=='string')throw Error('Invalid failure image')
   const b=Buffer.from(f.data,'base64');if(b.toString('base64')!==f.data||b.length!==f.bytes||digest(b)!==f.sha256)throw Error('Failure image digest mismatch')
   const ok=f.name==='thumbnail.jpg'?b.length>4&&b[0]===255&&b[1]===216&&b.at(-2)===255&&b.at(-1)===217:b.subarray(0,8).equals(Buffer.from([137,80,78,71,13,10,26,10]))
   if(!ok)throw Error('Invalid media type')
   seen.add(f.name);buffers.set(f.name,b);images.push({name:f.name,label:text(f.label)||f.name,bytes:b.length,sha256:f.sha256})
  }
  const review=p.review&&Array.isArray(p.review.layout)?{sheet:'viewset/sheet.png',model:text(p.review.model),threshold:score(p.review.threshold),layout:['front','right','back','left'].map(view=>{
   const s=p.review.layout.find(x=>x.view===view)||{}
   return {view,state:['pass','fail'].includes(s.state)?s.state:'unknown',expected:score(s.expected),sameOrientation:score(s.sameOrientation),...(score(s.mirrorExpected)!==null?{mirrorExpected:score(s.mirrorExpected)}:{}),...(s.mirrorCorrection==='horizontal-flip'&&['right','left'].includes(view)&&score(s.originalMirrorExpected)!==null&&seen.has('viewset/original-sheet.png')?{mirrorCorrection:s.mirrorCorrection,originalMirrorExpected:score(s.originalMirrorExpected)}:{}),historicalScore:score(s.historicalScore),selected:null}
  })}:null
  const row={id:p.id,title:p.title,status:'failed',failed:true,at:p.at,terminal:p.terminal,stage:p.stage,reason:text(p.reason),images,viewset:review&&seen.has(review.sheet)?review:null,
   legacyReview:Array.isArray(p.legacyReview)?p.legacyReview.filter(x=>['primary-review','opposite-review'].includes(x.stage)).map(x=>({stage:x.stage,errorProbability:score(x.errorProbability),sameImageProbability:score(x.sameImageProbability)})):[],receiptSha256:rawSha,...(hasVersion?{generationVersion:p.generationVersion,promptSha256:p.promptSha256}:{})}
  await mkdir(root,{recursive:true})
  const temp=join(root,'.pending-'+randomUUID()),target=routeDir(p.id)
  await mkdir(temp)
  try{
   for(const [name,b] of buffers){const file=join(temp,name);await mkdir(resolve(file,'..'),{recursive:true});await writeFile(file,b,{flag:'wx'})}
   await writeFile(join(temp,recordName),JSON.stringify(row)+'\n',{flag:'wx'})
   await rename(temp,target)
  }catch(e){const now=await detail(p.id);if(now?.receiptSha256!==rawSha)throw e}
  finally{const rel=relative(root,temp);if(rel.startsWith('.pending-')&&!rel.includes(sep))await rm(temp,{recursive:true,force:true})}
  return {ok:true,id:p.id,sha256:rawSha}
 }
 return {root,detail,catalogue,media,ingest}
}
export async function handleKiosk3DFailure(req,reply,store=openKiosk3DFailures()){
 const m=/^\/kiosk3d_failure\/(run-[a-f0-9-]+)$/.exec(req.url)
 if(!m)return false
 if(req.method!=='POST'||!ids.test(m[1])||req.headers['content-type']!=='application/json'){reply(405,{error:'Invalid failure request'});return true}
 const size=Number(req.headers['content-length'])
 if(!Number.isSafeInteger(size)||size<=0||size>bodyMax){reply(413,{error:'Invalid failure payload size'});return true}
 try{let count=0;const chunks=[];for await(const c of req){count+=c.length;if(count>size)throw Error();chunks.push(c)}if(count!==size)throw Error()
  const raw=Buffer.concat(chunks),sha=digest(raw),p=JSON.parse(raw)
  if(sha!==req.headers['x-archive-sha256']||p.id!==m[1])throw Error()
  reply(200,await store.ingest(p,sha))
 }catch{reply(422,{error:'Failure receipt rejected'})}
 return true
}

