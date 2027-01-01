// The actual neighboring image-depth samples, aligned by Housebot to the room.
const vec=p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite)
const color=p=>vec(p)&&p.every(v=>v>=0&&v<=255)
const rgb=c=>'rgb('+c.map(v=>Math.round(v)).join(',')+')'
export function prepareDense(j){
 if(!Array.isArray(j.points)||!Array.isArray(j.colors)||j.points.length!==j.colors.length||!Array.isArray(j.vertices)||!Array.isArray(j.vertexColors)||j.vertices.length!==j.vertexColors.length||!Array.isArray(j.faces))throw Error('Invalid dense room')
 if(j.points.length>100000||j.vertices.length>100000||j.faces.length>250000)throw Error('Dense room exceeds display budget')
 if(!j.points.every(vec)||!j.vertices.every(vec)||!j.colors.every(color)||!j.vertexColors.every(color))throw Error('Invalid dense coordinates or colors')
 const vertices=j.vertices,faces=[]
 for(const f of j.faces){
  if(!Array.isArray(f)||f.length!==3||f.some(i=>!Number.isSafeInteger(i)||i<0||i>=vertices.length))continue
  const [a,b,c]=f.map(i=>vertices[i]),u=b.map((v,i)=>v-a[i]),v=c.map((v,i)=>v-a[i]),normal=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]]
  const norm=Math.hypot(...normal);if(norm<1e-10)continue
  faces.push({indices:f,center:a.map((v,i)=>(v+b[i]+c[i])/3),vertical:Math.abs(normal[1])/norm<.45,color:rgb(a.map((_,i)=>(j.vertexColors[f[0]][i]+j.vertexColors[f[1]][i]+j.vertexColors[f[2]][i])/3))})
 }
 if(!faces.length&&!j.points.length)throw Error('No measured dense geometry')
 const boundsSample=vertices.filter((_,i)=>i%12===0)
 // Cache all color strings and triangle geometry, not person positions.
 return {points:j.points,pointColors:j.colors.map(rgb),vertices,faces,boundsSample,method:j.method,sourceViews:j.sourceViews,validDepthPixels:j.validDepthPixels,alignment:j.alignment}
}
export function createDenseRaster(){
 const canvas=document.createElement('canvas');canvas.width=1280;canvas.height=700
 const ctx=canvas.getContext('2d',{alpha:true});ctx.scale(2,2)
 let lastKey=null,last=null
 return function raster(dense,project,foreground,key){
  if(lastKey===key&&last)return last
  ctx.clearRect(0,0,640,350);ctx.globalAlpha=.56
  const pts=dense.points.map((p,i)=>({p:project(p),i})).sort((a,b)=>a.p[2]-b.p[2])
  for(const {p,i} of pts){const [x,y]=p;if(x<0||x>640||y<0||y>350)continue;ctx.fillStyle=dense.pointColors[i];ctx.fillRect(x-.65,y-.65,1.3,1.3)}
  const vertices=dense.vertices.map(project)
  const faces=dense.faces.map(f=>({f,p:f.indices.map(i=>vertices[i])})).sort((a,b)=>a.p.reduce((n,v)=>n+v[2],0)-b.p.reduce((n,v)=>n+v[2],0))
  for(const {f,p} of faces){
   const faded=f.vertical&&foreground(f.center)
   ctx.globalAlpha=faded?.12:.94;ctx.fillStyle=f.color
   ctx.beginPath();ctx.moveTo(p[0][0],p[0][1]);ctx.lineTo(p[1][0],p[1][1]);ctx.lineTo(p[2][0],p[2][1]);ctx.closePath();ctx.fill()
  }
  ctx.globalAlpha=1;last=canvas.toDataURL('image/png');lastKey=key;return last
 }
}
