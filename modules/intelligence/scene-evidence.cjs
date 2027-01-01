/* Structured measured room snapshot. No camera frame bytes, guessed walls, or invented identities. */
const {readFileSync}=require('node:fs')
const {join}=require('node:path')
const {project}=require('./posture-evidence.cjs')
const finite3=p=>Array.isArray(p)&&p.length>=3&&p.slice(0,3).every(Number.isFinite)
const rounded=x=>Math.round(x*1000)/1000
const v3=p=>finite3(p)?p.slice(0,3).map(rounded):null
const vectors=a=>(Array.isArray(a)?a:[]).map(v3).filter(Boolean)
const near=(stamp,now,ms=2000)=>{let t=Date.parse(stamp);return Number.isFinite(t)&&now-t>=-500&&now-t<=ms}
const allowedState=s=>!s||s==='observed'||s==='derived-observed'||typeof s==='string'&&s.startsWith('observed-')
function sceneEvidence(scene,world,geometry,now=Date.now()){
 const current=project(scene,world,now)
 const fresh=current.fresh,worldFresh=world?.worldEvidenceFresh===true&&near(world.asOf,now,2200)
 const byId=new Map((scene?.trackedPositions||[]).map(q=>[q.trackId,q]))
 const people=current.people.map(q=>{
  const body=byId.get(q.upstreamTrackId),rig=q.pose?body?.rigPose:null
  const jointPositions={}
  if(rig)for(const [k,v] of Object.entries(rig.joints||{})){
   const s=rig.jointStates?.[k],state=typeof s==='string'?s:s?.state
   if(finite3(v)&&allowedState(state))jointPositions[k]=v3(v)
  }
  return {...q,pose:q.pose?{...q.pose,jointsObserved:jointPositions,jointSpace:rig.space,
   jointNote:'Original currently observed accepted joint measurements only; not display holds or extrapolated motion.'}:null}
 })
 const structure=geometry?.coordinateFrame==='station-display'?{
  coordinateFrame:geometry.coordinateFrame,units:geometry.units,status:geometry.status,method:geometry.method,
  floorPolygon:vectors(geometry.floorPolygon),ceilingPolygon:vectors(geometry.ceilingPolygon),
  walls:(geometry.walls||[]).map(w=>({id:w.id,status:w.status,kind:w.kind,confidence:w.confidence,floorA:v3(w.floorA),floorB:v3(w.floorB),ceilingA:v3(w.ceilingA),ceilingB:v3(w.ceilingB)})),
  portals:(geometry.portals||[]).map(p=>({id:p.id,label:p.label,kind:p.kind,status:p.status,confidence:p.confidence,wallId:p.wallId,corners:vectors(p.corners),observedState:p.observedState,associationStatus:p.associationStatus})),
  note:'Existing mapped structural envelope, supported and inferred segments explicitly distinguished. Not an independently surveyed or always current map.'
 }:null
 const cameras=(scene?.cameras||[]).map(c=>{
  const moving=/moved|re-localiz/i.test(c.status||'')
  return {id:c.id,status:c.status,position:v3(c.position),orientationCameraToRoomXYZW:Array.isArray(c.orientation)&&c.orientation.length===4&&c.orientation.every(Number.isFinite)?c.orientation.map(rounded):null,calibratedRegistration:c.registeredPoints??null,
    currentEstimate:fresh&&!moving&&finite3(c.position),motion:{status:c.motion?.status??null,observedAt:c.motion?.observedAt??null},orientationConvention:'Quaternion xyzw, camera local +Z forward and +Y down, room +Y up. Provisional calibration.'}
 })
 const mapped=(geometry?.objects||[]).filter(o=>String(o.status).startsWith('verified')&&finite3(o.anchor)).map(o=>{
  const outline=vectors(o.outline),sample=outline.length?outline:vectors(o.surfacePoints)
  const bounds=sample.length?{min:[0,1,2].map(j=>Math.min(...sample.map(p=>p[j]))),max:[0,1,2].map(j=>Math.max(...sample.map(p=>p[j])))}:null
  return {id:o.id,label:o.label,status:o.status,anchor:v3(o.anchor),outline:outline.length?outline:undefined,boundsMeasuredSamples:bounds,method:o.method,
  fitViewCount:Array.isArray(o.identityEvidence?.fitViews)?o.identityEvidence.fitViews.length:null,
  heldoutViewCount:Array.isArray(o.identityEvidence?.heldoutViews)?o.identityEvidence.heldoutViews.length:null,
  note:'Measured mapped candidate. Sample bounds are not guaranteed full object extent or fresh current presence.'}
 })
 const registry=world?.objectRegistry||{}
 const detections=worldFresh?(registry.tracks||[]).filter(t=>['observed-2d','propagated-2d'].includes(t.state)&&near(t.lastSeenAt,now)&&Array.isArray(t.currentBboxNormalized)).map(t=>({
  id:t.id,source:t.source,label:t.label,confidence:t.confidence,state:t.state,observedAt:t.lastSeenAt,
  lastModelObservedAt:t.lastModelObservedAt,bboxNormalized:t.currentBboxNormalized,provenance:t.provenance
 })):[]
 const seen=new Set(detections.map(d=>d.id)),mapIds=new Set(mapped.map(d=>d.id))
 const associations=worldFresh?(registry.relations||[]).filter(x=>x.kind==='map-reprojection-association'&&x.state==='reprojection-supported'&&x.currentlyObserved===true&&seen.has(x.sourceObjectId)&&mapIds.has(x.mapObjectId)).map(x=>({sourceObjectId:x.sourceObjectId,mapObjectId:x.mapObjectId,state:x.state,medianIoU:x.medianIoU,modelObservedFrames:x.modelObservedFrames,lastObservedAt:x.lastObservedAt})):[]
 return {asOf:scene?.updatedAt??null,sceneFresh:fresh,worldFresh,geometry:structure,cameras,
 people,currentObservedPeople:current.currentObservedTrackCount,speakerAssociation:current.speakerAssociation,
 mappedObjects:mapped,currentObjectDetections:detections,objectAssociations:associations,
 note:'Room-aligned geometric evidence, no personal identity, raw frames, predicted person poses or unmeasured 3D detections. The speaker is not authenticated by a camera track.'}
}
function readScene(state,now=Date.now()){
 const read=p=>{try{return JSON.parse(readFileSync(join(state,p),'utf8').replace(/^\uFEFF/,''))}catch{return null}}
 const geometry=read('calibration/normal-light-20261227-2212/scan/architectural-wireframe.json');
 const boundary=read('housebot-learning-boundary.json');
 // Geometry and lens calibration survive a learning reset. Labels baked
 // into that earlier reconstruction do not seed the new semantic catalog.
 if(geometry&&boundary?.schema===1&&Array.isArray(boundary.previousMapNodeIds)){
   const previous=new Set(boundary.previousMapNodeIds);
   geometry.objects=(geometry.objects||[]).filter(o=>!previous.has(o.id));
 }
 return sceneEvidence(read('station-room.json'),read('zone-world-state.json'),geometry,now)
}
module.exports={sceneEvidence,readScene}
