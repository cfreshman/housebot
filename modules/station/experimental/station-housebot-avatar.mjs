// Render the actual local scan model once per changed isometric view.
import * as THREE from 'three'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
let renderer,scene,camera,normal,basePosition,loadPromise,ready=false,failed=false,previous=null,lastYaw,lastPitch,lastPoseKey
const bones=new Map(),rest=new Map(),Y=new THREE.Vector3(0,1,0);let restFootY=0
const span=1.44
export function beginAvatar(onReady){
 if(loadPromise||failed)return
 loadPromise=(async()=>{
  renderer=new THREE.WebGLRenderer({alpha:true,antialias:true,preserveDrawingBuffer:true,powerPreference:'low-power'})
  renderer.setSize(256,256,false);renderer.setPixelRatio(1);renderer.setClearColor(0,0)
  renderer.outputColorSpace=THREE.SRGBColorSpace
  scene=new THREE.Scene();camera=new THREE.OrthographicCamera(-span/2,span/2,span/2,-span/2,.01,10)
  scene.add(new THREE.HemisphereLight(0xffffff,0x7d6c65,2.2))
  const key=new THREE.DirectionalLight(0xfff7eb,1.6);key.position.set(3,5,4);scene.add(key)
  const gltf=await new GLTFLoader().loadAsync('/api/housebot/avatar')
  const model=gltf.scene,box=new THREE.Box3().setFromObject(model),height=box.max.y-box.min.y
  if(box.isEmpty()||!Number.isFinite(height)||height<=0)throw Error('Invalid avatar geometry')
  normal=new THREE.Group();normal.add(model);normal.scale.setScalar(1/height)
  normal.position.set(-(box.min.x+box.max.x)/(2*height),-box.min.y/height,-(box.min.z+box.max.z)/(2*height));scene.add(normal)
  basePosition=normal.position.clone();model.traverse(o=>{if(o.isBone){bones.set(o.name,o);rest.set(o.name,{q:o.quaternion.clone(),position:o.position.clone()})}})
  scene.updateMatrixWorld(true);restFootY=lowestFootY()
  ready=true;onReady?.()
 })().catch(()=>{failed=true;ready=false;renderer?.dispose();renderer=null})
}
const segments=[['pelvis','spine'],['spine','neck'],['neck','head'],['left_0','left_1'],['left_1','left_2'],['right_0','right_1'],['right_1','right_2'],['left_leg_0','left_leg_1'],['left_leg_1','left_leg_2'],['left_leg_2','left_leg_3'],['right_leg_0','right_leg_1'],['right_leg_1','right_leg_2'],['right_leg_2','right_leg_3']]
const feet=['left_leg_2','left_leg_3','right_leg_2','right_leg_3']
function positions(names){return names.map(n=>bones.get(n)?.getWorldPosition(new THREE.Vector3())).filter(Boolean)}
function lowestFootY(){const p=positions(feet);return p.length?Math.min(...p.map(v=>v.y)):0}
function target(j,n){const p=j?.[n];return Array.isArray(p)&&p.length===3&&p.every(Number.isFinite)?new THREE.Vector3(...p):null}
function resetPose(){normal.position.copy(basePosition);for(const [n,b] of bones)b.quaternion.copy(rest.get(n).q);scene.updateMatrixWorld(true)}
function horizontalSide(j,left,right){const a=target(j,left),b=target(j,right);if(!a||!b)return null;const side=a.sub(b);side.y=0;return side.lengthSq()>1e-8?side.normalize():null}
function aim(j,a,b){
 const bone=bones.get(a),child=bones.get(b),from=target(j,a),to=target(j,b)
 if(!bone||!child||child.parent!==bone||!from||!to)return false
 const direction=to.sub(from);if(direction.lengthSq()<1e-8||child.position.lengthSq()<1e-8)return false
 // Parent-local direction conversion accounts for the scan's existing nonuniform
 // proportion correction, while the bone translations and scale remain unchanged.
 bone.parent.updateWorldMatrix(true,false)
 const desired=direction.transformDirection(new THREE.Matrix4().copy(bone.parent.matrixWorld).invert())
 const current=child.position.clone().normalize().applyQuaternion(bone.quaternion).normalize()
 const delta=new THREE.Quaternion().setFromUnitVectors(current,desired)
 bone.quaternion.premultiply(delta).normalize();bone.updateWorldMatrix(true,true)
 return true
}
function applyPose(pose){
 resetPose();const j=pose?.joints
 if(!j||pose.space!=='body-relative, room-oriented, inferred monocular'||!bones.has('pelvis'))return {posed:false,segments:0,lengthDelta:0}
 const hip=horizontalSide(j,'left_leg_0','right_leg_0'),shoulder=horizontalSide(j,'left_0','right_0')
 const side=hip&&shoulder?hip.clone().add(shoulder):hip||shoulder
 if(side?.lengthSq()>1e-8){
  const pelvis=bones.get('pelvis'),yaw=Math.atan2(-side.z,side.x)
  pelvis.quaternion.premultiply(new THREE.Quaternion().setFromAxisAngle(Y,yaw));pelvis.updateWorldMatrix(true,true)
 }
 let count=0;for(const [a,b] of segments)if(aim(j,a,b))count++
 if(!count){resetPose();return {posed:false,segments:0,lengthDelta:0}}
 // Retargeting leaves all actual joint translations intact. Anchor the support
 // foot vertically and the feet's midpoint horizontally to the ground ring.
 scene.updateMatrixWorld(true)
 const footPositions=positions(feet),toes=positions(['left_leg_3','right_leg_3'])
 if(footPositions.length&&toes.length){
  normal.position.x-=toes.reduce((sum,v)=>sum+v.x,0)/toes.length
  normal.position.z-=toes.reduce((sum,v)=>sum+v.z,0)/toes.length
  normal.position.y+=restFootY-Math.min(...footPositions.map(v=>v.y))
  scene.updateMatrixWorld(true)
 }
 const lengthDelta=Math.max(0,...[...bones].map(([n,b])=>Math.abs(b.position.length()-rest.get(n).position.length())))
 return {posed:true,segments:count,lengthDelta}
}
export function avatarSprite(yaw,pitch,pose){
 if(!ready||failed)return null
 const poseKey=pose?.observedAt?pose.observedAt+JSON.stringify(pose.joints):'static'
 if(previous&&poseKey===lastPoseKey&&Math.abs(yaw-lastYaw)<.05&&Math.abs(pitch-lastPitch)<.05)return previous
 try{
  const evidence=applyPose(pose),c=Math.cos(pitch)
  camera.position.set(3*Math.sin(yaw)*c,.5+3*Math.sin(pitch),3*Math.cos(yaw)*c);camera.lookAt(0,.5,0);camera.updateMatrixWorld()
  renderer.render(scene,camera)
  const foot=new THREE.Vector3(0,0,0).project(camera)
  previous={url:renderer.domElement.toDataURL('image/png'),anchor:[(foot.x+1)/2,(1-foot.y)/2],span,...evidence}
  lastYaw=yaw;lastPitch=pitch;lastPoseKey=poseKey;return previous
 }catch{failed=true;ready=false;renderer?.dispose();renderer=null;return null}
}
