import * as THREE from 'three';
import {createForest} from './forest-mode.mjs';
import {SparkRenderer,SplatMesh,dyno} from '@sparkjsdev/spark';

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
async function loadOrientation(url){if(!url)return null;const r=await fetch(url,{cache:'no-store'});if(!r.ok)throw Error('Surface orientation unavailable');const b=await r.arrayBuffer(),h=new DataView(b),ns=h.getUint32(0,true),nv=h.getUint32(4,true),nf=h.getUint32(8,true);if(ns<1||nv<1||nf<1||48+3*ns+3*nv+nf!==b.byteLength)throw Error('Invalid surface orientation evidence');return {ns,nv,nf,centers:Array.from({length:9},(_,i)=>h.getFloat32(12+i*4,true)),splat:new Int8Array(b,48,3*ns),vertex:new Int8Array(b,48+3*ns,3*nv),face:new Uint8Array(b,48+3*ns+3*nv,nf)};}
async function loadMeasuredSurface(url,matrix,orientation=null){
 const r=await fetch(url,{cache:'no-store'});if(!r.ok)throw Error('Measured surface unavailable');const bytes=await r.arrayBuffer(),head=new TextDecoder().decode(bytes.slice(0,1024)),end=head.indexOf('end_header\n');if(end<0||!head.startsWith('ply\nformat binary_little_endian 1.0\n'))throw Error('Invalid measured mesh format');
 const h=head.slice(0,end),nv=Number(h.match(/element vertex (\d+)/)?.[1]),nf=Number(h.match(/element face (\d+)/)?.[1]),start=end+11;if(!Number.isSafeInteger(nv)||!Number.isSafeInteger(nf)||nv<1||nv>2000000||nf<1||nf>4000000||start+nv*15+nf*13!==bytes.byteLength||!h.includes('property list uchar int vertex_indices'))throw Error('Invalid measured mesh layout');
 const v=new DataView(bytes),pos=new Float32Array(nv*3),col=new Float32Array(nv*3),idx=new Uint32Array(nf*3);let k=start;const srgb=x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4;
 for(let i=0;i<nv;i++,k+=15){for(let j=0;j<3;j++){pos[i*3+j]=v.getFloat32(k+4*j,true);col[i*3+j]=srgb(v.getUint8(k+12+j)/255);}if(!Number.isFinite(pos[i*3]+pos[i*3+1]+pos[i*3+2]))throw Error('Nonfinite measured mesh vertex')}
 for(let i=0;i<nf;i++,k+=13){if(v.getUint8(k)!==3)throw Error('Nontriangle measured face');for(let j=0;j<3;j++){const n=v.getInt32(k+1+4*j,true);if(n<0||n>=nv)throw Error('Invalid measured triangle');idx[i*3+j]=n;}}
 const geo=new THREE.BufferGeometry();geo.setAttribute('position',new THREE.BufferAttribute(pos,3));geo.setAttribute('color',new THREE.BufferAttribute(col,3));geo.setIndex(new THREE.BufferAttribute(idx,1));geo.applyMatrix4(matrix);let trustedFaces=0;if(orientation){if(orientation.nv!==nv||orientation.nf!==nf)throw Error('Measured mesh orientation count mismatch');const normal=new Float32Array(nv*3),n=new THREE.Vector3();for(let i=0;i<nv;i++){n.set(orientation.vertex[i*3],orientation.vertex[i*3+1],orientation.vertex[i*3+2]);if(n.lengthSq()>1)n.transformDirection(matrix);normal.set(n.toArray(),i*3);}geo.setAttribute('hbOrientedNormal',new THREE.BufferAttribute(normal,3));const grouped=new Uint32Array(idx.length);let j=0;for(let i=0;i<nf;i++)if(!orientation.face[i]){grouped.set(idx.subarray(i*3,i*3+3),j);j+=3;}const unknownLength=j;for(let i=0;i<nf;i++)if(orientation.face[i]){grouped.set(idx.subarray(i*3,i*3+3),j);j+=3;trustedFaces++;}geo.setIndex(new THREE.BufferAttribute(grouped,1));geo.addGroup(0,unknownLength,0);geo.addGroup(unknownLength,idx.length-unknownLength,1);}else geo.setAttribute('hbOrientedNormal',new THREE.BufferAttribute(new Float32Array(nv*3),3));
 const uniforms={enabled:{value:0},floor:{value:new THREE.Vector4()},wallA:{value:Array.from({length:8},()=>new THREE.Vector4())},wallB:{value:Array.from({length:8},()=>new THREE.Vector4())},roof:{value:3.7},view:{value:new THREE.Vector3(0,1,0)}};const makeMaterial=oneSided=>{const material=new THREE.MeshBasicMaterial({vertexColors:true,side:THREE.DoubleSide});
 material.onBeforeCompile=shader=>{shader.uniforms.hbCut=uniforms.enabled;shader.uniforms.hbFloor=uniforms.floor;shader.uniforms.hbWallA=uniforms.wallA;shader.uniforms.hbWallB=uniforms.wallB;shader.uniforms.hbRoof=uniforms.roof;shader.uniforms.hbView=uniforms.view;shader.uniforms.hbOneSided={value:oneSided?1:0};shader.vertexShader='varying vec3 hbPos;varying vec3 hbNormal;attribute vec3 hbOrientedNormal;\n'+shader.vertexShader.replace('#include <begin_vertex>','#include <begin_vertex>\nhbPos=(modelMatrix*vec4(transformed,1.)).xyz;hbNormal=hbOrientedNormal;');shader.fragmentShader='varying vec3 hbPos;uniform float hbCut;uniform vec4 hbFloor;uniform vec4 hbWallA[8];uniform vec4 hbWallB[8];uniform float hbRoof;uniform vec3 hbView;uniform float hbOneSided;varying vec3 hbNormal;\n'+shader.fragmentShader.replace('#include <clipping_planes_fragment>','#include <clipping_planes_fragment>\nfloat hbHeight=dot(hbFloor.xyz,hbPos)+hbFloor.w;if(hbCut>.5){if(hbOneSided>.5&&length(hbNormal)>.5&&dot(normalize(hbNormal),hbView)<-.12)discard;if(hbHeight>hbRoof)discard;if(hbHeight>.22){for(int j=0;j<8;j++){if(hbWallA[j].w>.5){vec3 ab=hbWallB[j].xyz-hbWallA[j].xyz;ab-=hbFloor.xyz*dot(ab,hbFloor.xyz);vec3 d=hbPos-hbWallA[j].xyz;d-=hbFloor.xyz*dot(d,hbFloor.xyz);float t=clamp(dot(d,ab)/max(1.e-6,dot(ab,ab)),0.,1.);if(length(d-ab*t)<.42)discard;}}}}');};return material;};const materials=orientation?[makeMaterial(false),makeMaterial(true)]:[makeMaterial(false)];
 const mesh=new THREE.Mesh(geo,orientation?materials:materials[0]);return {mesh,geo,materials,vertices:nv,faces:nf,trustedFaces,cut(enabled,normal,offset,walls,mask,roof,view){uniforms.enabled.value=enabled?1:0;uniforms.floor.value.set(normal.x,normal.y,normal.z,offset);uniforms.roof.value=roof;uniforms.view.value.copy(view);for(let j=0;j<8;j++){const w=walls[j];uniforms.wallA.value[j].set(w?.a.x||0,w?.a.y||0,w?.a.z||0,(mask&(1<<j))?1:0);uniforms.wallB.value[j].set(w?.b.x||0,w?.b.y||0,w?.b.z||0,0);}},dispose(){geo.dispose();for(const m of materials)m.dispose();}};
}

