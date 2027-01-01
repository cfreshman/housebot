"use strict";
// Lightweight measured-room preview: same orthographic fit and display-space
// math as existing room-viewer, no WebGL/Spark initialization or new scope.
export function createProgressiveRoomPreview(container,{THREE,bounds,floor,architecture,direction=[.85,1.1,1.25],responsiveFraming=false,initialView=null,onViewChange=()=>{},onFrame=()=>{},maxPoints=65536}){
 const valid=x=>Array.isArray(x)&&x.length===3&&x.every(Number.isFinite);
 if(!valid(bounds?.min)||!valid(bounds?.max)||!bounds.min.every((x,i)=>x<bounds.max[i]))throw Error('Verified room bounds unavailable');
 if(architecture?.coordinateFrame!=='station-display'||!Array.isArray(architecture.segments))throw Error('Measured architecture unavailable');
 const vec=a=>new THREE.Vector3(...a),lower=vec(bounds.min),upper=vec(bounds.max),target=lower.clone().add(upper).multiplyScalar(.5),span=upper.distanceTo(lower);
 const normal=vec(valid(floor?.normal_display)?floor.normal_display:[0,1,0]).normalize(),corners=[];
 for(const x of [lower.x,upper.x])for(const y of [lower.y,upper.y])for(const z of [lower.z,upper.z])corners.push(new THREE.Vector3(x,y,z));
 const camera=new THREE.OrthographicCamera(-1,1,1,-1,.02,1000),canvas=document.createElement('canvas');canvas.className='room-progressive-points';canvas.style.cssText='position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:1;background:transparent';container.prepend(canvas);const ctx=canvas.getContext('2d');
 const center=target.clone(),fitDirection=vec(direction).normalize();
 const restored=responsiveFraming&&valid(initialView?.direction)&&Math.hypot(...initialView.direction)>1e-6&&valid(initialView.target)&&vec(initialView.target).distanceTo(center)<span*20&&Number.isFinite(initialView.zoomFactor)&&initialView.zoomFactor>=.35&&initialView.zoomFactor<=4&&typeof initialView.cutaway==='boolean'?initialView:null;
 if(restored)target.copy(vec(restored.target));
 let view=vec(restored?.direction||direction).normalize(),baseRadius=Number.isFinite(restored?.baseRadius)&&restored.baseRadius>0?restored.baseRadius:null,fitAspect=null,userFraming=!!restored,fitScale=restored?.zoomFactor??1,cutaway=restored?.cutaway??true,disposed=false,scheduled=false,pointCount=0,expectedOffset=0,version=null,frames=0;
 const points=[];
 function project(position){if(!valid(position))return null;const p=vec(position).project(camera),w=container.clientWidth,h=container.clientHeight;return{x:(p.x+1)*w/2,y:(1-p.y)*h/2,depth:p.z,visible:Math.abs(p.x)<=1&&Math.abs(p.y)<=1&&Math.abs(p.z)<=1}}
 function render(){scheduled=false;if(disposed)return;const w=container.clientWidth,h=container.clientHeight;if(!w||!h)return;if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}ctx.clearRect(0,0,w,h);
  // Draw actual decoded points only; no inferred room solids. Wireframe remains SVG.
  for(const p of points){const q=project(p.xyz);if(q?.visible){ctx.fillStyle=p.color;ctx.fillRect(Math.round(q.x),Math.round(q.y),2,2)}}
  frames++;onFrame({project,pointCount,preview:true});
 }
 function requestRender(){if(!disposed&&!scheduled){scheduled=true;requestAnimationFrame(render)}}
 function fit(){const w=container.clientWidth,h=container.clientHeight;if(!w||!h)return;const aspect=w/h;camera.up.copy(normal);camera.position.copy(target).addScaledVector(view,span*2.5);camera.lookAt(target);camera.updateMatrixWorld(true);if(baseRadius===null||(responsiveFraming&&!userFraming&&fitAspect!==aspect)){const framing=responsiveFraming?camera.clone():camera;if(responsiveFraming){framing.position.copy(center).addScaledVector(fitDirection,span*2.5);framing.lookAt(center);framing.updateMatrixWorld(true)}const p=corners.map(q=>q.clone().applyMatrix4(framing.matrixWorldInverse)),halfW=Math.max(...p.map(q=>Math.abs(q.x))),halfH=Math.max(...p.map(q=>Math.abs(q.y)));baseRadius=Math.max(halfH,halfW/aspect)*(responsiveFraming?1.03:1.09);fitAspect=aspect}const r=baseRadius*fitScale;camera.left=-r*aspect;camera.right=r*aspect;camera.top=r;camera.bottom=-r;camera.updateProjectionMatrix();requestRender()}
 function setView(d){if(!valid(d)||Math.hypot(...d)<1e-6)return;userFraming=true;view=vec(d).normalize();fit();onViewChange(viewState())}
 function zoom(f){if(Number.isFinite(f)&&f>0){userFraming=true;fitScale=Math.min(4,Math.max(.35,fitScale*f));fit();onViewChange(viewState())}}
 function pan(dx,dy){if(!Number.isFinite(dx)||!Number.isFinite(dy))return;const u=2*camera.top/Math.max(1,container.clientHeight),r=new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld,0),up=new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld,1);userFraming=true;target.addScaledVector(r,-dx*u).addScaledVector(up,dy*u);fit();onViewChange(viewState())}
 function addPointChunk(bytes,offset,assetVersion){if(disposed||!(bytes instanceof Uint8Array)||!bytes.length||bytes.length%16||offset!==expectedOffset||typeof assetVersion!=='string'||version!==null&&assetVersion!==version)return false;version=assetVersion;const d=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
  if(pointCount+bytes.length/16>maxPoints)return false;
  const added=[];for(let i=0;i<bytes.length;i+=16){const xyz=[d.getFloat32(i,true),d.getFloat32(i+4,true),d.getFloat32(i+8,true)];if(!valid(xyz))return false;const c=[d.getUint8(i+12),d.getUint8(i+13),d.getUint8(i+14),d.getUint8(i+15)];added.push({xyz,color:'rgba('+c[0]+','+c[1]+','+c[2]+','+(c[3]/255).toFixed(3)+')'})}
  for(const p of added)points.push(p);pointCount+=added.length;expectedOffset+=bytes.length;requestRender();return true
 }
 const resize=new ResizeObserver(fit);resize.observe(container);fit();
 const viewState=()=>({direction:view.toArray(),target:target.toArray(),baseRadius,zoomFactor:fitScale,cutaway});
 return {camera,roomArchitecture:architecture,project,setView,setCutaway(v){cutaway=!!v;requestRender();onViewChange(viewState())},zoom,pan,viewState,requestRender,beginNavigation(){},endNavigation(){requestRender()},addPointChunk,stats:()=>({bounds,points:pointCount,frame:frames,preview:true}),dispose(){disposed=true;resize.disconnect();points.length=0;canvas.remove()}};
}


