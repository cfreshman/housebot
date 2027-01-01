import * as THREE from './vendor/three.module.min.js';
import {SparkRenderer,SplatMesh,dyno} from './vendor/spark.module.min.js';

export function referenceMatrix({center,basis,threejs_column_major_elements:elements}) {
  if(elements!==undefined){
    if(elements?.length!==16||!elements.every(Number.isFinite)||Math.max(Math.abs(elements[3]),Math.abs(elements[7]),Math.abs(elements[11]),Math.abs(elements[15]-1))>1e-6)throw Error('Invalid room similarity');
    const m=new THREE.Matrix4().fromArray(elements),cols=[0,4,8].map(i=>new THREE.Vector3(...elements.slice(i,i+3))),s=cols[0].length();
    if(s<=0||cols.some(c=>Math.abs(c.length()-s)>1e-5*s)||Math.abs(cols[0].dot(cols[1]))>1e-5*s*s||Math.abs(cols[0].dot(cols[2]))>1e-5*s*s||Math.abs(cols[1].dot(cols[2]))>1e-5*s*s||Math.abs(m.determinant()-s**3)>1e-5*s**3)throw Error('Room similarity is not proper uniform');
    return m;
  }
  if(center?.length!==3||basis?.length!==3||!basis.every(row=>row?.length===3)||![...center,...basis.flat()].every(Number.isFinite))throw Error('Invalid room calibration');
  const dot=i=>-center.reduce((n,v,j)=>n+v*basis[j][i],0);
  const a=new THREE.Matrix4().set(basis[0][0],basis[1][0],basis[2][0],dot(0),basis[0][1],basis[1][1],basis[2][1],dot(1),basis[0][2],basis[1][2],basis[2][2],dot(2),0,0,0,1);
  if(Math.abs(a.determinant()-1)>1e-4)throw Error('Calibration is not a proper rigid frame');
  return a;
}
export function displayPoint(point,transform) {return new THREE.Vector3(...point).applyMatrix4(referenceMatrix(transform)).toArray();}
const pct=(values,p)=>values[Math.min(values.length-1,Math.floor(p*(values.length-1)))];
const vec=a=>new THREE.Vector3(...a);
// A soft capsule projected along the orthographic camera rays; only foreground is faded.
export function bodyOcclusionFactor(point,a,b,radius,view){
 const d=(x,y)=>x.reduce((s,v,i)=>s+v*y[i],0),sub=(x,y)=>x.map((v,i)=>v-y[i]),s=(x,y,t)=>x.map((v,i)=>v+y[i]*t),project=x=>s(x,view,-d(x,view)),ab=sub(b,a),q=sub(point,a),ap=project(ab),qp=project(q),u=Math.max(0,Math.min(1,d(ap,qp)/Math.max(1e-6,d(ap,ap)))),closest=s(a,ab,u),delta=sub(point,closest),depth=d(delta,view),dist=Math.hypot(...project(delta)),smooth=(lo,hi,v)=>{const x=Math.max(0,Math.min(1,(v-lo)/(hi-lo)));return x*x*(3-2*x)};
 return 1-.86*(1-smooth(radius*.60,radius,dist))*smooth(.04,.28,depth)
}
function makeBodyFade(){
 const direction=dyno.dynoVec3(new THREE.Vector3(0,0,1)),slots=Array.from({length:4},()=>({a:dyno.dynoVec4(new THREE.Vector4()),b:dyno.dynoVec4(new THREE.Vector4())}));
 const types={gsplat:dyno.Gsplat,dir:'vec3'},inputs={dir:direction};
 slots.forEach((slot,i)=>{types['a'+i]='vec4';types['b'+i]='vec4';inputs['a'+i]=slot.a;inputs['b'+i]=slot.b});
 const modifier=dyno.dyno({inTypes:types,outTypes:{gsplat:dyno.Gsplat},inputs,globals:()=>[`float hbBodyFade(vec3 p, vec4 a, vec4 b, vec3 dir) {
 if(a.w<=0.0) return 1.0;
 vec3 ab=b.xyz-a.xyz, q=p-a.xyz;
 vec3 ap=ab-dir*dot(ab,dir), qp=q-dir*dot(q,dir);
 float u=clamp(dot(ap,qp)/max(1e-6,dot(ap,ap)),0.0,1.0);
 vec3 delta=p-(a.xyz+ab*u);
 float depth=dot(delta,dir), radial=length(delta-dir*depth);
 return 1.0-0.86*(1.0-smoothstep(a.w*0.60,a.w,radial))*smoothstep(0.04,0.28,depth);
 }`],statements:({inputs:i,outputs:o})=>[`${o.gsplat}=${i.gsplat};`,`${o.gsplat}.rgba.a *= min(min(hbBodyFade(${i.gsplat}.center,${i.a0},${i.b0},${i.dir}),hbBodyFade(${i.gsplat}.center,${i.a1},${i.b1},${i.dir})),min(hbBodyFade(${i.gsplat}.center,${i.a2},${i.b2},${i.dir}),hbBodyFade(${i.gsplat}.center,${i.a3},${i.b3},${i.dir})));`]});
 return {modifier,direction,slots}
}
// Joint-guided fitted solid, not a measured person-mask hull. No geometry guessed for missing limbs.
function createBodyVolumes(scene){
 const geometry=new THREE.SphereGeometry(1,16,12),material=new THREE.ShaderMaterial({
 uniforms:{blue:{value:new THREE.Color(0x67a5ff)}},
 vertexShader:"varying vec3 vNormal; void main(){vNormal=normalize(normalMatrix*normal);gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0);}",
 fragmentShader:"uniform vec3 blue; varying vec3 vNormal; void main(){vec3 n=normalize(vNormal);float lit=max(0.0,dot(n,normalize(vec3(-0.5,0.7,0.8))));float rim=pow(1.0-abs(n.z),2.0);gl_FragColor=vec4(blue*(0.62+0.30*lit+0.18*rim),1.0);\n#include <colorspace_fragment>\n}",
 depthTest:true,depthWrite:true,transparent:false,side:THREE.DoubleSide
 });
 const pool=Array.from({length:4},()=>{const group=new THREE.Group(),parts=Array.from({length:20},()=>{const m=new THREE.Mesh(geometry,material);m.visible=false;m.frustumCulled=false;group.add(m);return m});const hull=new THREE.Mesh(new THREE.BufferGeometry(),material);hull.visible=false;hull.frustumCulled=false;group.add(hull);group.visible=false;scene.add(group);return {group,parts,count:0,hull,hullId:null}});
 const V=v=>new THREE.Vector3(...v),valid=p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite),axis=new THREE.Vector3(0,1,0);let key='',count=0,parts=0,hullCount=0;
 function setHull(slot,value){
  if(!value?.mesh||typeof value.id!=='string')return false;
  if(slot.hullId===value.id&&slot.hull.geometry.attributes.position)return true;
  const m=value.mesh;
  try{
   if(m.encoding!=='i16-u16-le'||!valid(m.origin)||m.step!==.002||!Number.isInteger(m.vertexCount)||m.vertexCount<30||m.vertexCount>65535||!Number.isInteger(m.indexCount)||m.indexCount<3||m.indexCount>360000||m.indexCount%3) return false;
   const vb=Uint8Array.from(atob(m.vertices),x=>x.charCodeAt(0)),ib=Uint8Array.from(atob(m.indices),x=>x.charCodeAt(0));
   if(vb.length!==m.vertexCount*6||ib.length!==m.indexCount*2)return false;
   const vs=new DataView(vb.buffer),is=new DataView(ib.buffer),pos=new Float32Array(m.vertexCount*3),idx=new Uint16Array(m.indexCount);
   for(let i=0;i<pos.length;i++)pos[i]=m.origin[i%3]+m.step*vs.getInt16(i*2,true);
   for(let i=0;i<idx.length;i++){idx[i]=is.getUint16(i*2,true);if(idx[i]>=m.vertexCount)return false;}
   const geometry=new THREE.BufferGeometry();geometry.setAttribute('position',new THREE.BufferAttribute(pos,3));geometry.setIndex(new THREE.BufferAttribute(idx,1));geometry.computeVertexNormals();slot.hull.geometry.dispose();slot.hull.geometry=geometry;slot.hullId=value.id;return true;
  }catch{return false}
 }
 function set(bodies){
  const next=JSON.stringify(bodies.map(x=>[x.joints,x.radius,x.visualHull?.id]));if(next===key)return false;key=next;count=0;parts=0;hullCount=0;
  for(let i=0;i<pool.length;i++){
   const slot=pool[i],j=bodies[i]?.joints;slot.hull.visible=false;if(!j){slot.group.visible=false;slot.count=0;continue}if(setHull(slot,bodies[i].visualHull)){for(const part of slot.parts)part.visible=false;slot.hull.visible=true;slot.group.visible=true;slot.count=0;hullCount++;count++;continue}
   const point=n=>valid(j[n])?V(j[n]):null,head=point('head'),neck=point('neck'),pelvis=point('pelvis'),left=point('left_0'),right=point('right_0');
   const w=Math.max(.28,Math.min(1.4,left&&right?left.distanceTo(right):neck&&pelvis?neck.distanceTo(pelvis)*.68:bodies[i].radius*.9)),positions=[];
   let n=0;
   function ellipsoid(a,b,r,depth=r,width=r,extension=.8,side=null){
    if(!a||!b||n>=slot.parts.length)return;
    const m=slot.parts[n++],delta=b.clone().sub(a),len=delta.length();if(len<.015){m.position.copy(a);m.scale.set(width,r,depth);m.quaternion.identity()}
    else{m.position.copy(a).addScaledVector(delta,.5);const up=delta.multiplyScalar(1/len);m.scale.set(width,len*.5+r*extension,depth);
     if(side){const x=side.clone().addScaledVector(up,-side.dot(up));if(x.lengthSq()>1e-5){x.normalize();const z=x.clone().cross(up).normalize();m.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(x,up,z));}else m.quaternion.setFromUnitVectors(axis,up)}
     else m.quaternion.setFromUnitVectors(axis,up)
    }m.visible=true
   }
   if(head)ellipsoid(head,head,w*.29,w*.23,w*.24);if(neck&&head)ellipsoid(neck,head,w*.15,w*.14,w*.14,.55);
   if(neck&&pelvis)ellipsoid(pelvis,neck,w*.29,w*.38,w*.64,.55,left&&right?right.clone().sub(left):null);
   if(pelvis)ellipsoid(pelvis,pelvis,w*.28,w*.36,w*.47);
   for(const s of ['left','right']){
    const arm=[point(s+'_0'),point(s+'_1'),point(s+'_2')],leg=[point(s+'_leg_0'),point(s+'_leg_1'),point(s+'_leg_2'),point(s+'_leg_3')];
    ellipsoid(arm[0],arm[1],w*.16,w*.15,w*.16);ellipsoid(arm[1],arm[2],w*.13,w*.12,w*.13);
    if(arm[2])ellipsoid(arm[2],arm[2],w*.12,w*.095,w*.11);
    ellipsoid(pelvis,leg[0],w*.23,w*.21,w*.22,.7);ellipsoid(leg[0],leg[1],w*.24,w*.22,w*.24);ellipsoid(leg[1],leg[2],w*.16,w*.15,w*.16);ellipsoid(leg[2],leg[3],w*.13,w*.13,w*.14);
   }
   // A current partial observation can still be visible as a solid measured joint, not an invented skeleton.
   if(!n){const p=Object.values(j).find(valid);if(p)ellipsoid(V(p),V(p),w*.23,w*.23,w*.23)}
   for(let k=n;k<slot.parts.length;k++)slot.parts[k].visible=false;slot.group.visible=n>0;slot.count=n;if(n){count++;parts+=n}
  }return true
 }
 return {set,stats:()=>({count,parts,hullCount}),dispose(){for(const s of pool){scene.remove(s.group);s.hull.geometry.dispose();}geometry.dispose();material.dispose()}}
}
export async function createRoomSplatViewer(container,{checkpointUrl,checkpointBytes,transform,floor={normal_display:[0,1,0],offset_display:0},direction=[.85,1.1,1.25],cutaway=false,maxSplatScale=null,pixelRatio=1,objectSurfaces=[],initialView=null,onViewChange=()=>{},onFrame=()=>{}}={}) {
  const matrix=referenceMatrix(transform), scene=new THREE.Scene(), camera=new THREE.OrthographicCamera(-1,1,1,-1,.02,1000);
  scene.background=new THREE.Color(0x090b10);
  const renderer=new THREE.WebGLRenderer({antialias:false,preserveDrawingBuffer:true,powerPreference:'low-power'});
  renderer.setPixelRatio(pixelRatio);container.appendChild(renderer.domElement);
  const spark=new SparkRenderer({renderer,sortRadial:false});scene.add(spark);
  // Object overlays are independent measured world-space contours, not x-ray
  // SVG or guessed boxes. Render against a separate Gaussian depth-only pass
  // so the main textured room RGB remains unchanged.
  const objectScene=new THREE.Scene(),objectGroups=[],bodyVolumes=createBodyVolumes(objectScene);
  for(const object of objectSurfaces){
    const planar=object?.status==='verified-planar-candidate'&&Array.isArray(object.outline)&&object.outline.length>=3&&object.outline.every(p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite));
    const surface=object?.status==='verified-surface-candidate'&&checkpointUrl.includes('scan=normal')&&Array.isArray(object.surfacePoints)&&object.surfacePoints.length>=50&&object.surfacePoints.every(p=>Array.isArray(p)&&p.length===4&&p.every(Number.isFinite)&&p[3]>0);
    if(!planar&&!surface)continue;
    const points=(planar?object.outline:object.surfacePoints.map(p=>p.slice(0,3))).map(vec),group=new THREE.Group(),geometry=new THREE.BufferGeometry(),material=new THREE.LineBasicMaterial({color:0x67a5ff,transparent:true,opacity:.98,depthTest:true,depthWrite:false});
    if(planar)geometry.setFromPoints(points);else geometry.setAttribute('position',new THREE.Float32BufferAttribute([],3));
    const line=planar?new THREE.LineLoop(geometry,material):new THREE.LineSegments(geometry,material);line.name=object.label+' measured outline';line.frustumCulled=false;group.add(line);
    const center=Array.isArray(object.anchor)&&object.anchor.length===3&&object.anchor.every(Number.isFinite)?vec(object.anchor):points.reduce((sum,p)=>sum.add(p),new THREE.Vector3()).multiplyScalar(1/points.length);
    const labelCanvas=document.createElement('canvas');labelCanvas.width=256;labelCanvas.height=64;const ctx=labelCanvas.getContext('2d');ctx.clearRect(0,0,256,64);ctx.font='500 30px system-ui';ctx.textAlign='center';ctx.textBaseline='middle';ctx.strokeStyle='#101014';ctx.lineWidth=5;ctx.strokeText(String(object.label).slice(0,26),128,32);ctx.fillStyle='#67a5ff';ctx.fillText(String(object.label).slice(0,26),128,32);
    const tex=new THREE.CanvasTexture(labelCanvas);tex.colorSpace=THREE.SRGBColorSpace;const mat=new THREE.SpriteMaterial({map:tex,transparent:true,depthTest:true,depthWrite:false});const label=new THREE.Sprite(mat);label.position.copy(center);label.scale.set(.9,.225,1);group.add(label);
    objectScene.add(group);objectGroups.push({group,geometry,material,tex,mat,label,line,center,surface:surface?object.surfacePoints.map(p=>({point:vec(p.slice(0,3)),radius:p[3]})):null,edgeCount:planar?points.length:0});
  }
  let disposed=false,frame=0,last=0,dirty=true,animation=0,navigating=false,qualityTimer=0; const fullMinRadius=spark.minPixelRadius;
  const root=new THREE.Group();root.matrix.copy(matrix);root.matrixAutoUpdate=false;scene.add(root);
  const bodyFade=makeBodyFade();let observedBodies=[],fadeKey="",fadeExpiry=0;const mesh=new SplatMesh({...(checkpointBytes?{fileBytes:checkpointBytes,fileType:"ply"}:{url:checkpointUrl}),editable:true,raycastable:false,worldModifier:bodyFade.modifier});root.add(mesh);
  try{await mesh.initialized;}catch(error){mesh.dispose();spark.dispose();renderer.dispose();renderer.domElement.remove();throw error}
  root.updateMatrixWorld(true);
  const xs=[],ys=[],zs=[],packed=mesh.packedSplats;if(!packed)throw Error('Expected packed splats');const count=packed.numSplats,positions=new Float32Array(count*3),opacities=new Float32Array(count);let finite=0;
  const normal=vec(floor.normal_display).normalize(),offset=floor.offset_display;
  mesh.forEachSplat((i,c,scale,q,opacity,color)=>{
    const p=c.clone().applyMatrix4(matrix);
    if(!p.toArray().every(Number.isFinite))return;
    xs.push(p.x);ys.push(p.y);zs.push(p.z);positions.set(p.toArray(),i*3);opacities[i]=opacity;finite++;
  });
  if(!finite)throw Error('No finite Gaussian centers');
  for(const list of [xs,ys,zs])list.sort((a,b)=>a-b);
  const bounds={min:[pct(xs,.01),pct(ys,.01),pct(zs,.01)],max:[pct(xs,.99),pct(ys,.99),pct(zs,.99)]};
  const lower=vec(bounds.min),upper=vec(bounds.max),roomCenter=lower.clone().add(upper).multiplyScalar(.5),target=roomCenter.clone();
  const corners=[];for(const x of [lower.x,upper.x])for(const y of [lower.y,upper.y])for(const z of [lower.z,upper.z])corners.push(new THREE.Vector3(x,y,z));
  const span=upper.distanceTo(lower),validVec=a=>Array.isArray(a)&&a.length===3&&a.every(Number.isFinite);
  const restored=initialView&&validVec(initialView.direction)&&Math.hypot(...initialView.direction)>1e-6&&validVec(initialView.target)&&vec(initialView.target).distanceTo(roomCenter)<span*20&&Number.isFinite(initialView.baseRadius)&&initialView.baseRadius>0&&Number.isFinite(initialView.zoomFactor)&&initialView.zoomFactor>=.35&&initialView.zoomFactor<=4&&typeof initialView.cutaway==='boolean'?initialView:null;
  if(restored)target.copy(vec(restored.target));
  let view=vec(restored?.direction||direction).normalize(),cutEnabled=false,hidden=0,fitScale=restored?.zoomFactor??1,baseRadius=restored?.baseRadius??null;const largeScale=maxSplatScale??Math.max(upper.x-lower.x,upper.z-lower.z)*.025;
  let contourProjectionKey='';
  // Reproject measured non-planar surface splat samples into the current
  // camera. The occupied silhouette uses their actual Gaussian radius and
  // front-most measured depth, never a guessed hull. Trace only supported
  // 2-D boundary cells, unproject their ends at that local measured depth,
  // then the same real Gaussian depth pass occludes farther geometry.
  function refreshSurfaceContours(){
    const w=Math.max(1,container.clientWidth),h=Math.max(1,container.clientHeight),key=[w,h,...camera.matrixWorld.elements,...camera.projectionMatrix.elements].join(',');
    if(contourProjectionKey===key)return;contourProjectionKey=key;
    for(const o of objectGroups){
      if(!o.surface)continue;
      const step=2,gw=Math.ceil(w/step),gh=Math.ceil(h/step),cells=new Map(),q=new THREE.Vector3(),center=o.center.clone().project(camera);let labelCandidate=null,labelScore=Infinity;
      for(const sample of o.surface){
        q.copy(sample.point).project(camera);if(![q.x,q.y,q.z].every(Number.isFinite)||q.z< -1||q.z>1)continue;
        const px=(q.x+1)*w/2,py=(1-q.y)*h/2,cx=Math.floor(px/step),cy=Math.floor(py/step);if(cx<0||cy<0||cx>=gw||cy>=gh)continue;
        const pr=Math.max(.9,Math.min(7,sample.radius*h/(2*camera.top)*.9)),radius=Math.max(1,Math.ceil(pr/step));
        for(let dy=-radius;dy<=radius;dy++)for(let dx=-radius;dx<=radius;dx++){
          const x=cx+dx,y=cy+dy;if(x<0||y<0||x>=gw||y>=gh||dx*dx+dy*dy>radius*radius)continue;const id=y*gw+x,old=cells.get(id);if(!old||q.z<old.z)cells.set(id,{z:q.z,sample});
        }
        const labelDistance=(q.x-center.x)**2+(q.y-center.y)**2;
        // Favor an actual near-central surface sample, with measured depth.
        const score=labelDistance+Math.max(0,q.z+1)*.015;if(score<labelScore){labelScore=score;labelCandidate=sample.point}
      }
      // Remove isolated tiny islands; plants can have multiple observed leaves.
      const visited=new Set(),keep=new Set();
      for(const id of cells.keys()){
        if(visited.has(id))continue;visited.add(id);const component=[id],queue=[id];
        for(let i=0;i<queue.length;i++){const k=queue[i],x=k%gw,y=Math.floor(k/gw);for(const [dx,dy] of [[1,0],[-1,0],[0,1],[0,-1]]){const nx=x+dx,ny=y+dy,n=ny*gw+nx;if(nx<0||nx>=gw||ny<0||ny>=gh||visited.has(n)||!cells.has(n))continue;visited.add(n);queue.push(n);component.push(n)}}
        if(component.length>=5)for(const k of component)keep.add(k);
      }
      const vertices=[],u=new THREE.Vector3(),edge=(x1,y1,x2,y2,z)=>{for(const [x,y] of [[x1,y1],[x2,y2]]){u.set(x/w*2-1,1-y/h*2,z).unproject(camera);vertices.push(u.x,u.y,u.z)}};
      for(const id of keep){
        const x=id%gw,y=Math.floor(id/gw),z=cells.get(id).z,X=x*step,Y=y*step;
        if(x===0||!keep.has(id-1))edge(X,Y,X,Y+step,z);
        if(x===gw-1||!keep.has(id+1))edge(X+step,Y,X+step,Y+step,z);
        if(y===0||!keep.has(id-gw))edge(X,Y,X+step,Y,z);
        if(y===gh-1||!keep.has(id+gw))edge(X,Y+step,X+step,Y+step,z);
      }
      o.geometry.dispose();o.geometry.setAttribute('position',new THREE.Float32BufferAttribute(vertices,3));o.geometry.setDrawRange(0,vertices.length/3);o.edgeCount=vertices.length/6;
      o.label.visible=!!labelCandidate&&vertices.length>0;if(labelCandidate)o.label.position.copy(labelCandidate);
    }
  }
  function updateBodyFade(){
   const key=JSON.stringify([observedBodies.length?view.toArray():null,observedBodies.map(({a,b,radius})=>({a,b,radius}))]);if(key===fadeKey)return;fadeKey=key;
   bodyFade.direction.value.copy(view);for(let i=0;i<bodyFade.slots.length;i++){const x=observedBodies[i],u=bodyFade.slots[i];if(x){u.a.value.set(...x.a,x.radius);u.b.value.set(...x.b,1);}else{u.a.value.set(0,0,0,0);u.b.value.set(0,0,0,0);}}
   mesh.updateVersion();requestRender(3)
  }
  function setObservedBodies(bodies){
   clearTimeout(fadeExpiry);observedBodies=(Array.isArray(bodies)?bodies:[]).filter(x=>x&&[x.a,x.b].every(p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite))&&Number.isFinite(x.radius)&&x.radius>0).slice(0,bodyFade.slots.length).map(x=>({a:x.a.map(v=>Math.round(v*100)/100),b:x.b.map(v=>Math.round(v*100)/100),radius:Math.max(.2,Math.min(1.4,x.radius)),joints:Object.fromEntries(Object.entries(x.joints||{}).filter(([,p])=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite)).map(([n,p])=>[n,p.map(v=>Math.round(v*100)/100)])),visualHull:x.visualHull}));
   if(bodyVolumes.set(observedBodies))requestRender(3);if(observedBodies.length)fadeExpiry=setTimeout(()=>{observedBodies=[];bodyVolumes.set([]);updateBodyFade();requestRender()},1300);updateBodyFade();
  }
  function fit(){
    const w=Math.max(1,container.clientWidth),h=Math.max(1,container.clientHeight),aspect=w/h;
    camera.up.copy(normal);camera.position.copy(target).addScaledVector(view,upper.distanceTo(lower)*2.5);camera.lookAt(target);camera.updateMatrixWorld(true);
    // Fit once. Orbiting changes only the camera orientation; its target,
    // distance and vertical orthographic extent stay fixed until explicit zoom.
    if(baseRadius===null){
      const points=corners.map(p=>p.clone().applyMatrix4(camera.matrixWorldInverse));
      const halfW=Math.max(...points.map(p=>Math.abs(p.x))),halfH=Math.max(...points.map(p=>Math.abs(p.y)));
      baseRadius=Math.max(halfH,halfW/aspect)*1.09;
    }
    const radius=baseRadius*fitScale;
    camera.left=-radius*aspect;camera.right=radius*aspect;camera.top=radius;camera.bottom=-radius;
    camera.updateProjectionMatrix();refreshSurfaceContours();resizeRaster();updateBodyFade();requestRender();
  }
  function resizeRaster(){const ratio=pixelRatio*(navigating?.58:1),w=Math.max(1,container.clientWidth),h=Math.max(1,container.clientHeight);if(renderer.getPixelRatio()!==ratio)renderer.setPixelRatio(ratio);if(renderer.domElement.width!==Math.floor(w*ratio)||renderer.domElement.height!==Math.floor(h*ratio))renderer.setSize(w,h,false);}
  function beginNavigation(){clearTimeout(qualityTimer);if(navigating)return;navigating=true;spark.minPixelRadius=Math.max(fullMinRadius||0,.7);resizeRaster();requestRender();}
  function endNavigation(){clearTimeout(qualityTimer);if(!navigating)return;navigating=false;spark.minPixelRadius=fullMinRadius;resizeRaster();if(cutEnabled)setCutaway(true,false);requestRender(12);}
  function navigationPulse(){beginNavigation();qualityTimer=setTimeout(endNavigation,180);}
  function project(position,{space='display'}={}){
    const p=vec(position);if(space==='original')p.applyMatrix4(matrix);else if(space!=='display')throw Error('Unknown point coordinate space');
    const projected=p.project(camera),w=container.clientWidth,h=container.clientHeight;
    return {x:(projected.x+1)*w/2,y:(1-projected.y)*h/2,depth:projected.z,visible:Math.abs(projected.x)<=1&&Math.abs(projected.y)<=1&&Math.abs(projected.z)<=1};
  }
  function setCutaway(enabled,notify=true){
    cutEnabled=!!enabled;hidden=0;
    const forward=view.clone().addScaledVector(normal,-view.dot(normal)).normalize();
    const horizontalSpan=Math.max(upper.x-lower.x,upper.z-lower.z);
    const p=new THREE.Vector3();
    packed.forEachSplat((i,c,scale,q,opacity,color)=>{
      p.fromArray(positions,i*3);
      // Visual clipping only, never synthesizes an occluded surface.
      const aboveFloor=p.dot(normal)+offset,nearSide=(p.x-roomCenter.x)*forward.x+(p.y-roomCenter.y)*forward.y+(p.z-roomCenter.z)*forward.z>horizontalSpan*.11;
      const oversized=Math.max(scale.x,scale.y,scale.z)>largeScale;const hide=cutEnabled&&(oversized||aboveFloor>3.7||(nearSide&&aboveFloor>1.55));
      if(hide)hidden++;
      packed.setSplat(i,c,scale,q,hide?0:opacities[i],color);
    });
    packed.needsUpdate=true;mesh.updateVersion();requestRender();if(notify)onViewChange(viewState());return hidden;
  }
  function viewState(){return {direction:view.toArray(),target:target.toArray(),baseRadius,zoomFactor:fitScale,cutaway:cutEnabled}}
  function setView(d){view=vec(d).normalize();if(view.lengthSq()===0)throw Error('Zero view direction');fit();if(cutEnabled&&!navigating)setCutaway(true,false);onViewChange(viewState());}
  function zoom(factor){if(!Number.isFinite(factor)||factor<=0)return;fitScale=Math.min(4,Math.max(.35,fitScale*factor));fit();onViewChange(viewState());}
  // Pixel pan uses the current camera's actual right/up axes; no scene or world frame changes.
  function pan(dx,dy){if(!Number.isFinite(dx)||!Number.isFinite(dy))return;const unitsPerPixel=2*camera.top/Math.max(1,container.clientHeight),right=new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld,0),up=new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld,1);target.addScaledVector(right,-dx*unitsPerPixel).addScaledVector(up,dy*unitsPerPixel);fit();onViewChange(viewState());}
  function render(){
    if(disposed)return;const start=performance.now();renderer.render(scene,camera);
    if(objectGroups.length||bodyVolumes.stats().count){
      // A modest surface tolerance follows the measured median fit residual
      // (~0.04 reconstruction units); farther occluders remain in front.
      const bias=view.clone().multiplyScalar(.065);for(const o of objectGroups)o.group.position.copy(bias);
      const old={autoClear:renderer.autoClear,background:scene.background,colorWrite:spark.material.colorWrite,depthWrite:spark.material.depthWrite,depthTest:spark.material.depthTest,minAlpha:spark.minAlpha};
      try{
        renderer.autoClear=false;scene.background=null;renderer.clearDepth();spark.material.colorWrite=false;spark.material.depthWrite=true;spark.material.depthTest=true;spark.minAlpha=.25;
        renderer.render(scene,camera);
        spark.material.colorWrite=old.colorWrite;spark.material.depthWrite=old.depthWrite;spark.material.depthTest=old.depthTest;spark.minAlpha=old.minAlpha;scene.background=old.background;
        renderer.render(objectScene,camera);
      }finally{renderer.autoClear=old.autoClear;scene.background=old.background;spark.material.colorWrite=old.colorWrite;spark.material.depthWrite=old.depthWrite;spark.material.depthTest=old.depthTest;spark.minAlpha=old.minAlpha}
    }
    frame++;const elapsed=performance.now()-start;last=elapsed;onFrame({frame,renderMs:elapsed,hidden,project});
  }
  // Keep the first frames alive until the asynchronous Spark sort completes.
  // For a fixed Station pose, consumers can use the returned frame request
  // rather than continuously redraw; the demo continuously animates only on demand.
  let settle=12;
  function requestRender(frames=3){if(disposed)return;dirty=true;settle=Math.max(settle,frames);if(!animation)animation=requestAnimationFrame(tick);}
  spark.onDirty=()=>requestRender();
  function tick(){animation=0;if(disposed)return;if(dirty||settle>0){dirty=false;settle--;render();}if((dirty||settle>0)&&!animation)animation=requestAnimationFrame(tick);}
  const resize=new ResizeObserver(fit);resize.observe(container);fit();if(restored?.cutaway??cutaway)setCutaway(true,false);requestRender(12);
  return {scene,camera,renderer,mesh,transformMatrix:matrix,project,setView,setCutaway,zoom,pan,viewState,requestRender,beginNavigation,endNavigation,navigationPulse,setObservedBodies,objectScene,stats(){return {splats:finite,hidden,frame,renderMs:last,navigating,occlusionBodies:observedBodies.length,solidBodies:bodyVolumes.stats().count,solidBodyParts:bodyVolumes.stats().parts,silhouetteBodies:bodyVolumes.stats().hullCount,rasterPixelRatio:renderer.getPixelRatio(),rasterWidth:renderer.domElement.width,rasterHeight:renderer.domElement.height,minPixelRadius:spark.minPixelRadius,objectContours:objectGroups.length,measuredSurfaceContours:objectGroups.filter(o=>o.surface).map(o=>({edges:o.edgeCount,measuredSamples:o.surface.length})),bounds,target:target.toArray(),direction:view.toArray(),camera:camera.position.toArray(),cutaway:cutEnabled,cutawayMaxSplatScale:largeScale,orthographicHalfHeight:camera.top,cameraDistance:camera.position.distanceTo(target),zoomFactor:fitScale,webgl2:renderer.capabilities.isWebGL2,checkpointUrl}},dispose(){disposed=true;clearTimeout(qualityTimer);clearTimeout(fadeExpiry);cancelAnimationFrame(animation);resize.disconnect();mesh.dispose();spark.dispose();bodyVolumes.dispose();for(const o of objectGroups){o.geometry.dispose();o.material.dispose();o.tex.dispose();o.mat.dispose()}renderer.dispose();renderer.domElement.remove();}};
}