// Optional measured-only view, sharing the native mesh loader and Station frame.
// No SparkRenderer or Gaussian checkpoint is allocated in this preview.
export async function createMeasuredRoomPreview(container,{surfaceUrl,transform,floor,direction=[.85,1.1,1.25],transparentBackground=false,onFrame=()=>{},initialView=null,onViewChange=()=>{}}){
 const matrix=referenceMatrix(transform),scene=new THREE.Scene(),camera=new THREE.OrthographicCamera(-1,1,1,-1,.02,1000);
 const surface=await loadMeasuredSurface(surfaceUrl,matrix);scene.add(surface.mesh);scene.background=transparentBackground?null:new THREE.Color(0x090b10);
 const renderer=new THREE.WebGLRenderer({antialias:false,powerPreference:'low-power',alpha:transparentBackground});if(transparentBackground)renderer.setClearColor(0x090b10,0);renderer.setPixelRatio(1);container.appendChild(renderer.domElement);
 // Use the existing Gaussian viewer's robust 1--99% viewport fitting convention;
 // extreme sparse surface tails do not dominate the framing. Geometry is untouched.
 const fullBounds=new THREE.Box3().setFromObject(surface.mesh),coords=surface.geo.attributes.position.array,axes=[[],[],[]];
 for(let i=0;i<coords.length;i+=3)for(let j=0;j<3;j++)axes[j].push(coords[i+j]);
 for(const a of axes)a.sort((a,b)=>a-b);
 const bounds=new THREE.Box3(vec(axes.map(a=>pct(a,.01))),vec(axes.map(a=>pct(a,.99)))),center=bounds.getCenter(new THREE.Vector3()),sphere=fullBounds.getBoundingSphere(new THREE.Sphere());
 const valid=a=>Array.isArray(a)&&a.length===3&&a.every(Number.isFinite);let target=valid(initialView?.target)?vec(initialView.target):center.clone(),view=vec(valid(initialView?.direction)?initialView.direction:direction).normalize(),zoomFactor=Number.isFinite(initialView?.zoomFactor)?initialView.zoomFactor:1,baseRadius=Number.isFinite(initialView?.baseRadius)?initialView.baseRadius:null;
 const normal=vec(floor?.normal_display||[0,1,0]).normalize();let disposed=false,frame=0,pending=0;
 const corners=[];for(const x of [bounds.min.x,bounds.max.x])for(const y of [bounds.min.y,bounds.max.y])for(const z of [bounds.min.z,bounds.max.z])corners.push(new THREE.Vector3(x,y,z));
 function project(position,{space='display'}={}){const p=vec(position);if(space==='original')p.applyMatrix4(matrix);const q=p.project(camera);return{x:(q.x+1)*container.clientWidth/2,y:(1-q.y)*container.clientHeight/2,depth:q.z,visible:Math.abs(q.x)<=1&&Math.abs(q.y)<=1&&Math.abs(q.z)<=1};}
 function requestRender(){if(disposed||pending)return;pending=requestAnimationFrame(()=>{pending=0;const start=performance.now();renderer.render(scene,camera);onFrame({frame:++frame,renderMs:performance.now()-start,hidden:0,project});});}
 function fit(){const w=Math.max(1,container.clientWidth),h=Math.max(1,container.clientHeight),aspect=w/h;camera.up.copy(normal);camera.position.copy(target).addScaledVector(view,Math.max(1,sphere.radius*5));camera.lookAt(target);camera.updateMatrixWorld(true);if(baseRadius===null){const points=corners.map(p=>p.clone().applyMatrix4(camera.matrixWorldInverse));baseRadius=Math.max(...points.map(p=>Math.max(Math.abs(p.y),Math.abs(p.x)/aspect)))*1.09;}const radius=baseRadius*zoomFactor;camera.left=-radius*aspect;camera.right=radius*aspect;camera.top=radius;camera.bottom=-radius;camera.updateProjectionMatrix();renderer.setSize(w,h,false);requestRender();}
 function viewState(){return{direction:view.toArray(),target:target.toArray(),baseRadius,zoomFactor,cutaway:false};}
 function setView(d){view=vec(d).normalize();fit();onViewChange(viewState());}
 function zoom(factor){zoomFactor=Math.min(4,Math.max(.35,zoomFactor*factor));fit();onViewChange(viewState());}
 function pan(dx,dy){const scale=2*camera.top/Math.max(1,container.clientHeight);target.addScaledVector(new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld,0),-dx*scale).addScaledVector(new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld,1),dy*scale);fit();onViewChange(viewState());}
 const resize=new ResizeObserver(fit);resize.observe(container);fit();return{scene,camera,renderer,project,requestRender,viewState,setView,zoom,pan,stats:()=>({geometryMode:'measured-only',measuredVertices:surface.vertices,measuredFaces:surface.faces,splats:0,frame}),dispose(){disposed=true;resize.disconnect();if(pending)cancelAnimationFrame(pending);surface.dispose();renderer.dispose();renderer.domElement.remove();}};
}

