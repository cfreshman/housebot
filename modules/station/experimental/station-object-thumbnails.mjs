import {createHash,randomUUID} from 'node:crypto'
import {mkdir,readFile,writeFile,rename,unlink,access} from 'node:fs/promises'
import {spawn} from 'node:child_process'
import {dirname,join,resolve} from 'node:path'
import {homedir} from 'node:os'
import {validKiosk3DId,validHash} from '../../KioskArchive/kiosk3d-reader.mjs'
const sourceName='full-turntable.png',witnessName='turntable-verification.json',previewName='reconstruction/preview.png',previewWitness='glb-verification.json',metadataName='reconstruction/metadata.json',version='front0-webp-v1'
const hash=b=>createHash('sha256').update(b).digest('hex')
export function objectThumbnailReference(record){
 const source=record.files?.find(f=>f.name===sourceName)
 const witness=record.files?.find(f=>f.name===witnessName)
 if(source&&witness&&validHash(record.model?.sha256)&&validHash(source.sha256))return {modelSha256:record.model.sha256,sourceSha256:source.sha256}
 const preview=record.files?.find(f=>f.name===previewName);const verified=record.files?.some(f=>f.name===previewWitness);const metadata=record.files?.some(f=>f.name===metadataName);return preview&&verified&&metadata&&validHash(record.model?.sha256)&&validHash(preview.sha256)?{modelSha256:record.model.sha256,sourceSha256:preview.sha256,kind:'reconstruction-preview'}:null
}
async function bytes(archive,id,name){
 const a=await archive.artifact(id,name),chunks=[];for await(const part of a.stream())chunks.push(Buffer.from(part))
 return Buffer.concat(chunks)
}
function dimensions(png){
 if(png.length<24||!png.subarray(0,8).equals(Buffer.from([137,80,78,71,13,10,26,10]))||png.toString('ascii',12,16)!=='IHDR')throw Error('Invalid final-model contact sheet')
 const width=png.readUInt32BE(16),height=png.readUInt32BE(20)
 // Existing verified 12-frame contact sheet: four columns, three rows, 26px
 // labels. Crop the first 0-degree frame only, never the label or source art.
 const tile=width/4;if(!Number.isInteger(tile)||tile<1||height<tile*3||height>tile*3+120)throw Error('Unexpected turntable sheet layout')
 return tile
}
async function ffmpegPath(){
 const candidate=process.env.TH_STATION_FFMPEG||join(homedir(),'dev','ffmpeg','bin','ffmpeg.exe')
 try{await access(candidate);return candidate}catch{return 'ffmpeg'}
}
export async function renderThumbnail(png,{encode,preview=false}={}){
 const tile=preview?null:dimensions(png)
 if(encode)return encode(png,tile)
 const exe=await ffmpegPath()
 return new Promise((resolve,reject)=>{
  const child=spawn(exe,['-hide_banner','-loglevel','error','-f','image2pipe','-i','pipe:0','-vf',preview?'scale=320:320:force_original_aspect_ratio=decrease:flags=lanczos,pad=320:320:(ow-iw)/2:(oh-ih)/2:black':'crop='+tile+':'+tile+':0:0,scale=320:320:flags=lanczos','-frames:v','1','-c:v','libwebp','-quality','84','-f','webp','pipe:1'],{stdio:['pipe','pipe','pipe'],windowsHide:true})
  const chunks=[],errors=[]
  child.on('error',reject);child.stdout.on('data',v=>chunks.push(v));child.stderr.on('data',v=>errors.push(v));child.stdin.on('error',reject)
  child.on('close',code=>{if(code!==0)return reject(Error('Thumbnail encoding failed: '+Buffer.concat(errors).toString().slice(0,200)));resolve(Buffer.concat(chunks))})
  child.stdin.end(png)
 })
}
function webp(data){return data.length>=16&&data.toString('ascii',0,4)==='RIFF'&&data.toString('ascii',8,12)==='WEBP'}
export function makeStationThumbnails(archive,{root=join(dirname(archive.root),'kiosk3d-thumbnails'),encode,cachedReference,onThumbnail}={}){
 root=resolve(root);const pending=new Map();let queue=Promise.resolve()
 async function get(id,modelSha256,sourceSha256){
  if(!validKiosk3DId(id)||!validHash(modelSha256)||!validHash(sourceSha256))return null
  const key=modelSha256+'-'+sourceSha256+'-'+version,filename=join(root,key+'.webp');
  const reference=await cachedReference?.(id)
  const matches=reference?.ref?.modelSha256===modelSha256&&reference?.ref?.sourceSha256===sourceSha256
  const expected=matches?reference.sha256:null
  const ready=async()=>{const data=await readFile(filename).catch(()=>null);return data&&webp(data)&&(!expected||hash(data)===expected)?data:null}
  // A persistent reference is accepted only after exact current tar stat
  // identity and cache digest are confirmed. Actual member delivery is unchanged.
  if(matches&&expected){const cached=await ready();if(cached)return {bytes:cached,sha256:expected}}
  const record=await archive.read(id).catch(()=>null),ref=record&&objectThumbnailReference(record)
  if(!ref||ref.modelSha256!==modelSha256||ref.sourceSha256!==sourceSha256)return null
  const cached=await ready();if(cached){const digest=hash(cached);await onThumbnail?.(id,ref,digest);return {bytes:cached,sha256:digest}}
  if(!pending.has(key)){
   const work=queue.catch(()=>{}).then(async()=>{
    const existing=await ready();if(existing)return existing
    const preview=ref.kind==='reconstruction-preview'
    if(preview){const witness=JSON.parse((await bytes(archive,id,previewWitness)).toString('utf8'));const metadata=JSON.parse((await bytes(archive,id,metadataName)).toString('utf8'));if(witness.sha256!==modelSha256||typeof metadata.preview_renderer!=='string'||!metadata.preview_renderer||metadata.quality_verdict?.verdict!=='healthy'||!String(metadata.preview_path||'').replaceAll('\\','/').endsWith('/reconstruction/preview.png'))throw Error('No verified actual reconstruction preview')}
    else {const witness=JSON.parse((await bytes(archive,id,witnessName)).toString('utf8'));if(witness.glbSha256!==modelSha256||witness.angles?.[0]!==0)throw Error('Turntable does not witness requested model')}
    const png=await bytes(archive,id,preview?previewName:sourceName),data=await renderThumbnail(png,{encode,preview})
    if(!webp(data))throw Error('Invalid thumbnail image')
    await mkdir(root,{recursive:true});const temp=join(root,'.'+randomUUID()+'.webp')
    try{await writeFile(temp,data,{flag:'wx'});await rename(temp,filename)}finally{await unlink(temp).catch(()=>{})}
    return data
   });queue=work;pending.set(key,work);void work.finally(()=>pending.delete(key)).catch(()=>{})
  }
  try{const data=await pending.get(key),digest=hash(data);await onThumbnail?.(id,ref,digest);return {bytes:data,sha256:digest}}catch{return null}
 }
 return {get}
}
