import {open,stat,readFile} from 'node:fs/promises'
import {join,dirname} from 'node:path'
import {createHash} from 'node:crypto'
const CHUNK=1400000
export function createRoomAssetProvider({state,source,transform,floor,architecture,hybridDir,hybridMesh}){
 const original=source??join(state,'calibration','normal-light-20261227-2212','scan','splat-2560-15000','normal_room_14000.ply')
 const dir=hybridDir??join(dirname(state),'research','dream-priority-resume-20261228')
 const paths={transform:transform??join(state,'calibration','normal-light-20261227-2212','scan','final-preparation','normal-to-station-transform.json'),floor:floor??join(state,'calibration','floor-plane-experiment.json'),architecture:architecture??join(state,'calibration','normal-light-20261227-2212','scan','architectural-wireframe.json')}
 const files={original}
 for(const level of ['coarse','medium','full']){
  files[level+'.splat']=join(dir,level==='full'?'supported-candidate.ply':'candidate-room-'+level+'.ply')
  files[level+'.mesh']=level==='full'?(hybridMesh??join(state,'calibration','normal-light-20261227-2212','scan','dream-depth-mesh','measured-open-surface.ply')):join(dir,'candidate-mesh-'+level+'.ply')
  files[level+'.orientation']=join(dir,'candidate-orientation-'+level+'.bin')
 }
 const version=s=>s.size+'-'+s.mtimeMs
 const meta=async(key)=>{const s=await stat(files[key]);if(!s.isFile())throw Error('Missing measured room');return {key,size:s.size,version:version(s),chunkBytes:CHUNK}}
 async function manifest(input={}){
  const originalMeta=await meta('original'),data={};for(const [k,p] of Object.entries(paths)){try{const info=await stat(p);if(info.size>2000000)throw Error('Metadata too large');data[k]=JSON.parse(await readFile(p,'utf8'))}catch(e){if(k==='transform')throw e;data[k]=null}}
  if(input.variant!=='hybrid')return {format:'ply',...originalMeta,...data}
  const lod=JSON.parse(await readFile(join(dir,'progressive-lod-manifest.json'),'utf8'))
  const levels=[];for(const name of ['coarse','medium','full'])levels.push({name,assets:await Promise.all(['splat','mesh','orientation'].map(k=>meta(name+'.'+k)))})
  return {format:'hybrid-ply',levels,bounds:lod.bounds,...data}
 }
 async function chunk(input){
  const key=input.key??'original';if(!Object.hasOwn(files,key))throw Error('Invalid asset key')
  if(!Number.isSafeInteger(input.offset)||input.offset<0||input.offset%CHUNK!==0)throw Error('Invalid room offset')
  const h=await open(files[key],'r');try{const before=await h.stat();if(input.version!==version(before)||input.offset>=before.size)throw Error('Room changed')
   const bytes=Buffer.alloc(Math.min(CHUNK,before.size-input.offset)),r=await h.read(bytes,0,bytes.length,input.offset),after=await h.stat();if(r.bytesRead!==bytes.length||version(after)!==input.version)throw Error('Room changed')
   return {key,offset:input.offset,version:input.version,sha256:createHash('sha256').update(bytes).digest('hex'),bytes}
  }finally{await h.close()}
 }
 return {manifest,chunk}
}
