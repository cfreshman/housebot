import {readFile,readdir,stat} from 'node:fs/promises'
import {join} from 'node:path'
import {createHash} from 'node:crypto'
import {defaultArchive,validSha} from '../../Kiosk-2/core.mjs'
const sha=b=>createHash('sha256').update(b).digest('hex')
export function makeStationKiosk2(root=defaultArchive()){
 async function record(id){
  if(typeof id!=='string'||!validSha(id))return null
  try{
   const r=JSON.parse(await readFile(join(root,'records',id+'.json'),'utf8'))
   if(r.id!==id||r.provenance!=='viewer'||!validSha(r.sourceSha256)||!validSha(r.frameSha256)||
      !Number.isFinite(Date.parse(r.displayedAt))||typeof r.title!=='string'||!Number.isSafeInteger(r.bytes)||
      sha(JSON.stringify([r.sourceSha256,r.seed,r.frameSha256]))!==id)return null
   const file=join(root,'frames',r.frameSha256+'.png'),info=await stat(file)
   if(!info.isFile()||info.size!==r.bytes)return null
   return {id,title:r.title,displayedAt:r.displayedAt,width:r.width,height:r.height,frameSha256:r.frameSha256,bytes:r.bytes}
  }catch{return null}
 }
 async function catalogue(){
  let names;try{names=await readdir(join(root,'records'))}catch(e){if(e.code==='ENOENT')return [];throw e}
  return (await Promise.all(names.filter(n=>/^[0-9a-f]{64}\.json$/.test(n)).map(n=>record(n.slice(0,-5))))).filter(Boolean).sort((a,b)=>Date.parse(b.displayedAt)-Date.parse(a.displayedAt)||a.id.localeCompare(b.id))
 }
 async function frame(id){
  const r=await record(id);if(!r)return null
  try{const bytes=await readFile(join(root,'frames',r.frameSha256+'.png'))
   return bytes.length===r.bytes&&sha(bytes)===r.frameSha256&&bytes.subarray(0,8).equals(Buffer.from([137,80,78,71,13,10,26,10]))?{bytes,sha256:r.frameSha256}:null
  }catch{return null}
 }
 return {catalogue,frame}
}
