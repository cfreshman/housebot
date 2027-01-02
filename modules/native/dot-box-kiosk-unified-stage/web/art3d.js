import * as THREE from 'three'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
const renderer=new THREE.WebGLRenderer({antialias:true,alpha:true})
renderer.setClearColor(0x000000,0);renderer.setPixelRatio(Math.min(devicePixelRatio,2))
renderer.outputColorSpace=THREE.SRGBColorSpace
renderer.toneMapping=THREE.ACESFilmicToneMapping;renderer.toneMappingExposure=1.15
document.body.append(renderer.domElement)
const scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera(32,1,.01,100)
scene.add(new THREE.HemisphereLight(0xffffff,0x777777,2.5))
for(const [color,intensity,x,y,z] of [[0xfff6e7,2.1,3,4,5],[0xe8efff,1.25,-4,2,-3],[0xffffff,.6,0,-2,3]]){
 const light=new THREE.DirectionalLight(color,intensity);light.position.set(x,y,z);scene.add(light)
}
const qa=false;const token=new URLSearchParams(location.search).get('token'),param='?token='+encodeURIComponent(token);const notify=type=>parent.postMessage({type,token},location.origin)
const loader=new GLTFLoader();let pivot=null,activeId='',loadingId='',radius=1,period=35,activeSha='',acknowledged='',ackInFlight=false,nextAckAt=0
const qr=document.getElementById('wiki-qr');let qrId='',qrTimer=null,qrURL=null
function showWikiQR(id){
 if(id===qrId)return;qrId=id;clearTimeout(qrTimer);qr.hidden=true;qr.removeAttribute('src');if(qrURL){URL.revokeObjectURL(qrURL);qrURL=null}
 const load=async()=>{try{const r=await fetch('/wiki-qr'+param,{cache:'no-store'});if(qrId!==id)return;if(r.status===202){qrTimer=setTimeout(load,3000);return}if(r.status===204||!r.ok)return;const png=await r.blob();if(qrId!==id||png.type!=='image/png')return;qrURL=URL.createObjectURL(png);qr.onload=()=>{if(qrId===id)qr.hidden=false};qr.src=qrURL}catch{if(qrId===id)qrTimer=setTimeout(load,5000)}};void load()
}
function size(){
 const w=Math.round(innerWidth*.60),h=innerHeight;renderer.setSize(w,h,false);camera.aspect=w/h
 const vertical=THREE.MathUtils.degToRad(camera.fov/2),horizontal=Math.atan(Math.tan(vertical)*camera.aspect)
 const distance=radius/Math.sin(Math.min(vertical,horizontal))*1.06
 camera.position.set(0,.16*distance,distance);camera.lookAt(0,0,0);camera.updateProjectionMatrix()
}
addEventListener('resize',size);size()
function dispose(root){root.traverse(n=>{if(!n.isMesh)return;n.geometry?.dispose();for(const m of Array.isArray(n.material)?n.material:[n.material]){if(!m)continue;for(const k of Object.keys(m))if(m[k]?.isTexture)m[k].dispose();m.dispose()}})}
async function poll(){
 try{
  const response=await fetch('/item'+param,{cache:'no-store'});if(!response.ok)throw Error('Item unavailable');const state=await response.json()
  if(state.id===activeId){document.getElementById('object-name').textContent=typeof state.name==='string'?state.name:'';document.getElementById('lore').textContent=state.caption||''}
  period=Number.isFinite(state.rotationSeconds)&&state.rotationSeconds>0?state.rotationSeconds:35
  if(state.id&&state.id!==activeId&&state.id!==loadingId){
   loadingId=state.id;const id=state.id
   try{
    const gltf=await loader.loadAsync('/glb'+param)
    const model=gltf.scene,box=new THREE.Box3().setFromObject(model)
    if(box.isEmpty()){notify('unified-failed');return}
    const center=box.getCenter(new THREE.Vector3()),sphere=box.getBoundingSphere(new THREE.Sphere())
    if(!Number.isFinite(sphere.radius)||sphere.radius<=0){notify('unified-failed');return}
    model.position.sub(center);const next=new THREE.Group();next.add(model);next.scale.setScalar(1/sphere.radius)
    if(pivot){scene.remove(pivot);dispose(pivot)}
    pivot=next;scene.add(pivot);activeId=id;activeSha=state.sha256||'';radius=1;elapsed=0;size();document.getElementById('object-name').textContent=typeof state.name==='string'?state.name:'';document.getElementById('lore').textContent=state.caption||'';document.body.classList.add('ready')
    document.title='Kiosk 3D — '+id;document.body.dataset.model=id;showWikiQR(id)
   }finally{loadingId=''}
  }
 }catch(e){console.warn('Kiosk Unified sculpture unavailable; retaining item:',e.message);setTimeout(poll,5000)}
}
poll()
let previous=performance.now(),elapsed=0
function acknowledgeDisplay(now){
 if(document.hidden||!pivot||!activeId||!activeSha||acknowledged)return
 acknowledged=true;notify('unified-ready')
}
function draw(now){requestAnimationFrame(draw);const dt=Math.min((now-previous)/1000,.1);previous=now;if(document.hidden)return;elapsed+=dt;if(pivot&&!qa)pivot.rotation.y=Math.sin(elapsed*Math.PI*2/period)*THREE.MathUtils.degToRad(42);renderer.render(scene,camera);acknowledgeDisplay(now)}
requestAnimationFrame(draw)

if(qa)window.previewAngle=(angle)=>{if(!pivot)return false;pivot.rotation.y=angle;renderer.render(scene,camera);return true}
