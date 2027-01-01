import * as THREE from 'three';
// Original procedural art. The forest is imaginary; only character pose/location is sensing.
const V=v=>new THREE.Vector3(...v),valid=p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite),Y=new THREE.Vector3(0,1,0);
function seeded(seed=101){return()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296}}
function inside(x,z,poly){let hit=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){const a=poly[i],b=poly[j];if((a[2]>z)!==(b[2]>z)&&x<(b[0]-a[0])*(z-a[2])/(b[2]-a[2])+a[0])hit=!hit}return hit}
function material(color,roughness=.8){return new THREE.MeshStandardMaterial({color,roughness,metalness:.02})}
function createRig(scene){
 const root=new THREE.Group();root.visible=false;scene.add(root);
 const bones={},parts={},joints={};const shell=material(0xead4ac,.55),cloth=material(0xe18c3d,.83),dark=material(0x273b38,.65),boots=material(0x514539,.7),visor=material(0x82d8e4,.2);
 const sphere=new THREE.SphereGeometry(1,16,12),cylinder=new THREE.CylinderGeometry(.78,1,1,12,1),capsule=new THREE.CapsuleGeometry(1,1,5,12),jointGeom=new THREE.SphereGeometry(1,10,8);
 const names=['pelvis','spine','neck','head','left_0','left_1','left_2','right_0','right_1','right_2','left_leg_0','left_leg_1','left_leg_2','left_leg_3','right_leg_0','right_leg_1','right_leg_2','right_leg_3'];
 // One actual Three Bone per observed joint under a skeleton root; local segment
 // meshes are bone-attached rigid garment panels, not a simulated gait.
 const rigRoot=new THREE.Bone();root.add(rigRoot);
 for(const n of names){const bone=new THREE.Bone();bone.name=n;rigRoot.add(bone);bones[n]=bone;const joint=new THREE.Mesh(jointGeom,dark);joint.visible=false;bone.add(joint);joints[n]=joint}
 const skeleton=new THREE.Skeleton([rigRoot,...Object.values(bones)]);
 const spec=[['pelvis','spine','hips',.17,dark],['spine','neck','torso',.20,cloth],['left_0','left_1','upperArmL',.083,cloth],['left_1','left_2','foreArmL',.068,shell],['right_0','right_1','upperArmR',.083,cloth],['right_1','right_2','foreArmR',.068,shell],['left_leg_0','left_leg_1','thighL',.105,dark],['left_leg_1','left_leg_2','shinL',.080,dark],['left_leg_2','left_leg_3','bootL',.07,boots],['right_leg_0','right_leg_1','thighR',.105,dark],['right_leg_1','right_leg_2','shinR',.080,dark],['right_leg_2','right_leg_3','bootR',.07,boots]];
 for(const [a,b,id,width,mat] of spec){const m=new THREE.Mesh(cylinder,mat);m.visible=false;bones[a].add(m);parts[id]=m}
 const head=new THREE.Group();head.visible=false;bones.head.add(head);
 const face=new THREE.Mesh(sphere,shell);face.scale.set(.21,.28,.205);head.add(face);
 const helmet=new THREE.Mesh(sphere,dark);helmet.scale.set(.218,.23,.212);helmet.position.y=.086;head.add(helmet);
 const band=new THREE.Mesh(sphere,visor);band.scale.set(.185,.085,.087);band.position.set(0,.025,.176);head.add(band);
 const chest=new THREE.Mesh(sphere,cloth);chest.visible=false;bones.spine.add(chest);
 const pack=new THREE.Mesh(new THREE.BoxGeometry(1,1,1),boots);pack.visible=false;bones.spine.add(pack);
 let note=null;const memory=new Map();let headOrientation=null;
 function apply(track){
  const rig=track.rigPose,points=rig.joints||{},states=rig.jointStates||{},filtered=rig.filteredAt===rig.observedAt?rig.filteredJoints||{}:{},display=rig.filteredAt===rig.observedAt?rig.displayJoints||{}:{};
  const J={},actual=[],held=[];const ground=V(track.position),at=Date.parse(rig.observedAt);for(const n of names){const p=states[n]==='derived-observed'?display[n]||points[n]:filtered[n]||points[n];if(!['held-last-observed','rejected-measurement'].includes(states[n])&&valid(p)){J[n]=V(p);memory.set(n,{offset:J[n].clone().sub(ground),at});actual.push(n)}else{const old=memory.get(n);if(old&&at-old.at<=1250){J[n]=old.offset.clone().add(ground);held.push(n)}}}
  // Accepted room-absolute points only: no fabricated relative-space conversion.
  root.position.copy(ground);root.visible=true;
  const shoulder=J.left_0&&J.right_0?J.left_0.distanceTo(J.right_0):null;
  const torso=J.pelvis&&J.neck?J.pelvis.distanceTo(J.neck):null;
  const scale=shoulder&&shoulder>.08?Math.max(.38,Math.min(2.2,shoulder/.44)):torso&&torso>.08?Math.max(.38,Math.min(2.2,torso/.70)):1;
  for(const n of names){const bone=bones[n];bone.position.copy(J[n]?J[n].clone().sub(ground):new THREE.Vector3());bone.quaternion.identity();joints[n].visible=!!J[n];joints[n].scale.setScalar(.045*scale)}
  let segments=0;
  for(const [a,b,id,w] of spec){const m=parts[id],A=J[a],B=J[b];m.visible=false;if(!A||!B)continue;const delta=B.clone().sub(A),len=delta.length();if(len<.025)continue;const q=new THREE.Quaternion().setFromUnitVectors(Y,delta.clone().normalize());bones[a].quaternion.copy(q);m.position.set(0,len/2,0);m.scale.set(w*scale,len,w*scale*.83);m.visible=true;segments++}
  // Shoulder and pelvis orientation are inferred from actual anatomical
  // left/right points; use no invented facing if either shoulder is missing.
  let orientation=null;
  if(J.left_0&&J.right_0&&J.neck&&J.pelvis){const right=J.right_0.clone().sub(J.left_0).normalize(),up=J.neck.clone().sub(J.pelvis).normalize(),forward=right.clone().cross(up).normalize(); if(forward.lengthSq()>.5){up.copy(forward.clone().cross(right)).normalize();orientation=new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(right,up,forward))}}
  head.visible=!!J.head;head.scale.setScalar(scale);if(orientation)headOrientation=orientation.clone();if(headOrientation)head.quaternion.copy(headOrientation);else head.quaternion.identity();
  chest.visible=!!(J.spine&&J.neck&&J.pelvis&&shoulder);pack.visible=chest.visible&&!!orientation;
  if(chest.visible){const len=J.neck.distanceTo(J.pelvis); chest.position.set(0,J.spine.distanceTo(J.neck)*.15,0);chest.scale.set(shoulder*.62,len*.53,shoulder*.34);if(orientation)chest.quaternion.copy(bones.spine.quaternion.clone().invert().multiply(orientation));else chest.quaternion.identity();pack.position.set(0,.02,-shoulder*.30);pack.scale.set(shoulder*.72,len*.58,shoulder*.28);pack.quaternion.copy(chest.quaternion)}
  skeleton.update();note={trackId:track.trackId,observedAt:rig.observedAt,space:rig.space,joints:actual.length,heldJoints:held.length,segments,source:track.source,ground:track.position,state:'observed'};
  return note
 }
 return {root,apply,hide(){root.visible=false;note=null},get note(){return note},dispose(){scene.remove(root);skeleton.dispose();for(const g of [sphere,cylinder,capsule,jointGeom,pack.geometry])g.dispose();for(const m of [shell,cloth,dark,boots,visor])m.dispose()}}
}

