// Original Station isometric display transform. No metric inference.
export function projector(floor,wallVertices,cameras,yaw,pitch){
 const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity]
 const framing=[...floor,...wallVertices,...cameras.map(c=>c.position)]
 if(!framing.length)return null
  for(const p of framing)for(let i=0;i<3;i++){lo[i]=Math.min(lo[i],p[i]);hi[i]=Math.max(hi[i],p[i])}
  const center=lo.map((x,i)=>(x+hi[i])/2),c=Math.cos(yaw),n=Math.sin(yaw),cp=Math.cos(pitch),sp=Math.sin(pitch)
  const rotate=p=>{let x=p[0]-center[0],y=p[1]-center[1],z=p[2]-center[2],rx=x*c-z*n,rz=x*n+z*c;return [rx,-(y*cp-rz*sp),y*sp+rz*cp]}
  const projected=framing.map(rotate),xs=projected.map(p=>p[0]).sort((a,b)=>a-b),ys=projected.map(p=>p[1]).sort((a,b)=>a-b)
  const i=floor.length?0:Math.floor(xs.length*.015),j=xs.length-1-i,mx=(xs[i]+xs[j])/2,my=(ys[i]+ys[j])/2,scale=Math.min(540/Math.max(xs[j]-xs[i],1e-6),282/Math.max(ys[j]-ys[i],1e-6))
  const project=p=>{if(!p)return null;const [x,y,z]=rotate(p);return [320+(x-mx)*scale,174+(y-my)*scale,z]}
  project.directionLength=Math.max(.2,Math.max(...hi.map((h,i)=>h-lo[i]))*.19)
  return project
}
export function geometryDuration(ms){if(!Number.isFinite(ms))return '';const n=Math.max(0,Math.floor(ms/1000)),m=Math.floor(n/60),h=Math.floor(m/60);return h?h+'h '+m%60+'m':m?m+'m '+n%60+'s':n+'s'}
export function cameraGeometryLabel(c){
 const g=c.geometryStatus
 if(!g)return {text:'Geometry: unknown · registration evidence unavailable',valid:false}
 const duration=geometryDuration(g.invalidElapsedMs),elapsed=duration?' ≥'+duration:''
 const state=g.state==='valid'?(g.poseFresh===false?'Geometry registered · pose stale':'Geometry registered'):g.state==='pose-only'?'Pose-only':g.state==='inactive'?'Inactive':g.state==='unlocalized'?'Unlocalized':'Geometry unknown'
 const raw=g.reason||'registration not verified',reason=g.state==='valid'?'':/reference alignment unverified/i.test(raw)?'reference alignment':/acknowledgement/i.test(raw)?'registration pending':/deliberate lens trial/i.test(raw)?'lens trial':/background movement/i.test(raw)?'camera moved':/evidence stale/i.test(raw)?'stale evidence':raw
 return {text:state+(g.state==='valid'?'':elapsed+' · '+reason),valid:g.state==='valid'}
}
export function worldGeometryLabel(g){
 if(!g)return 'World geometry: unknown'
 const count=g.eligibleSources?.length??0,total=g.totalSources??0
 const ready=count>=2?'stereo ready':count===1?'single view ready':'no registered views'
 const positionSources=(g.positionSources||[]).filter(x=>typeof x==='string');const position={stereo:'stereo',single:'single-view '+(positionSources.length?'('+positionSources.join(', ')+')':'estimate'),mixed:'stereo + single-view estimates','not-observed':'awaiting position'}[g.positionMode]||'position unknown'
 const scale={'learned-body':'learned body scale',metric:'metric scale','unscaled-map':'unscaled map',mixed:'mixed scale'}[g.scaleMode]||'unknown scale'
 return 'Geometry '+count+'/'+total+' · '+ready+' · '+position+' · '+scale
}

const validVec=p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite)
export function frustumPath(cam,project,length){
 const f=cam.frustum;if(!f||!Array.isArray(f.rays)||f.rays.length<4||!validVec(f.origin))return false
 const origin=project(f.origin),boundary=f.rays.map(v=>validVec(v)?project(f.origin.map((x,i)=>x+v[i]*length)):null)
 if(!origin||!origin.slice(0,2).every(Number.isFinite)||boundary.some(p=>!p||!p.slice(0,2).every(Number.isFinite)))return false
 const outline='M'+boundary.map(p=>p.slice(0,2).join(',')).join('L')+'Z'+(f.corners||[]).map(i=>{const p=boundary[i];return p?'M'+origin.slice(0,2).join(',')+'L'+p.slice(0,2).join(','):''}).join('')
 return outline
}
export function sparsePath(all,project){
 const parts=[]
 for(let i=0;i<all.length;i++){const [x,y]=project(all[i]);parts.push('M'+x.toFixed(1)+' '+y.toFixed(1)+'h.8')}
 return parts.join('')
}
