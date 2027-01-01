// On-demand provider for the existing sampled JPEG and native PCM producers.
// This instance has no independent camera handle, audio device or archival service.
import {channel,decode,encode} from '../../packages/wire/identity.mjs'
import {openFrame,sealFrame} from '../../packages/devices/browser/sensor-protocol.mjs'
import {ingress} from '../scan/runtime.mjs'
import {hostId} from '../enrollment/profile.mjs'
import {spawnSync} from 'node:child_process'

export function verifyMediaPython(exe){
 const result=spawnSync(exe,['-B','-c','import av,cv2,numpy,scipy,pycolmap,PIL;print(pycolmap.__version__)'],{
   env:{...process.env,CUDA_VISIBLE_DEVICES:'-1',OPENBLAS_NUM_THREADS:'1',OMP_NUM_THREADS:'1'},
   timeout:60000,encoding:'utf8',windowsHide:true})
 if(result.status!==0)throw Error('Install services/scan/requirements.txt into the selected media Python environment.')
 return result.stdout.trim()
}

export async function browserProvider({folder,desk,registry,python,scan}){
 const key=await crypto.subtle.importKey('jwk',desk.privateKey,{name:'ECDH',namedCurve:'P-256'},false,['deriveBits'])
 const reader=ingress(python,folder)
 const latest=new Map(),keys=new Map(),stops=new Map()
 const fresh=v=>v&&Date.now()-v.at<=3500
 async function accept(g,input,active){
   if(!keys.has(g.viewerId))keys.set(g.viewerId,await channel({privateKey:key},g.pk,'pc',g.viewerId))
   const cryptoKeys=keys.get(g.viewerId)
   const {id,meta,body}=await openFrame(cryptoKeys,decode(input.frame),'request','phone')
   const cap=g.device?.capabilities?.find(c=>c.sourceId===meta.sourceId)
   if(!cap||meta.type!=='sample'||!active())throw Error('Unregistered source')
   const generation=stops.get(meta.sourceId)
   if(generation?.epoch===meta.epoch)throw Error('Source stopped')
   const r=await reader.send(g.viewerId,meta,body)
   if(!active()||!await registry.lookup(g.viewerId)||stops.get(meta.sourceId)!==generation)throw Error('Inactive sensor')
   const old=latest.get(meta.sourceId)
   if(!r.duplicate&&(!old||old.receipt.epoch!==r.epoch||old.receipt.sequence<r.sequence)){
    const frame={at:Date.now(),receipt:r,device:hostId(g.viewerId),bytes:r.kind==='camera'?Buffer.from(body):null}
    latest.set(meta.sourceId,frame)
    if(r.kind==='camera')void scan.locate(meta.sourceId,frame).catch(()=>{})
   }
   const {ok,type,sourceId,epoch,sequence,receivedAt,packetId,sha256,measurement,durability}=r
   return {frame:encode(await sealFrame(cryptoKeys,id,'response',{ok,type,sourceId,epoch,sequence,receivedAt,packetId,sha256,measurement,durability}))}
 }
 async function inventory(ctx){
   const devices=await registry.provide('devices.list',{},ctx)
   const candidate=await scan.current()
   return devices.filter(d=>d.scope==='housebot-sensor').map(d=>({
    id:d.id,label:d.name,roomHint:d.roomHint,
    endpoints:d.capabilities.map(c=>{
      const sample=latest.get(c.sourceId)
      const r=sample?.receipt,fit=scan.poses.get(c.sourceId)
      const matched=fit&&r&&fit.frameId===candidate?.model?.frameId&&fit.epoch===r.epoch&&fit.imageHash===r.sha256&&fresh(sample)
      return {id:c.sourceId,kind:c.kind,key:c.key,label:d.name+' · '+c.key,status:fresh(sample)?'live':sample?'stale':'registered',
       observedAt:r?.receivedAt,observationId:r?.observation?.observationId,measurement:r?.measurement,
       position:matched&&fit?.accepted?fit.position:null,
       fit:fit?.frameId&&fit.frameId===candidate?.model?.frameId?{...fit,current:!!matched}:null}
    })
   }))
 }
 async function owner({op,input},ctx){
   const hosts=await inventory(ctx)
   if(op==='sensor.names.inventory')return {hosts}
   const cameras=hosts.flatMap(h=>h.endpoints.filter(e=>e.kind==='camera'))
   if(op==='room')return {at:Date.now(),available:false,sensorHosts:hosts,
    cameras:cameras.map(e=>({id:e.id,displayName:e.label,status:e.status,observedAt:e.observedAt,
     registrationStatus:e.position?'Accepted in unscaled map':'Unknown',feed:{...e.measurement,observedAt:e.observedAt,transport:'Browser JPEG'}})),
    liveCameras:cameras.filter(e=>e.status==='live').map(e=>({id:e.id,label:e.label,mode:'preview',ready:true,rate:2}))}
   if(op==='camera.snapshot'){
    const source=cameras.find(c=>c.id===input.camera)
    const sample=source&&latest.get(source.id)
    if(!fresh(sample)||!sample.bytes)throw Error('No fresh registered frame')
    return {jpeg:sample.bytes.toString('base64'),sha256:sample.receipt.sha256,
      observedAt:sample.receipt.receivedAt,frameVersion:sample.receipt.packetId}
   }
   throw Error('Unavailable')
 }
 function stop(g,id){
  if(!g.device?.capabilities?.some(c=>c.sourceId===id))throw Error('Unregistered source')
  stops.set(id,{epoch:latest.get(id)?.receipt.epoch??stops.get(id)?.epoch})
  latest.delete(id);scan.forget(id)
  return {stopped:true}
 }
 return {owner,inventory,accept,stop,close(){latest.clear();reader.close();keys.clear();stops.clear()}}
}