export async function createRoomSplatViewer(container,{checkpointUrl,measuredSurfaceUrl=null,orientationUrl=null,lodLevel="full",referenceBounds=null,architecture=null,transform,floor={normal_display:[0,1,0],offset_display:0},direction=[.85,1.1,1.25],cutaway=false,maxSplatScale=null,pixelRatio=1,transparentBackground=false,initialView=null,onViewChange=()=>{},onFrame=()=>{}}={}) {
  const matrix=referenceMatrix(transform), scene=new THREE.Scene(), camera=new THREE.OrthographicCamera(-1,1,1,-1,.02,1000);
  scene.background=transparentBackground?null:new THREE.Color(0x090b10);
  const renderer=new THREE.WebGLRenderer({antialias:false,preserveDrawingBuffer:true,powerPreference:'low-power',alpha:transparentBackground});
  if(transparentBackground)renderer.setClearColor(0x090b10,0);
  renderer.setPixelRatio(pixelRatio);container.appendChild(renderer.domElement);
  const spark=new SparkRenderer({renderer,sortRadial:false});scene.add(spark);
  // Object geometry is retained in the room model, not drawn in room views.
  const objectScene=new THREE.Scene(),objectGroups=[],bodyVolumes=createBodyVolumes(objectScene);
  let disposed=false,frame=0,last=0,dirty=true,animation=0,navigating=false,qualityTimer=0; const fullMinRadius=spark.minPixelRadius;
  const root=new THREE.Group();root.matrix.copy(matrix);root.matrixAutoUpdate=false;scene.add(root);
  const bodyFade=makeBodyFade();let observedBodies=[],fadeKey="",fadeExpiry=0;const normal=vec(floor.normal_display).normalize(),offset=floor.offset_display;
  const polygon=(architecture?.floorPolygon||[]).filter(a=>Array.isArray(a)&&a.length===3&&a.every(Number.isFinite)).map(vec);let winding=0;for(let i=0;i<polygon.length;i++)winding+=polygon[i].clone().cross(polygon[(i+1)%polygon.length]).dot(normal);
  const wallSegments=(architecture?.segments||[]).filter(s=>s.kind==='floor-wall'&&s.status==='supported'&&s.confidence>=.7&&[s.a,s.b].every(p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite))).slice(0,8).map(s=>{const a=vec(s.a),b=vec(s.b),ab=b.clone().sub(a);ab.addScaledVector(normal,-ab.dot(normal));const out=ab.clone().cross(normal).normalize().multiplyScalar(winding>=0?1:-1);return {id:s.id,a,b,ab,out,mid:a.clone().add(b).multiplyScalar(.5)}});
  const ceiling=(architecture?.segments||[]).filter(s=>s.kind==='wall-ceiling'&&s.status==='supported').flatMap(s=>[s.a,s.b]).filter(a=>Array.isArray(a)&&a.length===3&&a.every(Number.isFinite)).map(a=>vec(a).dot(normal)+offset).sort((a,b)=>a-b),roof=ceiling.length?Math.max(.5,ceiling[Math.floor(ceiling.length/2)]-.35):3.7;
  let mesh,measuredSurface,packed,positions,opacities,finite,active=null;const levels=new Map();let bestLevel=lodLevel,levelOrder={coarse:0,medium:1,full:2},detailLoading=null,wallMask=0;
  async function loadLevel(name,url,surfaceUrl,orientUrl=null){const m=new SplatMesh({url,editable:true,raycastable:false,worldModifier:bodyFade.modifier});m.visible=false;root.add(m);let surface=null,orientation=null;try{[,orientation]=await Promise.all([m.initialized,loadOrientation(orientUrl).catch(e=>{console.warn("Orientation evidence unavailable; retaining double-sided surfaces",e);return null;})]);if(surfaceUrl){surface=await loadMeasuredSurface(surfaceUrl,matrix,orientation);surface.mesh.visible=false;scene.add(surface.mesh);}}
    catch(error){root.remove(m);m.dispose();surface?.dispose();throw error;}
    if(disposed){root.remove(m);m.dispose();if(surface){scene.remove(surface.mesh);surface.dispose();}throw Error('Room viewer disposed');}
    const pack=m.packedSplats;if(!pack)throw Error('Expected packed splats');const count=pack.numSplats,pos=new Float32Array(count*3),op=new Float32Array(count),flags=new Uint8Array(count),roofFlags=new Uint8Array(count),largest=new Float32Array(count),signed=orientation?new Float32Array(count*3):null,xs=[],ys=[],zs=[];let valid=0,orientedSplats=0;const checkIds=[0,Math.floor(count/2),count-1];if(orientation&&orientation.ns!==count)throw Error("Gaussian orientation count mismatch");
    m.forEachSplat((i,c,scale,q,opacity,color)=>{const p=c.clone().applyMatrix4(matrix);if(!p.toArray().every(Number.isFinite))return;xs.push(p.x);ys.push(p.y);zs.push(p.z);pos.set(p.toArray(),i*3);op[i]=opacity;if(orientation){const check=checkIds.indexOf(i);if(check>=0&&c.distanceTo(new THREE.Vector3(...orientation.centers.slice(check*3,check*3+3)))>.002)throw Error('Gaussian orientation order mismatch');const n=new THREE.Vector3(orientation.splat[i*3],orientation.splat[i*3+1],orientation.splat[i*3+2]);if(n.lengthSq()>1){n.transformDirection(matrix);signed.set(n.toArray(),i*3);orientedSplats++;}}largest[i]=Math.max(scale.x,scale.y,scale.z);const height=p.dot(normal)+offset;if(height>roof)roofFlags[i]=1;if(height>.22){for(let j=0;j<wallSegments.length;j++){const w=wallSegments[j],d=p.clone().sub(w.a);d.addScaledVector(normal,-d.dot(normal));const t=Math.max(0,Math.min(1,d.dot(w.ab)/Math.max(1e-6,w.ab.lengthSq())));if(d.addScaledVector(w.ab,-t).length()<.42)flags[i]|=1<<j;}}valid++;});
    if(!valid)throw Error('No finite Gaussian centers');for(const list of [xs,ys,zs])list.sort((a,b)=>a-b);const b={min:[pct(xs,.01),pct(ys,.01),pct(zs,.01)],max:[pct(xs,.99),pct(ys,.99),pct(zs,.99)]};return {name,mesh:m,surface,packed:pack,positions:pos,opacities:op,flags,roofFlags,largest,signed,orientedSplats,finite:valid,bounds:b,lastKey:null,hidden:0};}
  try{active=await loadLevel(lodLevel,checkpointUrl,measuredSurfaceUrl,orientationUrl);levels.set(lodLevel,active);}catch(error){spark.dispose();renderer.dispose();renderer.domElement.remove();throw error;}
  mesh=active.mesh;measuredSurface=active.surface;packed=active.packed;positions=active.positions;opacities=active.opacities;finite=active.finite;mesh.visible=true;if(measuredSurface)measuredSurface.mesh.visible=true;
  root.updateMatrixWorld(true);
  const validVec=a=>Array.isArray(a)&&a.length===3&&a.every(Number.isFinite);const bounds=referenceBounds&&validVec(referenceBounds.min)&&validVec(referenceBounds.max)&&referenceBounds.min.every((v,i)=>v<referenceBounds.max[i])?referenceBounds:active.bounds;
  const lower=vec(bounds.min),upper=vec(bounds.max),roomCenter=lower.clone().add(upper).multiplyScalar(.5),target=roomCenter.clone();
  const corners=[];for(const x of [lower.x,upper.x])for(const y of [lower.y,upper.y])for(const z of [lower.z,upper.z])corners.push(new THREE.Vector3(x,y,z));
  const span=upper.distanceTo(lower);
  const restored=initialView&&validVec(initialView.direction)&&Math.hypot(...initialView.direction)>1e-6&&validVec(initialView.target)&&vec(initialView.target).distanceTo(roomCenter)<span*20&&Number.isFinite(initialView.baseRadius)&&initialView.baseRadius>0&&Number.isFinite(initialView.zoomFactor)&&initialView.zoomFactor>=.35&&initialView.zoomFactor<=4&&typeof initialView.cutaway==='boolean'?initialView:null;
  if(restored)target.copy(vec(restored.target));
  let view=vec(restored?.direction||direction).normalize(),cutEnabled=false,hidden=0,fitScale=restored?.zoomFactor??1,baseRadius=restored?.baseRadius??null;const largeScale=maxSplatScale??Math.max(upper.x-lower.x,upper.z-lower.z)*.025;
  function selectLevel(name){const next=levels.get(name);if(!next||next===active)return false;active.mesh.visible=false;if(active.surface)active.surface.mesh.visible=false;active=next;mesh=next.mesh;measuredSurface=next.surface;packed=next.packed;positions=next.positions;opacities=next.opacities;finite=next.finite;mesh.visible=true;if(measuredSurface)measuredSurface.mesh.visible=true;setCutaway(cutEnabled,false);mesh.updateVersion();requestRender(4);return true;}
  async function addDetailLevel({name,checkpointUrl,measuredSurfaceUrl,orientationUrl}){if(disposed||!Object.hasOwn(levelOrder,name)||levels.has(name)||detailLoading)return false;detailLoading=name;try{const next=await loadLevel(name,checkpointUrl,measuredSurfaceUrl,orientationUrl);levels.set(name,next);if(levelOrder[name]>levelOrder[bestLevel])bestLevel=name;if(!navigating)selectLevel(bestLevel);if(name==='full'&&levels.has('medium')&&active.name!=='medium'){const m=levels.get('medium');root.remove(m.mesh);m.mesh.dispose();if(m.surface){scene.remove(m.surface.mesh);m.surface.dispose();}levels.delete('medium');}return true;}finally{detailLoading=null;}}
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
  function beginNavigation(){clearTimeout(qualityTimer);if(navigating)return;navigating=true;if(levels.has("coarse"))selectLevel("coarse");spark.minPixelRadius=Math.max(fullMinRadius||0,.7);resizeRaster();requestRender();}
  function endNavigation(){clearTimeout(qualityTimer);if(!navigating)return;navigating=false;selectLevel(bestLevel);spark.minPixelRadius=fullMinRadius;resizeRaster();if(cutEnabled)setCutaway(true,false);requestRender(12);}
  function navigationPulse(){beginNavigation();qualityTimer=setTimeout(endNavigation,180);}
  function project(position,{space='display'}={}){
    const p=vec(position);if(space==='original')p.applyMatrix4(matrix);else if(space!=='display')throw Error('Unknown point coordinate space');
    const projected=p.project(camera),w=container.clientWidth,h=container.clientHeight;
    return {x:(projected.x+1)*w/2,y:(1-projected.y)*h/2,depth:projected.z,visible:Math.abs(projected.x)<=1&&Math.abs(projected.y)<=1&&Math.abs(projected.z)<=1};
  }
  function setCutaway(enabled,notify=true){
    cutEnabled=!!enabled;const forward=view.clone().addScaledVector(normal,-view.dot(normal)).normalize();let mask=0;for(let j=0;j<wallSegments.length;j++){const w=wallSegments[j];if(w.out.dot(forward)>.18&&w.mid.clone().sub(target).dot(forward)>-.35)mask|=1<<j;}wallMask=cutEnabled?mask:0;
    measuredSurface?.cut(cutEnabled,normal,offset,wallSegments,wallMask,roof,view);
    const signKey=cutEnabled&&active.signed?view.toArray().map(x=>Math.round(x*12)).join(','):'';const key=String(cutEnabled)+':'+wallMask+':'+signKey;if(active.lastKey!==key){hidden=0;packed.forEachSplat((i,c,scale,q,opacity,color)=>{const hide=cutEnabled&&(active.largest[i]>largeScale||active.roofFlags[i]||(active.flags[i]&wallMask)||(active.signed&&(active.signed[i*3]*view.x+active.signed[i*3+1]*view.y+active.signed[i*3+2]*view.z)<-.12));if(hide)hidden++;packed.setSplat(i,c,scale,q,hide?0:opacities[i],color);});active.hidden=hidden;active.lastKey=key;packed.needsUpdate=true;mesh.updateVersion();}else hidden=active.hidden;
    requestRender();if(notify)onViewChange(viewState());return hidden;
  }
  function viewState(){return {direction:view.toArray(),target:target.toArray(),baseRadius,zoomFactor:fitScale,cutaway:cutEnabled}}
  function setView(d){view=vec(d).normalize();if(view.lengthSq()===0)throw Error('Zero view direction');fit();if(cutEnabled)setCutaway(true,false);onViewChange(viewState());}
  function zoom(factor){if(!Number.isFinite(factor)||factor<=0)return;fitScale=Math.min(4,Math.max(.35,fitScale*factor));fit();onViewChange(viewState());}
  // Pixel pan uses the current camera's actual right/up axes; no scene or world frame changes.
  function pan(dx,dy){if(!Number.isFinite(dx)||!Number.isFinite(dy))return;const unitsPerPixel=2*camera.top/Math.max(1,container.clientHeight),right=new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld,0),up=new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld,1);target.addScaledVector(right,-dx*unitsPerPixel).addScaledVector(up,dy*unitsPerPixel);fit();if(cutEnabled)setCutaway(true,false);onViewChange(viewState());}
  let forest=null,forestEnabled=false,forestTracks=[],forestNoPerson=false,forestTimer=0;
  function setForestMode(enabled){
   forestEnabled=!!enabled;
   if(forestEnabled&&!forest)forest=createForest(architecture,floor);
   if(forestEnabled){forest.update(forestTracks,Date.now(),forestNoPerson);if(!forestTimer)forestTimer=setInterval(()=>{if(forestEnabled&&forest){forest.update(forestTracks,Date.now(),forestNoPerson);requestRender(1)}},450)}
   else{clearInterval(forestTimer);forestTimer=0}
   requestRender(2)
  }
  function setForestTracks(tracks,explicitNoPerson=false){forestTracks=Array.isArray(tracks)?tracks:[];forestNoPerson=!!explicitNoPerson;if(forestEnabled&&forest){forest.update(forestTracks,Date.now(),forestNoPerson);requestRender(1)}}
  function render(){
    if(disposed)return;const start=performance.now();
    if(forestEnabled&&forest){forest.prepareView?.(camera);renderer.render(forest.scene,camera);frame++;last=performance.now()-start;onFrame({frame,renderMs:last,hidden,project,forest:true});return}
    renderer.render(scene,camera);
    if(objectGroups.length||bodyVolumes.stats().count||objectScene.userData.dwellVisible){
      // A modest surface tolerance follows the measured median fit residual
      // (~0.04 reconstruction units); farther occluders remain in front.
      const bias=view.clone().multiplyScalar(.065);for(const o of objectGroups)o.group.position.copy(bias);
      const old={autoClear:renderer.autoClear,background:scene.background,colorWrite:spark.material.colorWrite,depthWrite:spark.material.depthWrite,depthTest:spark.material.depthTest,minAlpha:spark.minAlpha,measuredColorWrite:measuredSurface?.materials.map(m=>m.colorWrite)};
      try{
        renderer.autoClear=false;scene.background=null;renderer.clearDepth();if(measuredSurface)for(const m of measuredSurface.materials)m.colorWrite=false;spark.material.colorWrite=false;spark.material.depthWrite=true;spark.material.depthTest=true;spark.minAlpha=.25;
        renderer.render(scene,camera);
        spark.material.colorWrite=old.colorWrite;spark.material.depthWrite=old.depthWrite;spark.material.depthTest=old.depthTest;spark.minAlpha=old.minAlpha;scene.background=old.background;
        renderer.render(objectScene,camera);
      }finally{if(measuredSurface)measuredSurface.materials.forEach((m,i)=>m.colorWrite=old.measuredColorWrite[i]);renderer.autoClear=old.autoClear;scene.background=old.background;spark.material.colorWrite=old.colorWrite;spark.material.depthWrite=old.depthWrite;spark.material.depthTest=old.depthTest;spark.minAlpha=old.minAlpha}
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
  return {scene,camera,renderer,get mesh(){return mesh},addDetailLevel,transformMatrix:matrix,project,setView,setCutaway,zoom,pan,viewState,requestRender,beginNavigation,endNavigation,navigationPulse,setObservedBodies,setForestMode,setForestTracks,objectScene,stats(){return {forestEnabled,forest:forest?.stats(),splats:finite,lodLevel:active.name,bestLodLevel:bestLevel,detailLoading,cutawayWallIds:wallSegments.filter((_,i)=>wallMask&(1<<i)).map(w=>w.id),geometryMode:measuredSurface?"measured-hybrid":"original",measuredVertices:measuredSurface?.vertices||0,measuredFaces:measuredSurface?.faces||0,orientedFaces:measuredSurface?.trustedFaces||0,orientedSplats:active.orientedSplats||0,hidden,frame,renderMs:last,navigating,occlusionBodies:observedBodies.length,solidBodies:bodyVolumes.stats().count,solidBodyParts:bodyVolumes.stats().parts,silhouetteBodies:bodyVolumes.stats().hullCount,rasterPixelRatio:renderer.getPixelRatio(),rasterWidth:renderer.domElement.width,rasterHeight:renderer.domElement.height,minPixelRadius:spark.minPixelRadius,objectContours:objectGroups.length,measuredSurfaceContours:objectGroups.filter(o=>o.surface).map(o=>({edges:o.edgeCount,measuredSamples:o.surface.length})),bounds,target:target.toArray(),direction:view.toArray(),camera:camera.position.toArray(),cutaway:cutEnabled,cutawayMaxSplatScale:largeScale,orthographicHalfHeight:camera.top,cameraDistance:camera.position.distanceTo(target),zoomFactor:fitScale,webgl2:renderer.capabilities.isWebGL2,checkpointUrl}},dispose(){disposed=true;clearInterval(forestTimer);forest?.dispose();clearTimeout(qualityTimer);clearTimeout(fadeExpiry);cancelAnimationFrame(animation);resize.disconnect();for(const l of levels.values()){l.mesh.dispose();l.surface?.dispose();}levels.clear();spark.dispose();bodyVolumes.dispose();for(const o of objectGroups){o.geometry.dispose();o.material.dispose();o.tex.dispose();o.mat.dispose()}renderer.dispose();renderer.domElement.remove();}};
}




