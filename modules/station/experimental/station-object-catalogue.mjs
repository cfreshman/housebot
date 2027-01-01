// Station-only derived metadata and thumbnail receipts. Raw archives are never
// altered. New/changed files use the full canonical verified archive reader.
import {createHash,randomUUID} from 'node:crypto'
import {readdir,stat,readFile,writeFile,rename,mkdir,unlink} from 'node:fs/promises'
import {dirname,join,resolve} from 'node:path'
import {validKiosk3DId,validHash} from '../../KioskArchive/kiosk3d-reader.mjs'
import {objectThumbnailReference} from './station-object-thumbnails.mjs'
const sha=bytes=>createHash('sha256').update(bytes).digest('hex')
const schema=1
const thumbnailVersion='front0-webp-v1'
const dateValue=x=>typeof x==='number'&&Number.isFinite(x)?x:Date.parse(x)||0
export function validWebp(bytes){
 return !!bytes&&bytes.length>=16&&bytes.toString('ascii',0,4)==='RIFF'&&bytes.toString('ascii',8,12)==='WEBP'&&bytes.readUInt32LE(4)+8===bytes.length
}
export function makeStationObjectCatalogue(archive,{root=join(dirname(archive.root),'kiosk3d-thumbnails','station-catalogue-v1'),thumbnailRoot=join(dirname(archive.root),'kiosk3d-thumbnails'),project}={}){
 root=resolve(root);const memory=new Map(),pending=new Map()
 const file=id=>join(archive.root,id,id+'-archive.tar')
 const sidecar=id=>join(root,id+'.json')
 async function key(id){if(!validKiosk3DId(id))return null
  try{const s=await stat(file(id),{bigint:true});if(!s.isFile())return null;return [s.dev,s.ino,s.size,s.mtimeNs,s.ctimeNs].map(String).join('/')}catch{return null}}
 const thumbPath=ref=>ref&&join(thumbnailRoot,ref.modelSha256+'-'+ref.sourceSha256+'-'+thumbnailVersion+'.webp')
 async function thumbDigest(ref){if(!ref)return null;const bytes=await readFile(thumbPath(ref)).catch(()=>null);return validWebp(bytes)?sha(bytes):null}
 function envelope(e){return {entry:e,sha256:sha(JSON.stringify(e))}}
 function valid(e,id,k){return !!e&&e.schema===schema&&e.id===id&&e.key===k&&e.record?.id===id&&e.card?.id===id&&validHash(e.record?.archive?.manifestSha256)&&(e.card.thumbnail?validHash(e.card.thumbnail.modelSha256)&&validHash(e.card.thumbnail.sourceSha256):e.thumbnailResolverVersion===2)&&(!e.thumbnailSha||validHash(e.thumbnailSha))}
 async function load(id,k){
  const m=memory.get(id);if(valid(m,id,k))return m
  try{const saved=JSON.parse(await readFile(sidecar(id),'utf8'));if(saved.sha256===sha(JSON.stringify(saved.entry))&&valid(saved.entry,id,k)){memory.set(id,saved.entry);return saved.entry}}catch{}
  return null
 }
 async function save(e){
  memory.set(e.id,e)
  const data=JSON.stringify(envelope(e))+'\n'
  try{await mkdir(root,{recursive:true});const final=sidecar(e.id),tmp=final+'.'+randomUUID()+'.tmp';try{await writeFile(tmp,data,{flag:'wx',flush:true});await rename(tmp,final)}finally{await unlink(tmp).catch(()=>{})}}
  catch{/* derived cache unavailable: verified record still usable */}
  return e
 }
 async function entry(id){
  const k=await key(id);if(!k)return null
  const cached=await load(id,k);if(cached)return cached
  const prior=pending.get(id);if(prior?.key===k)return prior.promise
  const promise=(async()=>{
   try{const record=await archive.read(id),ref=objectThumbnailReference(record),card=await project(record,ref)
    if(await key(id)!==k)return null
    // Only metadata needed by display/search is retained. Opening a model or
    // source still calls the canonical reader and verifies the actual member.
    const meta={id,name:record.name,caption:record.caption,idea:record.idea,prompt:record.prompt,reconstruction:record.reconstruction,at:record.at,model:record.model,archive:record.archive}
    return save({schema,id,key:k,record:meta,card,thumbnailResolverVersion:2,thumbnailSha:await thumbDigest(ref)})
   }catch{return null}
  })()
  pending.set(id,{key:k,promise});try{return await promise}finally{if(pending.get(id)?.promise===promise)pending.delete(id)}
 }
 async function entries(){
  let dirs;try{dirs=await readdir(archive.root,{withFileTypes:true})}catch(e){if(e.code==='ENOENT')return [];throw e}
  const rows=[]
  // Serial verify only previously unseen/changed archives, not every GLB on
  // every Station process start. Keep storage read pressure bounded.
  for(const d of dirs)if(d.isDirectory()&&validKiosk3DId(d.name)){const row=await entry(d.name);if(row)rows.push(row)}
  rows.sort((a,b)=>dateValue(b.card.at)-dateValue(a.card.at)||a.id.localeCompare(b.id));return rows
 }
 async function reference(id){const e=await entry(id);return e?{ref:e.card.thumbnail,sha256:e.thumbnailSha}:null}
 async function recordThumbnail(id,ref,digest){
  const e=await entry(id);if(!e||e.card.thumbnail?.modelSha256!==ref.modelSha256||e.card.thumbnail?.sourceSha256!==ref.sourceSha256||!validHash(digest)||e.thumbnailSha===digest)return
  if(await key(id)!==e.key)return;await save({...e,thumbnailSha:digest})
 }
 const semanticArchive={root:archive.root,list:async()=>({items:(await entries()).map(e=>({id:e.id})),invalid:[]}),read:async id=>{const e=await entry(id);if(!e)throw Error('Verified archive unavailable');return e.record}}
 return {entries,entry,reference,recordThumbnail,semanticArchive}
}
