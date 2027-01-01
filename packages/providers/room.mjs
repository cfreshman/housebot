import {projector,cameraGeometryLabel,worldGeometryLabel,frustumPath,sparsePath} from './station-geometry.mjs'
import {esc} from '../ui/components.mjs'
const valid=p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite)
const retained=c=>c.offline===true||c.retained===true||['offline','stale','inactive','disconnected'].includes(c.status)
export function camerasOf(r){
 const rows=new Map()
 for(const c of [...r.cameras,...r.externalCameras])if(c.id)rows.set(c.id,{...rows.get(c.id),...c})
 for(const live of r.liveCameras)if(live.id)rows.set(live.id,{...rows.get(live.id),id:live.id,live})
 return [...rows.values()].map(c=>({...c,label:c.live?.label||c.displayName||c.id,lastKnown:retained(c),geometry:cameraGeometryLabel(c)}))
}
// Keep the real camera centers and ray geometry fixed. Fit labels in the
// 640 × 350 SVG using the known 18px Noto Sans Mono advance and text halo.
function cameraLabels(pins,project){
 const centers=pins.map(c=>project(c.position))
 const occupied=centers.map(([x,y])=>[x-9,y-9,x+9,y+9])
 return centers.map(([x,y],i)=>{
  const c=pins[i],name=c.label+(retained(c)?' · last known':'')
  const half=Math.min(312,[...name].length*5.5+5)
  const cx=Math.min(636-half,Math.max(4+half,x))
  const width=half===312?' textLength="610" lengthAdjust="spacingAndGlyphs"':''
  for(let step=0;step<350;step+=27)for(const baseline of [y-15-step,y+27+step]){
   const box=[cx-half,baseline-18,cx+half,baseline+6]
   if(box[1]<2||box[3]>348||occupied.some(([a,b,u,v])=>
       a<box[2]&&box[0]<u&&b<box[3]&&box[1]<v))continue
   occupied.push(box)
   return `<text x="${cx}" y="${baseline}" text-anchor="middle"${width}>${esc(name)}</text>`
  }
  // The complete name remains in the accessible title and the source list.
  return ''
 })
}
export function mapView(r,turn=0,showPins=true){
 if(!r.available)return '<p class="blank">The room provider has no current geometry.</p>'
 const room=r.room,envelope=room.visibilityEnvelope.outline
 const outlines=envelope.length>=3?[envelope]:room.floor.outlines
 if(!outlines.length)return '<p class="blank">Waiting for a measured floor outline.</p>'
 const sources=camerasOf(r)
 const pinSource=r.mapCameras?.length?r.mapCameras.map(c=>{
  const source=sources.find(x=>x.id===c.id)
  return {...c,label:source?.label||c.displayName||c.id,offline:retained(c)||source?.lastKnown,geometry:cameraGeometryLabel(c)}
 }):sources
 const pins=pinSource.filter(c=>valid(c.position)&&!c.relocating&&(retained(c)
   ?valid(c.frustum?.origin)&&c.frustum?.rays?.length>=4&&c.frustum.rays.every(valid)
   :c.geometry.valid&&c.geometryStatus.validForWorldGeometry!==false))
 const lastKnown=pins.filter(retained).length,current=pins.length-lastKnown
 const walls=room.walls.map(w=>{
  const up=p=>[p[0],p[1]+w.height,p[2]]
  return Number.isFinite(w.height)?[w.a,w.b,up(w.b),up(w.a),w.a]:[w.a,w.b]
 })
 const project=projector(outlines.flat(),walls.flat(),pins,.58+turn*Math.PI/2,.64)
 const coords=points=>points.map(p=>project(p).slice(0,2).map(v=>v.toFixed(2)).join(',')).join(' ')
 const shape=outlines.map(a=>`<polygon points="${coords(a)}" class="observedFloor"/>`).join('')
 const surfaces=walls.map(a=>`<polyline points="${coords(a)}" class="observedWall"/>`).join('')
 const pointCloud=sparsePath(room.points??[],project)
 const labels=showPins?cameraLabels(pins,project):[]
 const marks=showPins?pins.map((c,i)=>{
   const [x,y]=project(c.position)
   const wire=frustumPath(c,project,project.directionLength)
   const last=retained(c)
   return `<g class="cameraCone${last?' lastKnown':''}">${wire?'<path class="frustum" d="'+wire+'"/>':''}<title>${esc(c.label)}${last?' · last known':''}</title><circle cx="${x}" cy="${y}" r="7"/>${labels[i]}</g>`
 }).join(''):''
 return `<figure class="measured"><svg role="img" aria-label="Station geometry" viewBox="0 0 640 350">${shape}<path d="${pointCloud}" class="sparse"/>${surfaces}${marks}</svg>
 <figcaption class="small">${envelope.length>=3?'Observed visibility envelope':'Observed floor'} · ${walls.length} wall segment${walls.length===1?'':'s'} · ${current} registered camera position${current===1?'':'s'}${lastKnown?' · '+lastKnown+' last known':''}</figcaption></figure>`
}
export const geometry=r=>worldGeometryLabel(Object.keys(r.worldGeometry).length?r.worldGeometry:null)