// Original authored, seeded landscape; exact measured walkable polygon is kept
// free of trunks, stones and undergrowth. Decorative units are not metric.
function edgeDistance(x,z,poly){
 let d=Infinity;for(let i=0;i<poly.length;i++){const a=poly[i],b=poly[(i+1)%poly.length],dx=b[0]-a[0],dz=b[2]-a[2],t=Math.max(0,Math.min(1,((x-a[0])*dx+(z-a[2])*dz)/(dx*dx+dz*dz)));d=Math.min(d,Math.hypot(x-a[0]-t*dx,z-a[2]-t*dz))}return d
}
function surfaceTexture(seed,colors,scale=1){
 const c=document.createElement('canvas');c.width=c.height=256;const ctx=c.getContext('2d'),rng=seeded(seed);ctx.fillStyle=colors[0];ctx.fillRect(0,0,256,256);
 // mottled forest duff, small moss and mineral grains; no external image.
 for(let i=0;i<1800;i++){ctx.globalAlpha=.12+rng()*.23;ctx.fillStyle=colors[1+Math.floor(rng()*(colors.length-1))];const x=rng()*256,z=rng()*256,w=(2+rng()*13)*scale;ctx.beginPath();ctx.ellipse(x,z,w,w*(.3+rng()*.7),rng()*Math.PI,0,Math.PI*2);ctx.fill()}ctx.globalAlpha=1;
 const t=new THREE.CanvasTexture(c);t.colorSpace=THREE.SRGBColorSpace;t.wrapS=t.wrapT=THREE.RepeatWrapping;t.anisotropy=4;return t
}
export function createForest(architecture,floor){
 const scene=new THREE.Scene();scene.background=new THREE.Color(0x789b94);
 const normal=V(floor.normal_display).normalize(),offset=floor.offset_display,poly=architecture.floorPolygon;
 if(!Array.isArray(poly)||poly.length<3)throw Error('actual floor required');
 const y=(x,z)=>-(normal.x*x+normal.z*z+offset)/normal.y;
 const minX=Math.min(...poly.map(p=>p[0])),maxX=Math.max(...poly.map(p=>p[0])),minZ=Math.min(...poly.map(p=>p[2])),maxZ=Math.max(...poly.map(p=>p[2]));
 const cx=(minX+maxX)/2,cz=(minZ+maxZ)/2,rng=seeded(20261228);
 const groundTexture=surfaceTexture(11,['#496043','#384c35','#70814d','#6a6542','#81945d']);groundTexture.repeat.set(10,10);
 const gmat=material(0xffffff);gmat.map=groundTexture;const geom=new THREE.PlaneGeometry(54,54,36,36),ground=new THREE.Mesh(geom,gmat);ground.rotation.x=-Math.PI/2;ground.position.set(cx,y(cx,cz)-.11,cz);
 const gp=geom.attributes.position;for(let i=0;i<gp.count;i++){const x=gp.getX(i)+cx,z=-gp.getY(i)+cz,dist=edgeDistance(x,z,poly);const perturb=inside(x,z,poly)?0:Math.min(.32,dist*.10)*(.55*Math.sin(x*.73)+.45*Math.cos(z*.66));gp.setZ(i,y(x,z)-ground.position.y-.11+perturb)}gp.needsUpdate=true;geom.computeVertexNormals();scene.add(ground);
 const shape=new THREE.Shape();poly.forEach((p,i)=>i?shape.lineTo(p[0],-p[2]):shape.moveTo(p[0],-p[2]));shape.closePath();
 const pathMat=material(0xffffff);pathMat.map=surfaceTexture(26,['#9a9863','#b7a675','#7e8c56','#726f50','#c4ba84'],.85);pathMat.map.repeat.set(.85,.85);
 const path=new THREE.Mesh(new THREE.ShapeGeometry(shape),pathMat);path.rotation.x=-Math.PI/2;path.position.y=y(0,0)+.015;scene.add(path);const pos=path.geometry.attributes.position;for(let i=0;i<pos.count;i++){const x=pos.getX(i),z=-pos.getY(i);pos.setZ(i,y(x,z)-path.position.y+.035)}pos.needsUpdate=true;path.geometry.computeVertexNormals();
 scene.add(new THREE.HemisphereLight(0xd2e7dc,0x554c30,1.55));const sun=new THREE.DirectionalLight(0xffd7a0,2.35);sun.position.set(-7,12,-8);scene.add(sun);const fill=new THREE.DirectionalLight(0xabe1d7,.65);fill.position.set(7,6,5);scene.add(fill);
 const dummy=new THREE.Object3D();const trunks=[],needles=[],leaves=[],branches=[],rocks=[],moss=[],grass=[],ferns=[];
 const palette=[0x365b39,0x436b43,0x537749,0x295743,0x64814c,0x3e6d4b,0x769055];
 function addPart(arr,x,z,h,sx,sy,sz,ry,col,extra={}){arr.push({x,z,h,sx,sy,sz,ry,col,...extra})}
 const trees=[];
 function makeTree(x,z,ring){
  const boundary=edgeDistance(x,z,poly);if(inside(x,z,poly)||boundary<.33||trees.some(t=>Math.hypot(t.x-x,t.z-z)<(ring===0?.65:.85)))return false;
  const type=rng()<.65?'spruce':rng()<.55?'broadleaf':'birch',h=(ring===0?2.3:3.4)+rng()*(ring===0?1.5:3.1),radius=h*(type==='spruce'?.24:.30)*(0.78+rng()*.30),id=trees.length,base=y(x,z);
  trees.push({x,z,h,radius,id,base,ring,type});
  const trunkColor=type==='birch'?0xb3aea1:0x60513c;
  addPart(trunks,x,z,h*.31,h*.038,h*.62,h*.038,rng()*6.28,trunkColor,{tree:id});
  if(type==='spruce'){
   const layers=4+(rng()>.6?1:0);for(let j=0;j<layers;j++){const t=j/(layers-1),w=radius*(1-.66*t),height=h*(.35-.08*t);addPart(needles,x+(rng()-.5)*radius*.12,z+(rng()-.5)*radius*.12,h*(.36+.50*t),w,height,w*(.92+rng()*.15),rng()*6.28,palette[Math.floor(rng()*palette.length)],{tree:id})}
   // irregular down-swept branches around base of canopy.
   for(let j=0;j<3;j++){const angle=rng()*6.28,w=radius*(.38+rng()*.20);addPart(needles,x+Math.cos(angle)*radius*.33,z+Math.sin(angle)*radius*.33,h*(.32+rng()*.22),w,h*.19,w*.85,angle,palette[Math.floor(rng()*palette.length)],{tree:id})}
  }else{
   for(let j=0;j<6;j++){const angle=j*2.399+rng()*.7,rr=j?radius*(.35+rng()*.34):0,w=radius*(.56+rng()*.25),height=h*(.62+(rng()-.3)*.27);addPart(leaves,x+Math.cos(angle)*rr,z+Math.sin(angle)*rr,height,w,w*(.70+rng()*.34),w,angle,palette[Math.floor(rng()*palette.length)],{tree:id})}
   for(let j=0;j<3;j++){const angle=rng()*6.28;addPart(branches,x+Math.cos(angle)*radius*.18,z+Math.sin(angle)*radius*.18,h*.52,h*.030,h*.35,h*.03,angle,trunkColor,{tree:id,tilt:.52})}
  }
  return true
 }
 // Ordered boundary sampling covers every edge, including the concave notch.
 for(let i=0;i<poly.length;i++){const a=poly[i],b=poly[(i+1)%poly.length],dx=b[0]-a[0],dz=b[2]-a[2],len=Math.hypot(dx,dz),nx=-dz/len,nz=dx/len;
  for(let t=.30;t<len;t+=.82+rng()*.34){const px=a[0]+dx*t/len,pz=a[2]+dz*t/len;const sign=inside(px+nx*.4,pz+nz*.4,poly)?-1:1;const spread=.48+rng()*.55;makeTree(px+nx*sign*spread,pz+nz*sign*spread,0)}}
 // Dense second/third rings, not sparse random cones; allow textured depth in every orbit.
 for(let tries=0;tries<3600&&trees.length<174;tries++){const x=minX-7+rng()*(maxX-minX+14),z=minZ-7+rng()*(maxZ-minZ+14);if(edgeDistance(x,z,poly)<.8)continue;makeTree(x,z,1)}
 // Boundaries receive irregular rock/moss/fern clusters; every authored point outside.
 const decor=(arr,count,kind)=>{for(let i=0,tries=0;i<count&&tries<8000;tries++){const x=minX-3.5+rng()*(maxX-minX+7),z=minZ-3.5+rng()*(maxZ-minZ+7),d=edgeDistance(x,z,poly);if(inside(x,z,poly)||d<.10||d>4.5)continue;const angle=rng()*6.28;
  if(kind==='rock'){const w=.12+rng()*.33;if(d<w+.07)continue;addPart(arr,x,z,w*.33,w,w*(.45+rng()*.30),w*(.7+rng()*.35),angle,[0x7d8475,0x6c746a,0x9c9c84][Math.floor(rng()*3)]);addPart(moss,x+.03,z-.02,w*.60,w*.7,w*.14,w*.6,angle,0x748848)}
  else if(kind==='fern'){const w=.10+rng()*.20;for(let j=0;j<5;j++){const theta=angle+j*1.256;addPart(arr,x+Math.cos(theta)*w*.30,z+Math.sin(theta)*w*.30,w*.58,w*.22,w*.9,w*.08,theta,0x547c42,{tilt:.75})}}
  else{const w=.045+rng()*.13;for(let j=0;j<3;j++)addPart(arr,x+(rng()-.5)*w,z+(rng()-.5)*w,w*.65,w*.19,w*1.35,w*.12,angle+j,0x698f4d,{tilt:rng()*.25})}i++}}
 decor(rocks,84,'rock');decor(ferns,180,'fern');decor(grass,620,'grass');
 const batches=[];
 function batch(rows,geometry,baseColor=0xffffff){const mesh=new THREE.InstancedMesh(geometry,material(baseColor),rows.length);mesh.frustumCulled=false;scene.add(mesh);rows.forEach((r,i)=>mesh.setColorAt(i,new THREE.Color(r.col)));batches.push({rows,mesh});return mesh}
 batch(trunks,new THREE.CylinderGeometry(.55,1,1,7));batch(branches,new THREE.CylinderGeometry(.55,1,1,6));batch(needles,new THREE.ConeGeometry(1,1,9));batch(leaves,new THREE.IcosahedronGeometry(1,1));batch(rocks,new THREE.DodecahedronGeometry(1,0));batch(moss,new THREE.IcosahedronGeometry(1,0));batch(ferns,new THREE.ConeGeometry(1,1,4));batch(grass,new THREE.ConeGeometry(1,1,3));
 let mask=new Set(),lastMask='';function matrices(){for(const {rows,mesh} of batches){for(let i=0;i<rows.length;i++){const r=rows[i],tree=r.tree===undefined?null:trees[r.tree],cut=tree&&mask.has(tree.id);const h=cut?r.h*.19:r.h,sy=cut?r.sy*.19:r.sy,sx=cut?r.sx*.45:r.sx,sz=cut?r.sz*.45:r.sz;dummy.position.set(r.x,y(r.x,r.z)+h,r.z);dummy.scale.set(sx,sy,sz);dummy.rotation.set(r.tilt||0,r.ry,0);dummy.updateMatrix();mesh.setMatrixAt(i,dummy.matrix)}mesh.instanceMatrix.needsUpdate=true}}
 matrices();
 const rigs=new Map();let last=[];const floorWitness=[];for(let x=minX;x<=maxX;x+=1.05)for(let z=minZ;z<=maxZ;z+=1.05)if(inside(x,z,poly))floorWitness.push(new THREE.Vector3(x,y(x,z)+.04,z));for(const q of poly)floorWitness.push(V(q).add(new THREE.Vector3(0,.05,0)));
 function prepareView(camera){
  // Orbit-aware visual cutaway only for trees that actually block a tracked
  // character. If none present, keep the clearing center readable. Never move
  // the underlying player or world coordinates.
  const targets=[...floorWitness,...last.flatMap(n=>[.2,1.1,2.2].map(h=>V(n.ground).add(new THREE.Vector3(0,h,0))))];
  const dir=new THREE.Vector3();camera.getWorldDirection(dir);const next=new Set(),rightSpan=Math.max(.01,camera.right),upSpan=Math.max(.01,camera.top);const witnesses=targets.map(t=>({t,q:t.clone().project(camera)}));
  for(const tr of trees){const base=new THREE.Vector3(tr.x,tr.base,tr.z),top=base.clone().add(new THREE.Vector3(0,tr.h,0)),a=base.clone().project(camera),b=top.clone().project(camera);
   if(witnesses.some(({t,q})=>{const near=base.clone().sub(t).dot(dir)<-.25;return near&&Math.abs((a.x+b.x)/2-q.x)<tr.radius/rightSpan+.035&&q.y>Math.min(a.y,b.y)-.02&&q.y<Math.max(a.y,b.y)+tr.radius/upSpan*.25}))next.add(tr.id)}
  const key=[...next].sort((a,b)=>a-b).join(',');if(key!==lastMask){lastMask=key;mask=next;matrices()}
 }
 return {scene,prepareView,update(tracks,now=Date.now(),explicitNoPerson=false){
  const seen=new Set();last=[];for(const t of tracks||[]){const r=t.rigPose;if(t.confirmed!==true||t.observationState!=='observed'||!valid(t.position)||!t.trackId||!r?.space?.startsWith('room-absolute,')||!Number.isFinite(Date.parse(r.observedAt))||now-Date.parse(r.observedAt)>1000||Date.parse(r.observedAt)-now>300)continue;
   if(!rigs.has(t.trackId))rigs.set(t.trackId,createRig(scene));const rig=rigs.get(t.trackId);const note=rig.apply(t);if(note.joints>=3){seen.add(t.trackId);last.push(note)}else rig.hide()}
  for(const [id,rig] of rigs)if(!seen.has(id)){const n=rig.note;if(!explicitNoPerson&&n&&now-Date.parse(n.observedAt)<=1800){last.push({...n,state:'held-last-observed'});continue}rig.hide();rig.dispose();rigs.delete(id)}return last;
 },stats:()=>({characters:last,trees:trees.length,edgeTrees:trees.filter(t=>t.ring===0).length,rocks:rocks.length,ferns:ferns.length,grass:grass.length,cutawayTrees:mask.size,footprintVertices:poly.length,footprintAreaXZ:Math.abs(poly.reduce((sum,a,i)=>{const b=poly[(i+1)%poly.length];return sum+a[0]*b[2]-a[2]*b[0]},0)/2),decorativeAnchorsInside:trees.filter(t=>inside(t.x,t.z,poly)).length+[...rocks,...ferns,...grass].filter(t=>inside(t.x,t.z,poly)).length}),dispose(){for(const r of rigs.values())r.dispose();rigs.clear();scene.traverse(o=>{if(o.isMesh){o.geometry?.dispose();o.material?.map?.dispose();o.material?.dispose()}})}}
}
