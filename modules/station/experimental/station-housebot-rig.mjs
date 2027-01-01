const vec=p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite)
const positive=n=>Number.isFinite(n)&&n>0
const feet=['left_leg_2','left_leg_3','right_leg_2','right_leg_3']
const footIndex={27:'left_leg_2',28:'right_leg_2',29:'left_leg_3',30:'right_leg_3',31:'left_leg_3',32:'right_leg_3'}
export function roomRigPoints(track,room){
 const rig=track?.rigPose,j=rig?.joints,p=track?.position
 if(!j||!vec(p))return null
 if(['room-absolute, two-view triangulated','room-absolute, single-view provisional depth'].includes(rig.space)){const filtered=rig.filteredAt===rig.observedAt&&rig.displayJoints&&typeof rig.displayJoints==='object';const joints=Object.fromEntries(Object.entries(filtered?rig.displayJoints:j).filter(([,v])=>vec(v)));const stereo=rig.space==='room-absolute, two-view triangulated';return Object.keys(joints).length?{joints,factor:1,method:stereo?'stereo':'single-view',calibrated:stereo,learned:filtered&&rig.learnedBoneCount>0,filtered:!!filtered,jointStates:filtered?rig.jointStates||{}:{}}:null}
 if(rig?.space!=='body-relative, room-oriented, inferred monocular'||!j||!vec(p))return null
 const learned=positive(rig.roomScale)?rig.roomScale:null,metric=positive(rig.roomUnitsPerMeter)?rig.roomUnitsPerMeter:positive(room?.roomUnitsPerMeter)?room.roomUnitsPerMeter:null
 let factor=learned??metric,anchor,relative,method
 const normal=room?.floor?.plane?.normal,n=vec(normal)?Math.hypot(...normal):0
 if(positive(track.rootHeight)&&n>0&&factor){
   // Producer position is the pelvis's ground projection, rootHeight is
   // signed distance along the measured unit floor normal. Do not force feet
   // (which may be absent, seated or occluded) to the floor.
   anchor=p.map((v,i)=>v+normal[i]/n*track.rootHeight)
   relative=vec(j.pelvis)?j.pelvis:[0,0,0]
   method='root'
 }else{
   if(track.partialLocalization===true)return null
   const actual=feet.map(k=>j[k]).filter(vec)
   if(!actual.length)return null
   // Legacy full-body track: only actual supplied foot joints can anchor it.
   const named=Array.isArray(track.footLandmarks)?[...new Set(track.footLandmarks.map(k=>footIndex[k]).filter(Boolean))].map(k=>j[k]).filter(vec):[]
   const support=named.length?named:actual
   relative=[support.reduce((a,v)=>a+v[0],0)/support.length,Math.min(...actual.map(v=>v[1])),support.reduce((a,v)=>a+v[2],0)/support.length]
   if(!factor){const heights=(room?.walls||[]).map(w=>w.height).filter(positive).sort((a,b)=>a-b),estimate=heights[Math.floor(heights.length/2)];factor=positive(estimate)?estimate/2.5:1}
   anchor=p;method='legacy-feet'
 }
 const joints=Object.fromEntries(Object.entries(j).filter(([,v])=>vec(v)).map(([k,v])=>[k,v.map((x,i)=>anchor[i]+(x-relative[i])*factor)]))
 return Object.keys(joints).length?{joints,factor,method,calibrated:!!metric,learned:!!learned}:null
}
