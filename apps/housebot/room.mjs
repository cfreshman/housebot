import {esc,icon} from '../../packages/ui/components.mjs'
// A synthetic floor plan for UI review. The points have no role in calibration or capture.
export function plan(turn=0,layer='All'){
 const project=([x,y,z=0])=>{
  const a=(turn*90+32)*Math.PI/180
  return [360+55*(x*Math.cos(a)-y*Math.sin(a)),264+30*(x*Math.sin(a)+y*Math.cos(a))-52*z]
 }
 const poly=(pts,c='var(--structure)',fill='none',width=1.4,opacity=1)=>`<path stroke="${c}" fill="${fill}" stroke-width="${width}" opacity="${opacity}" vector-effect="non-scaling-stroke" d="M${pts.map(p=>project(p).map(n=>n.toFixed(1)).join(',')).join(' L')}"/>`
 const base=(x,y,w,h,z=0)=>[[x,y,z],[x+w,y,z],[x+w,y+h,z],[x,y+h,z],[x,y,z]]
 const sheet=(x,y,w,h,z,color='var(--structure)',light=14)=>poly(base(x,y,w,h,z),color,`color-mix(in srgb,${color} ${light}%,var(--background))`,1)
 function box(x,y,w,h,z,depth,color,light){
  const bottom=base(x,y,w,h,z),top=base(x,y,w,h,z+depth)
  let r=''
  for(let i=0;i<4;i++)r+=poly([bottom[i],bottom[i+1],top[i+1],top[i],bottom[i]],color||'var(--structure)','var(--surface)',1,.84)
  return r+sheet(x,y,w,h,z+depth,color,light)
 }
 const wall=(x,y,a,b,z)=>poly([[x,y],[a,b],[a,b,z],[x,y,z],[x,y]],'var(--geometry)','color-mix(in srgb,var(--geometry) 8%,transparent)',2)
 let lines=sheet(-4,-3,8,6,0,'var(--geometry)',4)
 for(let i=-4;i<=4;i+=.5)lines+=poly([[i,-3],[i,3]],undefined,'none',.6,.28)
 for(let i=-3;i<=3;i+=.5)lines+=poly([[-4,i],[4,i]],undefined,'none',.6,.28)
 lines+=wall(-4,-3,4,-3,1.75)+wall(-4,-3,-4,3,1.75)+wall(1,-3,1,-.2,1.75)+wall(1,1,1,3,1)
 lines+=box(-3.8,-2.85,3.8,.65,0,.68)+box(-3.55,-2.8,1.5,.5,.68,.12,'var(--structure)')
 for(let j=0;j<4;j++)lines+=box(-3.65+j*.91,-2.72,.82,.33,1.1,.48)
 lines+=box(1.35,-2.5,2.3,2.9,0,.45)+box(1.35,-1.75,2.3,2.1,.45,.07,'var(--structure)')
 for(let j=0;j<2;j++)lines+=box(1.51+j*1.05,-2.38,.86,.48,.45,.09)
 lines+=sheet(-2.8,-.7,3.1,3.1,.02,'var(--structure)',10)
 lines+=box(-3.7,-.9,1,3.4,0,.45)+box(-3.7,-.9,.21,3.4,.45,.42)
 for(let i=0;i<3;i++)lines+=box(-3.47,-.82+i*1.08,.79,1.02,.44,.12)
 lines+=box(-3.5,1.7,1.85,.8,0,.55)+box(-1.9,.05,.97,1.45,0,.42)
 lines+=box(.15,-.1,.4,2.18,0,.48)+wall(.3,0,.3,1.9,1.3)+box(2.5,1.2,.95,1.45,0,.78)
 lines+=wall(-4,3,-.25,3,.3)+wall(1,3,4,3,.3)+wall(4,3,4,-3,.3)
 if(layer!=='Geometry')lines+=poly([[-3.7,-2.8,1.7],[-.4,2.45],[.75,-1.1],[-3.7,-2.8,1.7]],'var(--camera)','color-mix(in srgb,var(--camera) 12%,transparent)',1.2)
 const marks=layer==='Geometry'?[]:[[-3.7,-2.8,1.7,'camera','cameras','Wide view','optic'],[2.92,1.83,.85,'mic','intercom','Desk','info'],[-1.45,.85,.45,'location','knowledge','Table','object']]
 return `<div class="map" role="group" aria-label="Illustrative two-room plan"><svg viewBox="0 0 720 505" aria-label="Sample floor plan" role="img" stroke-linejoin="round">${lines}</svg>
 ${marks.map(([x,y,z,s,k,name,color])=>{const [a,b]=project([x,y,z]);return `<button class="pin ${color}" data-do="go:${k}" style="left:${a/7.2}%;top:${b/5.05}%" aria-label="${esc(name)}">${icon(s)}</button>`}).join('')}</div>`
}
