import {readFile,lstat,readdir,mkdir,writeFile,rename,rm} from 'node:fs/promises'
import {existsSync} from 'node:fs'
import {join,resolve,dirname} from 'node:path'
import {fileURLToPath} from 'node:url'
import {createHash,randomUUID} from 'node:crypto'
const here=dirname(fileURLToPath(import.meta.url)),ID=/^[a-f0-9]{64}$/
export const sha=b=>createHash('sha256').update(b).digest('hex')
export const defaultRoot=()=>resolve(process.env.KIOSKSLIDE_ARCHIVE||(process.platform==='win32'&&existsSync('D:\\')?'D:\\turtle-hares\\kiosk-slide-archive':join(here,'..','work','kiosk-slide-archive')))
export function inspectHtml(bytes){
 const s=new TextDecoder('utf-8',{fatal:true}).decode(bytes)
 if(!s.trim()||!/<(?:!doctype\s+html|html(?:\s|>))/i.test(s))throw Error('Expected a complete self-contained HTML artwork')
 return s
}
export function inspectPng(b){
 if(b.length<33||!b.subarray(0,8).equals(Buffer.from([137,80,78,71,13,10,26,10]))||b.toString('ascii',12,16)!=='IHDR'||b.readUInt32BE(8)!==13||b.toString('ascii',b.length-8,b.length-4)!=='IEND')throw Error('Expected real rendered PNG preview')
 const width=b.readUInt32BE(16),height=b.readUInt32BE(20)
 if(!width||!height||width*9!==height*16)throw Error('Preview must be a 16:9 frame')
 return {width,height}
}
async function regular(file){const st=await lstat(file);if(!st.isFile()||st.isSymbolicLink())throw Error('Expected regular archive file');return st}
export function openSlideArchive(root=defaultRoot()){
 root=resolve(root);const cache=new Map()
 async function lookup(id){
  if(typeof id!=='string'||!ID.test(id))throw Error('Invalid artwork ID')
  const dir=join(root,id),d=await lstat(dir)
  if(!d.isDirectory()||d.isSymbolicLink())throw Error('Invalid archive directory')
  const names=['manifest.json','art.html','preview.png'],paths=names.map(n=>join(dir,n)),stats=await Promise.all(paths.map(regular))
  const key=stats.map(x=>[x.size,x.mtimeMs,x.ctimeMs].join('/')).join(':')
  const existing=cache.get(id);if(existing?.key===key)return existing.manifest
  const [mf,source,preview]=await Promise.all(paths.map(p=>readFile(p)))
  const m=JSON.parse(mf),dims=inspectPng(preview);inspectHtml(source)
  if(m.version!==1||m.kind!=='slide'||m.id!==id||m.sourceSha256!==id||sha(source)!==id||m.sourceBytes!==source.length||!ID.test(m.previewSha256)||sha(preview)!==m.previewSha256||m.previewBytes!==preview.length||m.width!==dims.width||m.height!==dims.height||typeof m.title!=='string'||!m.title.trim()||typeof m.completedAt!=='string'||!Number.isFinite(Date.parse(m.completedAt)))throw Error('Invalid immutable slide manifest')
  const manifest={id,title:m.title,completedAt:m.completedAt,sourceSha256:id,sourceBytes:source.length,previewSha256:m.previewSha256,previewBytes:preview.length,width:m.width,height:m.height}
  cache.set(id,{key,manifest});return manifest
 }
 async function catalogue(after=0){
  if(!Number.isSafeInteger(after)||after<0)throw Error('Invalid cutoff')
  const rows=[]
  const dirs=await readdir(root,{withFileTypes:true}).catch(e=>{if(e.code==='ENOENT')return [];throw e})
  for(const dir of dirs){if(!ID.test(dir.name)||!dir.isDirectory()||dir.isSymbolicLink())continue
   try{const r=await lookup(dir.name);if(Date.parse(r.completedAt)>after)rows.push(r)}catch{}
  }
  return rows.sort((a,b)=>Date.parse(a.completedAt)-Date.parse(b.completedAt)||a.id.localeCompare(b.id))
 }
 async function artifact(id,kind){
  const m=await lookup(id),f=kind==='source'?'art.html':kind==='preview'?'preview.png':null
  if(!f)throw Error('Invalid artifact')
  const bytes=await readFile(join(root,id,f)),digest=kind==='source'?m.sourceSha256:m.previewSha256
  if(sha(bytes)!==digest)throw Error('Artifact changed')
  return {bytes,sha256:digest}
 }
 async function publish(source,preview,title){
  if(typeof title!=='string'||!title.trim())throw Error('Expected artwork title')
  inspectHtml(source);const dims=inspectPng(preview),id=sha(source)
  await mkdir(root,{recursive:true})
  try{return {created:false,...await lookup(id)}}catch(e){if(e.code!=='ENOENT')throw e}
  const pending=join(root,'.pending-'+randomUUID()),final=join(root,id)
  await mkdir(pending)
  try{
   await writeFile(join(pending,'art.html'),source,{flag:'wx',flush:true})
   await writeFile(join(pending,'preview.png'),preview,{flag:'wx',flush:true})
   const m={version:1,kind:'slide',id,title:title.trim(),completedAt:new Date().toISOString(),sourceSha256:id,sourceBytes:source.length,previewSha256:sha(preview),previewBytes:preview.length,...dims}
   await writeFile(join(pending,'manifest.json'),JSON.stringify(m,null,2)+'\n',{flag:'wx',flush:true})
   try{await rename(pending,final)}catch(e){if(['EEXIST','EPERM','ENOTEMPTY'].includes(e.code))return {created:false,...await lookup(id)};throw e}
   return {created:true,...await lookup(id)}
  }finally{if(dirname(pending)===root&&pending.startsWith(join(root,'.pending-')))await rm(pending,{recursive:true,force:true})}
 }
 return {root,lookup,catalogue,artifact,publish}
}

