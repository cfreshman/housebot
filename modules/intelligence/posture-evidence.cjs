/* Compact local measurements only: pose from observed joints; no identity claims. */
const {join}=require('node:path')
const {readFileSync}=require('node:fs')
const parse=t=>typeof t==='string'?Date.parse(t):NaN
const near=(t,now,ms=1800)=>Number.isFinite(parse(t))&&now-parse(t)>=-500&&now-parse(t)<=ms
const finite=p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite)
const sub=(a,b)=>a.map((x,i)=>x-b[i]),len=a=>Math.hypot(...a)
const cos=(a,b)=>{const d=len(a)*len(b);return d>1e-8?Math.max(-1,Math.min(1,a.reduce((s,x,i)=>s+x*b[i],0)/d)):null}
const angle=(a,b)=>{const z=cos(a,b);return z===null?null:Math.round(Math.acos(z)*180/Math.PI)}
const vertical=a=>len(a)>1e-8?a[1]/len(a):null
const round=x=>Number.isFinite(x)?Math.round(x*100)/100:null
function posture(rig){
 const j=rig?.joints||{},joint=n=>{
  // Use original observed joint measurements, never held/display/predicted geometry.
  const s=rig?.jointStates?.[n]
  const state=typeof s==='string'?s:s?.state
  return finite(j[n])&&(!state||state==='observed'||state==='derived-observed'||state.startsWith('observed-'))?j[n]:null
 }
 const pelvis=joint('pelvis'),top=joint('neck')||joint('head'),torso=pelvis&&top?vertical(sub(top,pelvis)):null
 const legs=[],arms=[]
 for(const side of ['left','right']){
  const h=joint(side+'_leg_0'),k=joint(side+'_leg_1'),a=joint(side+'_leg_2')
  if(h&&k&&a){
   const thigh=sub(h,k),shin=sub(k,a),bend=angle(sub(h,k),sub(a,k))
   legs.push({side,thighVertical:round(vertical(thigh)),shinVertical:round(vertical(shin)),kneeAngleDeg:bend})
  }
  const sh=joint(side+'_0'),el=joint(side+'_1'),wr=joint(side+'_2')
  if(sh&&el){
   const upper=vertical(sub(el,sh)),bend=wr?angle(sub(sh,el),sub(wr,el)):null,dy=wr?vertical(sub(wr,sh)):null
   // Relative joint geometry, not a claimed activity or exact anatomical class.
   const label=dy!==null&&dy>.35?'hand raised above shoulder':upper!==null&&upper>.25?'upper arm raised':dy!==null&&dy<-.65?'arm downward':bend!==null&&bend<125?'arm bent':'arm position unclear'
   arms.push({side,label,elbowAngleDeg:bend})
  }
 }
 const upright=torso!==null&&torso>.68
 const stand=legs.filter(x=>x.thighVertical>.65&&x.shinVertical>.55&&x.kneeAngleDeg>=140)
 const sit=legs.filter(x=>Math.abs(x.thighVertical)<.48&&x.shinVertical>.55&&x.kneeAngleDeg>=55&&x.kneeAngleDeg<=140)
 const crouch=legs.filter(x=>x.thighVertical>.12&&x.thighVertical<.72&&x.kneeAngleDeg>=35&&x.kneeAngleDeg<130)
 const horizontal=legs.filter(x=>Math.abs(x.thighVertical)<.52&&Math.abs(x.shinVertical)<.55)
 let label='unclear',support=0
 if(upright&&stand.length===legs.length&&stand.length){label='standing-like';support=stand.length}
 else if(upright&&sit.length===legs.length&&sit.length){label='seated-like';support=sit.length}
 else if(upright&&crouch.length===legs.length&&crouch.length){label='crouched-like';support=crouch.length}
 else if(torso!==null&&Math.abs(torso)<.4&&horizontal.length===2){label='lying-like';support=2}
 else if(torso!==null&&torso>.35&&torso<=.68){label='torso leaning';support=1}
 const stereo=rig?.space==='room-absolute, two-view triangulated'
 const confidence=label==='unclear'?'insufficient':stereo&&support===2?'moderate':'low'
 return {label,confidence,torsoVertical:round(torso),lowerBodyEvidence:legs,arms,observedJointCount:Object.keys(j).filter(n=>joint(n)).length,method:'Geometry of original measured joints; labels estimated from gravity-relative limb angles, not a trained activity classifier.'}
}
function project(scene,world,now=Date.now(),source){
 const mapFresh=near(scene?.updatedAt,now),worldFresh=world?.worldEvidenceFresh===true&&near(world.asOf,now,2200)
 const rows=mapFresh?(scene.trackedPositions||[]).filter(q=>q.confirmed===true&&q.observationState==='observed'&&q.missedSeconds===0&&near(q.observedAt,now)&&finite(q.position)):[]
 const people=rows.map(q=>{
  const matched=worldFresh?(world.people||[]).find(p=>p.upstreamTrackId===q.trackId&&p.isCurrentlyObserved===true&&near(p.lastConfirmedAt,now)&&Math.abs(parse(p.lastConfirmedAt)-parse(q.observedAt))<1800):null
  const zone=matched&&(world.graph?.zones||[]).find(z=>z.id===matched.currentZoneId)
  const sources=[...new Set([q.source,...(Array.isArray(q.sources)?q.sources:[])].filter(x=>typeof x==='string'))]
  const usableRig=near(q.rigPose?.observedAt,now)&&['room-absolute, two-view triangulated','room-absolute, single-view provisional depth','body-relative, room-oriented, inferred monocular'].includes(q.rigPose?.space)
  const objects=worldFresh?(world.objectRegistry?.mapNodes||[]).filter(o=>o.state==='mapped-candidate'&&String(o.geometryStatus).startsWith('verified')&&finite(o.center)).map(o=>({label:o.label,id:o.id,horizontalDistanceMapUnits:round(Math.hypot(o.center[0]-q.position[0],o.center[2]-q.position[2]))})).sort((a,b)=>a.horizontalDistanceMapUnits-b.horizontalDistanceMapUnits):[]
  return {trackId:matched?.id??q.trackId,upstreamTrackId:q.trackId,observedAt:q.observedAt,observationState:'observed',observedFrom:sources,position:q.position.map(round),positionSpace:'room reconstruction units, not calibrated metres',localizationQuality:q.quality,coverageZone:zone?{id:zone.id,label:zone.label,note:'Potential ground camera coverage, not a semantic room boundary.'}:null,closestMeasuredMapObject:objects[0]??null,closestObjectNote:'Nearest among measured map candidates only, distance is not a calibrated metre or proof of room membership.',pose:usableRig?{...posture(q.rigPose),observedAt:q.rigPose.observedAt,space:q.rigPose.space}:null}
 })
 return {asOf:scene?.updatedAt??null,fresh:mapFresh,currentObservedTrackCount:rows.length,speakerAssociation:rows.length===1?'sole-current-observed-person; likely the speaker if they are within camera coverage, not verified identity':rows.length>1?'multiple observed people; no identity/speaker association':'no fresh confirmed person; current speaker location and posture unknown',
 people:source?people.filter(q=>q.observedFrom.includes(source)):people,note:'Only currently observed confirmed tracks and original fresh joint measurements. Predicted positions, historical tracks and identity are not current facts.'}
}
function readPostures(state,source,now=Date.now()){
 const read=n=>{try{return JSON.parse(readFileSync(join(state,n),'utf8').replace(/^\uFEFF/,''))}catch{return null}}
 const world=read('zone-world-state.json'),boundary=read('housebot-learning-boundary.json');
 if(world?.objectRegistry&&boundary?.schema===1&&Array.isArray(boundary.previousMapNodeIds)){
   const previous=new Set(boundary.previousMapNodeIds);
   world.objectRegistry.mapNodes=(world.objectRegistry.mapNodes||[]).filter(o=>!previous.has(o.id));
 }
 return project(read('station-room.json'),world,now,source)
}
module.exports={posture,project,readPostures}
