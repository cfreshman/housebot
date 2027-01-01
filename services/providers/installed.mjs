import {createLocalHousebotProvider} from './local-owner.mjs'
import {createStationIntercomBridge} from '../../packages/providers/intercom.mjs'

// The station response also contains media, model history and local diagnostics.
// Project only the fields used by the current views. Never return the raw document.
const pick=(v,keys)=>Object.fromEntries(keys.filter(k=>v?.[k]!=null).map(k=>[k,v[k]]))
const list=x=>Array.isArray(x)?x:[]
const point=x=>Array.isArray(x)&&x.length===3&&x.every(Number.isFinite)
export function sensorHosts(hosts) {
 return list(hosts).map(h=>({...pick(h,['id','label','location']),
  endpoints:list(h.endpoints).map(e=>pick(e,['id','kind','label','status']))}))
}
export function displayRoom(r){
 const camera=c=>({
  ...pick(c,['id','displayName','status','position','orientation','observedAt','registrationStatus','relocating','inferenceMs','retained','offline']),
  frustum:pick(c.frustum,['origin','rays','corners']),
  videoHealth:pick(c.videoHealth,['watchdogState','lastFrameAt','plannedPause']),
  geometryStatus:pick(c.geometryStatus,['state','reason','validForWorldGeometry','streamFresh','poseFresh','invalidElapsedMs']),
  feed:pick(c.feed,['width','height','observedAt','transport'])
 })
 const room=r.room||{}
 const outlines=list(room.floor?.outlines||r.floor).filter(a=>Array.isArray(a)&&a.length>=3&&a.every(point))
 return {available:r.available===true,at:r.at??r.observedAt,
  room:{...pick(room,['coordinateFrame','units']),points:list(room.points).filter(point),floor:{outlines},
    walls:list(room.walls||r.walls).filter(w=>point(w.a)&&point(w.b)).map(w=>pick(w,['a','b','height','quality'])),
    visibilityEnvelope:{outline:list(room.visibilityEnvelope?.outline).filter(point)}},
  mapCameras:list(r.mapCameras).map(camera),cameras:list(r.cameras).map(camera),externalCameras:list(r.externalCameras).map(camera),
  liveCameras:list(r.liveCameras).map(c=>pick(c,['id','label','mode','rate','ready'])),
  sensorHosts:sensorHosts(r.sensorHosts),roomAssetAvailable:r.roomAssetAvailable===true,
  worldGeometry:pick(r.worldGeometry,['eligibleSources','totalSources','positionMode','positionSources','scaleMode'])}
}

function loopback(origin){
 const u=new URL(origin)
 if(u.hostname!=='127.0.0.1'||u.protocol!=='http:'||u.origin!==origin)throw Error('Use the installation’s exact HTTP loopback origin')
 return origin
}
export function installation({stationOrigin,intercomOrigin}={},harness=null) {
 const station=stationOrigin&&createLocalHousebotProvider({
   origin:loopback(stationOrigin),readExternalCameras:(_,room)=>room.externalCameras??[]
 })
 if(intercomOrigin)loopback(intercomOrigin)
 return {
   ...(station?{owner:request=>station(request),stats:true}:{}),
   ...(intercomOrigin?{async intercom(){
     const response=await fetch(intercomOrigin+'/intercom',{method:'POST',headers:{Accept:'application/json','Content-Type':'application/json'},
       body:JSON.stringify({action:'list'}),cache:'no-store',redirect:'error',signal:AbortSignal.timeout(10000)})
     if(!response.ok)throw Error('Intercom unavailable')
     const value=await response.json()
     if(typeof value.ready!=='boolean'||!Array.isArray(value.pending))throw Error('Missing status')
     return value
   }}:{}),
   ...(harness??{})
 }
}

// A deployment may supply the existing authenticated publisher instead of the local Station.
// The caller binds the owner’s session at the boundary. No operation comes from an arbitrary URL.
export function ownerViews(source){
 const {owner,roster,intercom}=source
 const info={room:!!owner,intercom:!!intercom||!!source.ownerIntercom,agents:!!roster,health:!!source.health,stats:!!source.stats,
   media:!!source.media,controls:!!source.control,inventory:!!source.inventory}
 async function read({view,input={}},ctx){
  if(!ctx.active())throw Error('Owner unavailable')
  const ask=(op,input={})=>owner({op,input},ctx)
  let value
  switch(view){
   case 'room': value=displayRoom(await ask('room'));break
   case 'stats':{
    if(!source.stats||!['taxonomy','series','events'].includes(input.kind))throw Error('Unsupported activity query')
    const request=pick(input,['kind','start','end','event','bucket','limit'])
    const r=await ask('stats',request)
    if(input.kind==='taxonomy')value={taxonomy:list(r.taxonomy).map(t=>pick(t,['type','label','meaning','measurement','availability']))}
    if(input.kind==='series')value={timezone:r.timezone,bins:list(r.bins).map(b=>pick(b,['startAt','endAt','label','confirmedCount','coverageStatus','coverageSampleCount']))}
    if(input.kind==='events')value={total:r.totalMatchingReports,events:list(r.events||r.records).map(e=>pick(e,['status','startAt','observedAt']))}
    break
   }
   case 'sensors': value=source.inventory?sensorHosts((await ask('sensor.names.inventory')).hosts)
     :sensorHosts((await ask('room')).sensorHosts);break
   case 'intercom': {
    const bridge=intercom??createStationIntercomBridge({provide:req=>ask(req.op,req.input),active:ctx.active})
    const result=await bridge({action:'list'})
    if(typeof result.ready!=='boolean'||!Array.isArray(result.pending))throw Error('Invalid intercom status')
    value={ready:result.ready,pending:result.pending,active:result.active??null,controls:result.controls??null}
    break
   }
   case 'health':{
    const h=await source.health()
    if(!h?.queue||!h.coordinator||!h.worker)throw Error('Controller status unavailable')
    value={at:h.at,state:h.state,coordinator:pick(h.coordinator,['state','model']),worker:pick(h.worker,['registered']),
      phone:pick(h.phone,['state','outbox']),queue:pick(h.queue,['running','queued','awaitingReview','needsInput','paused','failed','interrupted','blockedCheckpoints','waitingResearch']),
      receivers:list(h.receivers).map(r=>pick(r,['computer','state','seenSeconds','mode','version']))}
    break
   }
   case 'agents':{
    const r=await roster(ctx), members=Array.isArray(r)?r:r?.members
    if(!Array.isArray(members))throw Error('Agent roster unavailable')
    value=members.map(m=>pick(m,['key','name','role','host','model','busy','available','status','nativeStatus','requests','waiting','nativeObservedAt']))
    break
   }
   case 'media':
    if(!source.media||!['camera.stream.open','camera.stream.pull','camera.stream.close','camera.snapshot','room.asset.manifest','room.asset.chunk'].includes(input.op))throw Error('Media unavailable')
    value=await source.media({op:input.op,input:input.input},ctx)
    if(value?.bytes instanceof Uint8Array){
     const {bytes,...rest}=value
     value={...rest,base64:Buffer.from(bytes).toString('base64')}
    }
    break
   case 'control':
    if(!source.control)throw Error('Intercom control unavailable')
    value=await source.control(input,ctx)
    break
   default:throw Error('Unknown provider view')
  }
  if(!ctx.active())throw Error('Owner disconnected')
  return value
 }
 return {info,read}
}
