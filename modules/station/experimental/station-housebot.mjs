import {lensOutlineElement,updateLensOutline,latchLensTarget,savePresentedOldFrame,animateLensGap,stopLensGap} from './station-housebot-lens-overlay.mjs';
import './mediamtx-webrtc-reader.mjs'
import {attachStationPairedCamera} from './station-paired-video.mjs'
import {roomRigPoints} from './station-housebot-rig.mjs'
import {prepareDense,createDenseRaster} from '/station-housebot-dense.mjs'
const q=id=>document.getElementById(id),svgNS='http://www.w3.org/2000/svg'
const mini=q('housebot-mini'),full=q('station-housebot-view'),audio=document.querySelector('.audio-panel')
let dense=null,denseVersion=null,densePending=null;const rasterDense=createDenseRaster()
function ensureDense(room){const version=room?.denseRoom?.version;if(!version||denseVersion===version||densePending===version)return;densePending=version;fetch('/api/housebot/dense-room',{cache:'no-store',signal:AbortSignal.timeout(15000)}).then(r=>{if(!r.ok)throw Error('Dense room unavailable');return r.json()}).then(j=>{const next=prepareDense(j);if(densePending!==version)return;dense=next;denseVersion=version;densePending=null;render()}).catch(()=>{if(densePending===version)densePending=null})}
const links=[[0,1],[1,2],[2,3],[3,7],[0,4],[4,5],[5,6],[6,8],[11,12],[11,13],[13,15],[12,14],[14,16],[11,23],[12,24],[23,24],[23,25],[25,27],[24,26],[26,28],[27,29],[29,31],[28,30],[30,32]]
function svg(tag,attrs={}){const el=document.createElementNS(svgNS,tag);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));return el}
function node(tag,content,cls){const n=document.createElement(tag);if(content!=null)n.textContent=content;if(cls)n.className=cls;return n}
function skeleton(g,points,project){const coords=points.map(project)
 for(const [a,b] of links){if(!coords[a]||!coords[b])continue;const [x1,y1]=coords[a],[x2,y2]=coords[b];g.append(svg('line',{x1,y1,x2,y2,class:'hb-bone'}))}
 for(const p of coords)if(p)g.append(svg('circle',{cx:p[0],cy:p[1],r:2,class:'hb-joint'}))
}
const age=at=>{const t=Date.parse(at);return Number.isFinite(t)?Math.max(0,Math.round((Date.now()-t)/1000))+'s ago':'No reading'}
let fallbackView=null;try{fallbackView=JSON.parse(localStorage.getItem('th.station.housebot.fallback.view.v1')||'null')}catch{}
let latest=null,yaw=Number.isFinite(fallbackView?.yaw)?fallbackView.yaw:Math.PI/4,pitch=Number.isFinite(fallbackView?.pitch)?fallbackView.pitch:Math.atan(1/Math.sqrt(2)),request=null,timer=null,mode=null,drag=null,roomViewInitialized=Number.isFinite(fallbackView?.yaw)&&Number.isFinite(fallbackView?.pitch)
const rigLinks=[['pelvis','spine'],['spine','neck'],['neck','head'],['neck','left_0'],['left_0','left_1'],['left_1','left_2'],['neck','right_0'],['right_0','right_1'],['right_1','right_2'],['left_0','right_0'],['pelvis','left_leg_0'],['left_leg_0','left_leg_1'],['left_leg_1','left_leg_2'],['left_leg_2','left_leg_3'],['pelvis','right_leg_0'],['right_leg_0','right_leg_1'],['right_leg_1','right_leg_2'],['right_leg_2','right_leg_3'],['left_leg_0','right_leg_0']]
const validVec=p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite)
function drawTrackedRig(g,track,room,project){
 const rig=roomRigPoints(track,room)
 if(!rig)return null
 const coords={}
 for(const [name,v] of Object.entries(rig.joints)){const coord=project(v);if(coord&&coord.slice(0,2).every(Number.isFinite))coords[name]=coord}
 if(!Object.keys(coords).length)return null
 const art=svg('g',{class:'hb-room-rig','aria-label':rig.method==='stereo'?'Two-view triangulated observed pose':rig.method==='single-view'?'Single-view estimated pose; depth provisional':'Inferred monocular pose','data-geometry':rig.method||'monocular','data-joint-filter':rig.filtered?'measurement-bounded':'raw'})
 let count=0;for(const [a,b] of rigLinks){if(!coords[a]||!coords[b])continue;const [x1,y1]=coords[a],[x2,y2]=coords[b];const held=rig.jointStates?.[a]==='held-last-observed'||rig.jointStates?.[b]==='held-last-observed';art.append(svg('line',{x1,y1,x2,y2,class:'hb-room-bone',opacity:held ? .45 : 1,'data-joint-state':held?'held-last-observed':'observed'}));count++}
 for(const [n,v] of Object.entries(coords)){const state=rig.jointStates?.[n]||'raw';art.append(svg('circle',{cx:v[0],cy:v[1],r:n==='head'?3.6:1.8,class:n==='head'?'hb-room-head':'hb-room-joint',opacity:state==='held-last-observed' ? .45 : 1,'data-joint-state':state}))}
 g.append(art);return {count,calibrated:rig.calibrated}
}
function cameraForward(q){
 if(!Array.isArray(q)||q.length!==4||!q.every(Number.isFinite))return null
 const length=Math.hypot(...q);if(length<1e-8)return null
 const [x,y,z,w]=q.map(v=>v/length)
 // Backend camera→room quaternion, xyzw: camera-local +Z is optical
 // forward, +Y down; room Y is up. Do not infer FOV from an orientation.
 return [2*(x*z+w*y),2*(y*z-w*x),1-2*(x*x+y*y)]
}
const cameraRelocating=c=>/mov(?:ed|ing)|re-localiz|relocaliz|last registration unverified/i.test(c.registrationStatus||'')

// Presentation only: current observation and last visual pose are separate.
// Frozen held poses are never fed back to tracking, occupancy, or the ledger.
const HOLD_QUALIFY_MS=2500,HOLD_EXPIRE_MS=2000
const poseBounds=p=>{const j=p.filter(l=>l&&l[2]>.45&&Number.isFinite(l[0])&&Number.isFinite(l[1]));if(j.length<4)return null;return [Math.min(...j.map(l=>l[0])),Math.min(...j.map(l=>l[1])),Math.max(...j.map(l=>l[0])),Math.max(...j.map(l=>l[1]))]}
const boundsIou=(a,b)=>{if(!a||!b)return 0;const i=Math.max(0,Math.min(a[2],b[2])-Math.max(a[0],b[0]))*Math.max(0,Math.min(a[3],b[3])-Math.max(a[1],b[1])),area=x=>Math.max(0,x[2]-x[0])*Math.max(0,x[3]-x[1]);return i/Math.max(.000001,area(a)+area(b)-i)}
function poseAffinity(a,b){const x=a.bounds,y=b.bounds;if(!x||!y)return 0;const i=boundsIou(x,y);if(i>=.12)return .5+i*.5;const d=Math.hypot((x[0]+x[2]-y[0]-y[2])/2,(x[1]+x[3]-y[1]-y[3])/2),size=Math.max(.04,Math.min(Math.hypot(x[2]-x[0],x[3]-x[1]),Math.hypot(y[2]-y[0],y[3]-y[1])));return d<size*.22?.35*(1-d/(size*.22)):0}
const roomAffinity=(a,b)=>a.id===b.id?1:0
export class DisplayPoseHold {
 constructor({affinity=poseAffinity,liveMs=350,gapMs=600,qualifyMs=HOLD_QUALIFY_MS}={}){this.affinity=affinity;this.liveMs=liveMs;this.gapMs=gapMs;this.qualifyMs=qualifyMs;this.tracks=[];this.serial=0}
 reset(){this.tracks=[]}
 // Items carry their actual evidence time, not the video callback or poll time.
 update(items,now=Date.now()){
  this.tracks=this.tracks.filter(t=>now-t.last<=HOLD_EXPIRE_MS)
  const incoming=items.filter(i=>Number.isFinite(i.stamp)&&i.stamp<=now+500&&now-i.stamp<=HOLD_EXPIRE_MS)
  const pairs=[]
  for(let i=0;i<incoming.length;i++)for(let j=0;j<this.tracks.length;j++){const score=this.affinity(incoming[i],this.tracks[j].item);if(score>0)pairs.push({i,j,score})}
  pairs.sort((a,b)=>b.score-a.score)
  const takenI=new Set(),takenJ=new Set()
  for(const p of pairs){
   if(takenI.has(p.i)||takenJ.has(p.j))continue
   // Without source track IDs, near-equal alternatives are ambiguous: do not
   // transfer a prior person's stability or hold to a different skeleton.
   if(incoming[p.i].id==null&&pairs.some(q=>q!==p&&Math.abs(q.score-p.score)<.10&&((q.i===p.i&&q.j!==p.j&&!takenJ.has(q.j))||(q.j===p.j&&q.i!==p.i&&!takenI.has(q.i)))))continue
   const t=this.tracks[p.j],i=incoming[p.i]
   if(i.stamp<t.last)continue
   takenI.add(p.i);takenJ.add(p.j)
   if(i.stamp>t.last){
    if(!t.qualified&&i.stamp-t.last>this.gapMs)t.first=i.stamp
    t.last=i.stamp;t.item=i;t.qualified=t.qualified||t.last-t.first>=this.qualifyMs
   }
   t.present=true
  }
  for(let j=0;j<this.tracks.length;j++)if(!takenJ.has(j))this.tracks[j].present=false
  for(let i=0;i<incoming.length;i++)if(!takenI.has(i)){const item=incoming[i];this.tracks.push({serial:++this.serial,item,first:item.stamp,last:item.stamp,present:true,qualified:this.qualifyMs===0})}
  this.tracks=this.tracks.filter(t=>t.present||t.qualified)
  return this.view(now)
 }
 view(now=Date.now()){
  this.tracks=this.tracks.filter(t=>now-t.last<=HOLD_EXPIRE_MS)
  const live=this.tracks.filter(t=>t.present&&now-t.last<=this.liveMs)
  const out=live.map(t=>({item:t.item,held:false,observedAt:t.last,ageMs:Math.max(0,now-t.last)}))
  for(const t of this.tracks){
   if(live.includes(t)||!t.qualified||now-t.last>HOLD_EXPIRE_MS)continue
   // If a new observed pose plausibly overlaps this anonymous held one,
   // prefer current observation and avoid ghosting a second person.
   if(live.some(q=>this.affinity(q.item,t.item)>0||q.item.bounds&&boundsIou(q.item.bounds,t.item.bounds)>.10))continue
   if(t.item.position&&live.some(q=>q.item.position&&Math.hypot(...q.item.position.map((v,i)=>v-t.item.position[i]))<.45))continue
   out.push({item:t.item,held:true,observedAt:t.last,ageMs:Math.max(0,now-t.last)})
  }
  return out
 }
}
const roomHold=new DisplayPoseHold({affinity:roomAffinity,liveMs:750,gapMs:900})
function roomDisplayTracks(d){
 const now=Date.now(),relocating=new Set((d.cameras||[]).filter(cameraRelocating).map(c=>c.id))
 if(relocating.size)roomHold.tracks=roomHold.tracks.filter(t=>!relocating.has(t.item.source))
 const inputs=(d.trackedPositions||[]).filter(t=>t.trackId!=null&&validVec(t.position)&&!relocating.has(t.source)).map(t=>({id:String(t.trackId),source:t.source,position:t.position,stamp:Date.parse(t.observedAt),track:t}))
 return [...roomHold.update(inputs,now).map(x=>({...x.item.track,displayHeld:x.held,displayEvidenceAgeMs:x.ageMs})),...(d.trackedPositions||[]).filter(t=>t.trackId==null&&validVec(t.position)&&!relocating.has(t.source))]
}
function cameraTilt(c){const v=cameraForward(c.orientation);if(!v||cameraRelocating(c))return '';const elevation=Math.atan2(v[1],Math.hypot(v[0],v[2]))*180/Math.PI;return Math.abs(elevation)<1?'Forward level':Math.round(Math.abs(elevation))+'° '+(elevation<0?'down':'up')}
function cameraDisplayName(c){return c.displayName||(c.id.charAt(0).toUpperCase()+c.id.slice(1))}
function drawCameraFrustum(g,cam,project,length){
 const f=cam.frustum;if(!f||!Array.isArray(f.rays)||f.rays.length<4||!validVec(f.origin))return false
 const origin=project(f.origin),boundary=f.rays.map(v=>validVec(v)?project(f.origin.map((x,i)=>x+v[i]*length)):null)
 if(!origin||!origin.slice(0,2).every(Number.isFinite)||boundary.some(p=>!p||!p.slice(0,2).every(Number.isFinite)))return false
 const wire=svg('g',{'data-camera-frustum':cam.id,'aria-label':cameraDisplayName(cam)+' calibrated native camera view frustum, display depth'})
 const outline='M'+boundary.map(p=>p.slice(0,2).join(',')).join('L')+'Z'+(f.corners||[]).map(i=>{const p=boundary[i];return p?'M'+origin.slice(0,2).join(',')+'L'+p.slice(0,2).join(','):''}).join('')
 const path={d:outline,fill:'none','stroke-linejoin':'round','stroke-linecap':'round','vector-effect':'non-scaling-stroke'}
 wire.append(svg('path',{...path,stroke:'#000','stroke-width':'4'}),svg('path',{...path,stroke:cam.offline===true?'var(--hb-camera-base)':'var(--hb-camera-live)','stroke-width':'2'}))
 g.append(wire);return true
}
function drawCamera(s,cam,room,project,length,showFrustum=false){
 const [x,y]=project(cam.position),relocating=cameraRelocating(cam),g=svg('g',{class:'hb-map-camera'+(relocating?' hb-camera-relocating':''),'data-camera-id':cam.id,'aria-label':cameraDisplayName(cam)+(relocating?' last registered camera estimate':' provisional camera pose')})
 const plane=room.floor?.plane,N=plane?.normal
 if(N&&Math.abs(N[1])>.01){const [px,py]=project([cam.position[0],(-plane.offset-N[0]*cam.position[0]-N[2]*cam.position[2])/N[1],cam.position[2]]);g.append(svg('line',{x1:x,y1:y,x2:px,y2:py,class:'hb-camera-stem'}));g.append(svg('circle',{cx:px,cy:py,r:2,class:'hb-camera-anchor'}))}
 const frustum=showFrustum&&!relocating&&drawCameraFrustum(g,cam,project,length)
 const v=relocating||frustum?null:cameraForward(cam.orientation)
 if(v){
  const end=cam.position.map((p,i)=>p+length*v[i]),[ex,ey]=project(end),dx=ex-x,dy=ey-y,mag=Math.hypot(dx,dy)
  g.append(svg('line',{x1:x,y1:y,x2:ex,y2:ey,class:'hb-camera-forward'}))
  if(mag>7){const ux=dx/mag,uy=dy/mag,h=8,w=4,backX=ex-h*ux,backY=ey-h*uy;g.append(svg('polygon',{points:[[ex,ey],[backX-uy*w,backY+ux*w],[backX+uy*w,backY-ux*w]].map(p=>p.join(',')).join(' '),class:'hb-camera-arrow-head'}))}
  else g.append(svg('circle',{cx:ex,cy:ey,r:2.5,class:'hb-camera-arrow-head'}))
 }
 g.append(svg('rect',{x:x-5,y:y-5,width:10,height:10,rx:2,class:'hb-camera-marker'}))
 const name=cameraDisplayName(cam),view=s.viewBox.baseVal,left=view.x,right=left+view.width,top=view.y,bottom=top+view.height,anchor=x+name.length*6.6+10>right?'end':'start';
 const label=svg('text',{x:Math.min(right-5,Math.max(left+5,x+(anchor==='end'?-7:7))),y:Math.max(top+14,Math.min(bottom-6,y-7)),'text-anchor':anchor,class:'hb-camera-label'});label.textContent=name;g.append(label)
 const title=svg('title');title.textContent=cameraDisplayName(cam)+' · '+(cam.registrationStatus||'Provisional registration')+(cameraTilt(cam)?' · optical axis '+cameraTilt(cam):' · current view direction unavailable');g.append(title);s.append(g)
}
function orientEnvelope(points){
 if(roomViewInitialized||!points?.length)return
 const mx=points.reduce((n,p)=>n+p[0],0)/points.length,mz=points.reduce((n,p)=>n+p[2],0)/points.length
 let xx=0,zz=0,xz=0
 for(const p of points){const x=p[0]-mx,z=p[2]-mz;xx+=x*x;zz+=z*z;xz+=x*z}
 // Align the actual long axis largely across the display, retaining a diagonal elevated view.
 let angle=.5*Math.atan2(2*xz,xx-zz);if(angle<0)angle+=Math.PI
 yaw=Math.PI-angle-Math.PI/12;pitch=Math.PI/4;roomViewInitialized=true
}

let splatFrame=null,splatFailed=false,splatStarted=0,splatHost=null,splatAcceptedDocument=null,splatContextRecovery=false,splatResumeFrame=null
function activeRoomTarget(){
 if(document.documentElement.dataset.crtSuspended==='true')return null
 if(!full.hidden)return q('hb-room-scene')
 return !mini.hidden&&!document.querySelector('.body-grid').hidden?q('hb-mini-scene'):null
}
function clearSplatHost(host){if(host)for(const child of [...host.children])if(child.classList.contains('hb-splat-overlay')||child.classList.contains('hb-splat-status')||child.classList.contains('hb-loading-room-wireframe'))child.remove()}
function releaseSplat(){if(splatFrame){try{splatFrame.contentWindow?.roomViewer?.dispose()}catch{};splatFrame.remove()}clearSplatHost(splatHost);splatHost=null;splatFrame=null;splatFailed=false;splatStarted=0;splatAcceptedDocument=null;splatContextRecovery=false;splatResumeFrame=null}
function placeSplat(target){
 if(splatHost!==target){clearSplatHost(splatHost);if(splatFrame&&splatFrame.parentElement!==target){
   // Atomic DOM move preserves the frame document, WebGL context and camera state.
   // Older browsers release before remount; never allocate two room viewers.
   try{if(typeof target.moveBefore!=='function')throw Error('Atomic move unavailable');target.moveBefore(splatFrame,null)}catch{releaseSplat()}
 }splatHost=target}
}
function updateSplatControls(target){
 try{const controls=splatFrame?.contentDocument?.getElementById('controls');if(controls){const display='none';if(controls.style.display!==display)controls.style.display=display}}catch{}
}
function acceptedSplatDocument(){try{return !!splatAcceptedDocument&&splatFrame?.contentDocument===splatAcceptedDocument}catch{return false}}
function splatStatus(target,failed=false,keepAccepted=false){
 const kind=failed?'error':'loading';let status=target.querySelector('.hb-splat-status');
 if(status?.dataset.state!==kind){status=node('div',null,'hb-splat-status');status.dataset.state=kind;status.setAttribute('role','status');status.setAttribute('aria-live','polite');status.setAttribute('aria-label',failed?'Room reconstruction unavailable':'Loading room');if(failed){const retry=node('button','Retry','hb-splat-retry');retry.type='button';retry.addEventListener('click',()=>{releaseSplat();splatRoom(target,latest||{cameras:[]})});status.append(retry)}}
 // Never paint unmeasured geometry, camera frustums, or pins over a missing scene.
 // Retain the actual last accepted frame only while its document/context is still viable.
 for(const child of [...target.children])if(child!==splatFrame&&child!==status&&!child.classList.contains('glimmer-console')&&!child.classList.contains('hb-cloud-console'))child.remove();
 if(!keepAccepted)splatFrame?.classList.remove('hb-splat-ready');target.classList.toggle('hb-room-awaiting',!keepAccepted);
 if(!status.isConnected)target.append(status);
 q(target.id==='hb-mini-scene'?'hb-mini-caption':'hb-scene-caption').textContent='';
}

// Existing room-view projection; purple measured outlines never imply a closed wall.
function drawProvisionalRoomPlanes(s,d,project){
 // The ready room overlay keeps cameras and pins, never automatic structural lines.
 if(s.classList.contains('hb-splat-overlay'))return;
 const p=d.provisionalRoomPlanes;if(!p?.provisional||p.isAuthoritative!==false||p.model!=='RoomFormer official SceneCAD'||p.segments?.length!==4)return;
 const g=svg('g',{class:'hb-provisional-room-planes','aria-label':'Provisional RoomFormer floorplan','pointer-events':'none'});
 for(const e of p.segments){const a=project(e.a),b=project(e.b);if(!a||!b||![a[0],a[1],b[0],b[1]].every(Number.isFinite))continue;g.append(svg('line',{x1:a[0],y1:a[1],x2:b[0],y2:b[1],stroke:'#9455ff','stroke-width':2.5,'stroke-opacity':1,'stroke-linecap':'round'}))}
 const labels=p.outline.map(project).filter(v=>v&&Number.isFinite(v[0])&&Number.isFinite(v[1])),v=labels.sort((a,b)=>a[1]-b[1])[0];
 s.append(g)
}

// Same room camera projection and SVG skeleton overlay as the existing Station.
// These are direct neural world hypotheses, not legacy measured tracks.
const directLinks=[[0,1],[0,2],[0,3],[3,4],[4,5],[2,6],[6,7],[7,8],[0,9],[9,10],[10,11],[2,12],[12,13],[13,14]];
function drawDirectPoseHypotheses(s,d,project){
 for(const p of d.directPoseHypotheses||[]){
  if(p.cameraOverlayEligible!==true||p.officialImageOverlayEligible!==true||p.provisional!==true||!Array.isArray(p.joints)||p.joints.length!==15||Date.now()-Date.parse(p.observedAt)>1500||Date.parse(p.observedAt)-Date.now()>500)continue;
  const coords=p.joints.map(project),g=svg('g',{class:'hb-direct-pose-hypothesis','aria-label':'Direct 3D pose hypothesis; camera exposure timing unverified','data-confidence':p.confidence});
  for(const [a,b] of directLinks){if(!coords[a]||!coords[b])continue;const [x1,y1]=coords[a],[x2,y2]=coords[b];g.append(svg('line',{x1,y1,x2,y2,stroke:'#000','stroke-width':4,'stroke-linecap':'round'}));g.append(svg('line',{x1,y1,x2,y2,stroke:'#6faaff','stroke-width':2,'stroke-dasharray':'4 2','stroke-linecap':'round'}))}
  for(const v of coords)if(v)g.append(svg('circle',{cx:v[0],cy:v[1],r:2,fill:'#6faaff',stroke:'#000','stroke-width':1}));
  s.append(g)
 }
}

function drawTracks(s,d,project){
 const tracks=roomDisplayTracks(d)
 for(const [index,track] of tracks.entries()){
   const point=project(track.position);if(!point)continue
   const [x,y]=point,g=svg('g',{class:'hb-tracked-position','aria-label':(track.displayHeld?'Held last observed pose':'Provisional estimated position')+' '+(index+1),'data-track-id':track.trackId??'','data-pose-state':track.displayHeld?'held':'live','data-evidence-age-ms':track.displayEvidenceAgeMs,opacity:track.displayHeld ? .72 : 1})
   g.append(svg('circle',{cx:x,cy:y,r:8,class:'hb-position-ring'}))
   const pose=drawTrackedRig(g,track,d.room,project)
   if(!pose)g.append(svg('circle',{cx:x,cy:y,r:4,class:'hb-position-dot'}))
   s.append(g)
 }
 for(const p of d.poses3d||[])skeleton(s,p.landmarks,project);drawDirectPoseHypotheses(s,d,project)
}
export function observedBodyCapsules(d,now=Date.now()){
 const bodies=[],valid=p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite),dist=(a,b)=>Math.hypot(...a.map((v,i)=>v-b[i])),relocating=new Set((d.cameras||[]).filter(c=>/mov(?:ed|ing)|re-localiz|relocaliz|last registration unverified/i.test(c.registrationStatus||'')).map(c=>c.id))
 for(const t of d.trackedPositions||[]){
  const stamp=Date.parse(t.observedAt),rig=t.rigPose,rigTime=Date.parse(rig?.observedAt)
  if(t.observationState!=='observed'||t.confirmed!==true||!Number.isFinite(stamp)||now-stamp>750||now-stamp< -500||!Number.isFinite(rigTime)||now-rigTime>750||now-rigTime< -500||Math.abs(stamp-rigTime)>750||[t.source,...(Array.isArray(t.sources)?t.sources:[])].some(x=>relocating.has(x))||!['room-absolute, two-view triangulated','room-absolute, single-view provisional depth'].includes(rig.space))continue
  const base=rig.filteredAt===rig.observedAt&&rig.filteredJoints?rig.filteredJoints:rig.joints;if(!base)continue;const j={...base};if(rig.filteredAt===rig.observedAt)for(const [k,v] of Object.entries(rig.displayJoints||{}))if(rig.jointStates?.[k]==="derived-observed"&&valid(v))j[k]=v
  const core=['head','neck','pelvis','left_leg_0','left_leg_1','left_leg_2','left_leg_3','right_leg_0','right_leg_1','right_leg_2','right_leg_3'].map(k=>j[k]).filter(valid)
  if(!core.length)continue
  let a=core[0],b=core[0],span=0
  for(const x of core)for(const y of core){const r=dist(x,y);if(r>span){span=r;a=x;b=y}}
  const shoulder=valid(j.left_0)&&valid(j.right_0)?dist(j.left_0,j.right_0):null,radius=Math.max(.38,Math.min(1.15,shoulder===null?.5:shoulder*.72+.20))
  bodies.push({a,b,radius,joints:Object.fromEntries(Object.entries(j).filter(([,p])=>valid(p))),visualHull:t.visualHull,method:rig.space==='room-absolute, two-view triangulated'?'joint-fitted-stereo':'joint-fitted-single-view'})
  if(bodies.length>=4)break
 }
 return bodies
}
function drawSourceProjections(s,d,project){
 const ring=points=>{const a=points.map(project);return a.every(p=>p&&p.slice(0,2).every(Number.isFinite))?'M'+a.map(p=>p.slice(0,2).join(',')).join('L')+'Z':''}
 for(const x of d.personProjections||[]){
  const g=svg('g',{'data-projected-source':x.source,'data-source-observation-id':x.sourceObservationId,'aria-label':x.source+' observed upright 2D person projection'})
  for(const poly of x.polygons){const path=[ring(poly.outer),...poly.holes.map(ring)].join('');if(path)g.append(svg('path',{d:path,fill:'#fff','fill-opacity':'.34',stroke:'#fff','stroke-opacity':'.75','stroke-width':'1','fill-rule':'evenodd'}))}
  const joints=x.joints.map(p=>p?project(p):null)
  for(const [a,b] of links){const p=joints[a],q=joints[b];if(!p||!q)continue;g.append(svg('line',{x1:p[0],y1:p[1],x2:q[0],y2:q[1],stroke:'#fff','stroke-width':'1.5','stroke-linecap':'round'}))}
  for(const p of joints)if(p)g.append(svg('circle',{cx:p[0],cy:p[1],r:1.5,fill:'#fff'}))
  s.append(g)
 }
}
function drawMotionMarkers(s,d,project){
 for(const m of d.motionMarkers||[]){if(Date.now()-Date.parse(m.observedAt)>750||!validVec(m.ground))continue;const p=project(m.ground);if(!p||!p.slice(0,2).every(Number.isFinite))continue;const g=svg('g',{'data-motion-track':m.trackId,'aria-label':'Filtered observed ground position, one-second Kalman velocity and vertical body axis'});g.append(svg('circle',{cx:p[0],cy:p[1],r:5,fill:'none',stroke:'#8acaff','stroke-width':1.5}));const top=m.top&&project(m.top);if(top&&top.slice(0,2).every(Number.isFinite))g.append(svg('line',{x1:p[0],y1:p[1],x2:top[0],y2:top[1],stroke:'#b5dcff','stroke-width':1,'stroke-opacity':'.9'}));const end=m.velocityEnd&&project(m.velocityEnd);if(end&&end.slice(0,2).every(Number.isFinite)){const dx=end[0]-p[0],dy=end[1]-p[1],len=Math.hypot(dx,dy);if(len>2){const ux=dx/len,uy=dy/len,sz=Math.min(7,len*.35), uncertain=!(m.velocityMahalanobisSquared>=5.991),attr={stroke:'#58a8ff','stroke-width':1.7,'stroke-opacity':uncertain?'.48':'1','stroke-dasharray':uncertain?'3 3':'none',fill:'none'};g.append(svg('path',{...attr,d:'M'+p[0]+','+p[1]+'L'+end[0]+','+end[1]+'M'+(end[0]-ux*sz-uy*sz*.5)+','+(end[1]-uy*sz+ux*sz*.5)+'L'+end[0]+','+end[1]+'L'+(end[0]-ux*sz+uy*sz*.5)+','+(end[1]-uy*sz-ux*sz*.5)}))}}s.append(g)}
}
// Project the stored search-center through the same actual map camera as all other markers.
function drawSpatialPins(s,d,project){
 for(const pin of d.spatialPins||[]){if(!validVec(pin.point)||typeof pin.label!=='string')continue;const p=project(pin.point);if(!p||!p.slice(0,2).every(Number.isFinite))continue;
  const g=svg('g',{class:'hb-spatial-pin','data-spatial-pin':pin.id,'aria-label':pin.label+' (spatial candidate)'}),dot=svg('circle',{cx:p[0],cy:p[1],r:4,class:'hb-spatial-pin-dot'});g.append(dot);s.append(g)
 }
}
// The measured-only native viewer is static/on-demand and reports triangles,
// not Gaussian splats. One completed frame is its actual readiness witness.
export function roomViewerReady(stats){
 return stats?.geometryMode==='measured-only'?Number.isSafeInteger(stats.measuredFaces)&&stats.measuredFaces>0&&stats.frame>=1:!!stats?.splats&&stats.frame>=3;
}
function splatRoom(target,d){
 placeSplat(target);
 if(splatFailed){splatStatus(target,true);return true}
 if(!splatFrame){
   splatFrame=node('iframe',null,'hb-splat-frame');splatFrame.title='Local Gaussian reconstruction of the measured room';splatFrame.src='/housebot/splat-viewer/index.html?embed=1&view=reverse&cut=1&roomWireframe=0&stationPresentation=1';splatStarted=Date.now()
   const frame=splatFrame;frame.addEventListener('error',()=>{if(splatFrame!==frame)return;const host=splatHost||target;releaseSplat();splatFailed=true;splatStatus(host,true)})
   target.append(splatFrame)
 }
 updateSplatControls(target);
 let viewer,stats,loadError
 try{viewer=splatFrame.contentWindow?.roomViewer;stats=viewer?.stats();loadError=splatFrame.contentWindow?.roomViewerLoadError}catch{}
 const accepted=acceptedSplatDocument(),ready=viewerReadyForPresentation(viewer,stats);
 if(!ready){
   // The timeout belongs to the initial load, not to a viewer that already rendered a good room.
   if(loadError||(!accepted&&!splatContextRecovery&&Date.now()-splatStarted>120000)){releaseSplat();splatFailed=true;splatStatus(target,true)}
   else splatStatus(target,false,accepted&&!splatContextRecovery)
   return true
 }
 const w=splatFrame.clientWidth,h=splatFrame.clientHeight
 if(!w||!h){splatStatus(target,false,accepted&&!splatContextRecovery);return true}
 if(typeof viewer.setObservedBodies==="function")viewer.setObservedBodies([])
 if(typeof viewer.setForestTracks==="function"){
  const eligible=new Set((d.cameras||[]).filter(c=>c.geometryStatus?.validForWorldGeometry===true).map(c=>c.id));
  const tracks=(d.trackedPositions||[]).filter(t=>eligible.has(t.source));
  const explicitNoPerson=(d.cameras||[]).length===2&&d.cameras.every(c=>c.status==='live'&&c.feed?.detections===0&&Date.now()-Date.parse(c.feed.observedAt)<1000);
  viewer.setForestTracks(tracks,explicitNoPerson);
 }
 // The iframe callback runs synchronously after the WebGL and architecture frame are drawn.
 try{splatFrame.contentWindow.stationRoomFrameCallback=onStationRoomFrame}catch{}
 return paintSplatOverlay(target,d,viewer,stats,w,h)
}
let lastOverlayHost=null,lastOverlayData=null,lastOverlayKey=null
function onStationRoomFrame(){
 const target=splatHost,d=latest;if(!target||!d||!splatFrame||splatFrame.parentElement!==target||activeRoomTarget()!==target)return
 const viewer=splatFrame.contentWindow?.roomViewer,stats=viewer?.stats(),w=splatFrame.clientWidth,h=splatFrame.clientHeight
 if(!viewerReadyForPresentation(viewer,stats)||!w||!h)return
 paintSplatOverlay(target,d,viewer,stats,w,h)
}
function viewerReadyForPresentation(viewer,stats){
 let lost=false;try{lost=viewer?.renderer?.getContext?.()?.isContextLost()===true}catch{}
 if(lost){splatContextRecovery=true;splatResumeFrame=null;return false}
 if(splatContextRecovery){
  if(!roomViewerReady(stats))return false;
  if(splatResumeFrame===null){splatResumeFrame=stats.frame;requestAnimationFrame(()=>{try{viewer.requestRender?.()}catch{}});return false}
  if(stats.frame===splatResumeFrame)return false;
  splatContextRecovery=false;splatResumeFrame=null;
 }
 return roomViewerReady(stats)
}
function paintSplatOverlay(target,d,viewer,stats,w,h){
 try{splatAcceptedDocument=splatFrame.contentDocument}catch{splatAcceptedDocument=null}target.classList.remove('hb-room-awaiting');

 const key=[stats.forestEnabled,w,h,...viewer.camera.matrixWorld.elements,...viewer.camera.projectionMatrix.elements].join(',')
 if(lastOverlayHost===target&&lastOverlayData===d&&lastOverlayKey===key&&target.querySelector('.hb-splat-overlay'))return true
 lastOverlayHost=target;lastOverlayData=d;lastOverlayKey=key
 if(stats.forestEnabled&&!(d.directPoseHypotheses||[]).length&&!d.provisionalRoomPlanes?.segments?.length){
  for(const child of [...target.children])if(child!==splatFrame&&!child.classList.contains('glimmer-console')&&!child.classList.contains('hb-cloud-console'))child.remove()
  splatFrame.classList.add('hb-splat-ready');return true
 }
 const project=p=>{if(!validVec(p))return null;const a=viewer.project(p);return [a.x,a.y,a.depth]}
 const s=svg('svg',{viewBox:'0 0 '+w+' '+h,preserveAspectRatio:'none',class:'hb-splat-overlay',role:'img','aria-label':'Camera axes and inferred tracked positions projected by the actual room viewer camera'})
 const measured=stats.geometryMode==='measured-only',span=measured?viewer.viewState().baseRadius*2:Math.max(...stats.bounds.max.map((v,i)=>v-stats.bounds.min[i]))
 if(d.room)drawProvisionalRoomPlanes(s,d,project);
 drawSpatialPins(s,d,project)
 if(d.room)for(const cam of (d.mapCameras||d.cameras||[]).filter(c=>validVec(c.position)))drawCamera(s,cam,d.room,project,Math.max(.1,span*.095),true)
 if(d.room){drawMotionMarkers(s,d,project);drawDirectPoseHypotheses(s,d,project)}
 for(const child of [...target.children])if(child!==splatFrame&&!child.classList.contains('glimmer-console')&&!child.classList.contains('hb-cloud-console'))child.remove()
 splatFrame.title=measured?'Local measured room reconstruction':'Local Gaussian reconstruction of the measured room';splatFrame.classList.add('hb-splat-ready');target.append(s);q(target.id==='hb-mini-scene'?'hb-mini-caption':'hb-scene-caption').textContent=(measured?'Measured room · '+stats.measuredFaces.toLocaleString()+' measured triangles':(stats.geometryMode==='measured-hybrid'?'Provisional measured geometry + Gaussian appearance':'Provisional Gaussian reconstruction')+' · '+stats.splats.toLocaleString()+' measured splats')+' · '+(stats.cutaway?'display-only cutaway · ':'')+'Unobserved areas remain incomplete · live camera axes and inferred positions use the same 3D camera'
 return true
}
function scene(target,d,compact){
 if(!compact){splatRoom(target,d);return}
 const s=svg('svg',{viewBox:'0 0 640 350',role:'img','aria-label':d.room?.visibilityEnvelope?'Elevated observed visibility envelope, not a surveyed room boundary':d.room?.walls?.length?'Isometric provisional observed vertical surfaces and floor':d.room?.floor?'Isometric observed floor and provisional tracking':d.room?'Measured sparse room point cloud':'Uncalibrated camera views'})
 if(d.room?.points?.length){
  const all=d.room.points,envelope=d.room.visibilityEnvelope?.outline,hasEnvelope=!!envelope?.length,footprints=hasEnvelope?[envelope]:d.room.floor?.outlines||[],lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity],measured=dense
  if(hasEnvelope)orientEnvelope(envelope)
  const floor=footprints.flat(),cameras=(d.mapCameras||d.cameras).filter(c=>c.position),walls=d.room.walls||[],wallVertices=walls.flatMap(w=>[w.a,w.b,[w.a[0],w.a[1]+w.height,w.a[2]],[w.b[0],w.b[1]+w.height,w.b[2]]])
  const framing=floor.length?[...floor,...(hasEnvelope?[]:wallVertices),...(measured?.boundsSample||[]),...cameras.map(c=>c.position)]:all
  for(const p of framing)for(let i=0;i<3;i++){lo[i]=Math.min(lo[i],p[i]);hi[i]=Math.max(hi[i],p[i])}
  const directionLength=Math.max(.2,Math.max(...hi.map((h,i)=>h-lo[i]))*.19)
  if(floor.length)for(const camera of cameras){const v=cameraRelocating(camera)?null:cameraForward(camera.orientation);if(!v)continue;const end=camera.position.map((p,i)=>p+directionLength*v[i]);framing.push(end);for(let i=0;i<3;i++){lo[i]=Math.min(lo[i],end[i]);hi[i]=Math.max(hi[i],end[i])}}
  const center=lo.map((x,i)=>(x+hi[i])/2),c=Math.cos(yaw),n=Math.sin(yaw),cp=Math.cos(pitch),sp=Math.sin(pitch)
  const rotate=p=>{let x=p[0]-center[0],y=p[1]-center[1],z=p[2]-center[2],rx=x*c-z*n,rz=x*n+z*c;return [rx,-(y*cp-rz*sp),y*sp+rz*cp]}
  const projected=framing.map(rotate),xs=projected.map(p=>p[0]).sort((a,b)=>a-b),ys=projected.map(p=>p[1]).sort((a,b)=>a-b)
  const i=floor.length?0:Math.floor(xs.length*.015),j=xs.length-1-i,mx=(xs[i]+xs[j])/2,my=(ys[i]+ys[j])/2,scale=Math.min(540/Math.max(xs[j]-xs[i],1e-6),282/Math.max(ys[j]-ys[i],1e-6))
  const project=p=>{if(!p)return null;const [x,y,z]=rotate(p);return [320+(x-mx)*scale,174+(y-my)*scale,z]}
  for(const outline of footprints){
   const coords=outline.map(project).map(([x,y])=>x.toFixed(2)+','+y.toFixed(2)).join(' ')
   s.append(svg('polygon',{points:coords,class:hasEnvelope?'hb-floor-outline hb-visibility-envelope':'hb-floor-outline'}))
  }
  if(measured){
   const hd=p=>(p[0]-center[0])*n+(p[2]-center[2])*c,depths=floor.map(hd).sort((a,b)=>a-b),cut=depths[Math.floor(depths.length/2)]??0
   const key=denseVersion+'|'+[yaw,pitch,scale,mx,my,...center].map(v=>v.toFixed(5)).join('|')
   const image=rasterDense(measured,project,p=>hd(p)>cut,key)
   s.append(svg('image',{href:image,x:0,y:0,width:640,height:350,class:'hb-dense-room','aria-label':'Provisional two-view colored dense depth reconstruction'}))
   if(hasEnvelope)for(const outline of footprints)s.append(svg('polygon',{points:outline.map(project).map(([x,y])=>x.toFixed(2)+','+y.toFixed(2)).join(' '),class:'hb-dense-envelope-edge'}))
  }
  // Sparse measured landmarks, not invented walls. Keep them secondary to the observed floor.
  const step=Math.max(1,Math.ceil(all.length/(compact?900:3000))),parts=[]
  for(let i=0;i<all.length;i+=step){const [x,y]=project(all[i]);parts.push('M'+x.toFixed(1)+' '+y.toFixed(1)+'h.8')}
  s.append(svg('path',{d:parts.join(' '),class:'hb-cloud'+(floor.length?' hb-cloud-secondary':'')+(walls.length?' hb-cloud-has-walls':'')+(hasEnvelope?' hb-cloud-envelope':'')+(measured?' hb-cloud-dense':'')}))
  // Each individual measured surface is shown, never an inferred enclosing room.
  // Sort back-to-front in the current orthographic view.
  const horizontalDepth=p=>(p[0]-center[0])*n+(p[2]-center[2])*c,depths=floor.map(horizontalDepth).sort((a,b)=>a-b),cut=depths[Math.floor(depths.length/2)]??0
  const surfaces=walls.map((w,index)=>({w,index,foreground:(horizontalDepth(w.a)+horizontalDepth(w.b))/2>cut,p:[w.a,w.b,[w.b[0],w.b[1]+w.height,w.b[2]],[w.a[0],w.a[1]+w.height,w.a[2]]].map(project)})).sort((a,b)=>a.p.reduce((sum,p)=>sum+p[2],0)-b.p.reduce((sum,p)=>sum+p[2],0))
  for(const {w,p,index,foreground} of surfaces){
   const face=svg('polygon',{points:p.map(([x,y])=>x.toFixed(2)+','+y.toFixed(2)).join(' '),class:'hb-wall-face'+(foreground?' hb-wall-foreground':'')+(hasEnvelope?' hb-wall-evidence':'' )+(measured?' hb-wall-dense':''),'data-surface-index':index})
   const title=svg('title');title.textContent='Provisional observed vertical surface'+(w.observations?' · '+w.observations+' supporting points':'');face.append(title);s.append(face)
  }

  drawProvisionalRoomPlanes(s,d,project)
  drawSpatialPins(s,d,project)
  for(const cam of cameras)drawCamera(s,cam,d.room,project,directionLength)
  drawDirectPoseHypotheses(s,d,project)
 }else{
  const rows=d.pose2d||[],width=590/Math.max(rows.length,1)
  rows.forEach((row,i)=>{const left=24+i*width,w=width-12,top=40,h=272,aspect=row.frameWidth>0&&row.frameHeight>0?row.frameWidth/row.frameHeight:1
   const fw=Math.min(w,h*aspect),fh=fw/aspect,ox=left+(w-fw)/2,oy=top+(h-fh)/2
   s.append(svg('rect',{x:ox,y:oy,width:fw,height:fh,rx:6,class:'hb-camera-frame'}))
   const label=svg('text',{x:left+5,y:26,class:'hb-svg-label'});label.textContent=row.source+(row.stale?' / stale':' / camera coordinates');s.append(label)
   // No independent camera skeleton when the common 3D hypothesis is unavailable.
   if(!row.poses?.length){const t=svg('text',{x:left+w/2,y:hintY(),class:'hb-svg-label','text-anchor':'middle'});t.textContent=row.stale?'No fresh pose':'No person detected';s.append(t)}
  })
  if(!rows.length){const t=svg('text',{x:320,y:175,'text-anchor':'middle',class:'hb-svg-label'});t.textContent='Waiting for sensor observations';s.append(t)}
 }
 if(!compact&&splatFrame?.parentElement===target){for(const child of [...target.children])if(child!==splatFrame&&!child.classList.contains('glimmer-console')&&!child.classList.contains('hb-cloud-console'))child.remove();target.append(s)}else target.replaceChildren(s)
}
function hintY(){return 176}
const cameraCards=new Map()
// Blocked recursive image composition (BRIC): horizontal/vertical slicing trees
// preserve every native aspect and the fixed gutter, with a common bounding box.
// Reference: Xiao et al., Mixed-Initiative Photo Collage Authoring (HPL-2008-199),
// section 4. Existing media cards are never moved or recreated.
export function packCameraFrames(aspects,width,height,gap=0){
 if(!aspects.length||!(width>0&&height>0))return {height:0,frames:[]}
 const count=aspects.length
 gap=Math.max(0,Math.min(gap,width/(count+1),height/(count+1)))
 // A slicing subtree has the affine bound height = slope * width + offset.
 const leaves=aspects.map((a,index)=>({index,slope:1/(Number.isFinite(a)&&a>0?a:1),offset:0}))
 function join(a,b,axis){
  if(axis==='row'){
   const slope=1/(1/a.slope+1/b.slope)
   return {a,b,axis,slope,offset:slope*(a.offset/a.slope+b.offset/b.slope-gap)}
  }
  return {a,b,axis,slope:a.slope+b.slope,offset:a.offset+b.offset+gap}
 }
 let best=null
 function consider(tree){
  const w=Math.min(width,(height-tree.offset)/tree.slope),h=tree.slope*w+tree.offset
  if(!(w>0&&h>0))return
  const frames=Array(count)
  function visit(node,x,y,w,h){
   if(!(w>0&&h>0))return false
   if(node.index!==undefined){frames[node.index]={x,y,width:w,height:h};return true}
   const a=node.a,b=node.b
   if(node.axis==='row'){
    const aw=(h-a.offset)/a.slope,bw=(h-b.offset)/b.slope
    return visit(a,x,y,aw,h)&&visit(b,x+aw+gap,y,bw,h)
   }
   const ah=a.slope*w+a.offset,bh=b.slope*w+b.offset
   return visit(a,x,y,w,ah)&&visit(b,x,y+ah+gap,w,bh)
  }
  if(!visit(tree,(width-w)/2,0,w,h))return
  const area=frames.reduce((sum,f)=>sum+f.width*f.height,0)
  // Lexicographic max-min fairness: make the smallest native-aspect tile
  // as large as possible; maximize used area next, then geometric balance.
  const minimum=Math.min(...frames.map(f=>f.width*f.height))
  const balance=frames.reduce((sum,f)=>sum+Math.log(f.width*f.height),0)/count
  if(!best||minimum>best.minimum+1e-6||Math.abs(minimum-best.minimum)<=1e-6&&(area>best.area+1e-6||Math.abs(area-best.area)<=1e-6&&balance>best.balance))
   best={area,minimum,balance,height:h,frames}
 }
 // Exhaustively enumerate stable-order slicing trees for small camera sets.
 // For larger sets the same BRIC solver evaluates the standard shelf families,
 // avoiding Catalan growth while still admitting every feed.
 if(count<=6){
  const memo=new Map()
  function trees(lo,hi){
   if(hi-lo===1)return [leaves[lo]]
   const key=lo+':'+hi;if(memo.has(key))return memo.get(key)
   const out=[]
   for(let k=lo+1;k<hi;k++)for(const a of trees(lo,k))for(const b of trees(k,hi)){
    out.push(join(a,b,'row'),join(a,b,'column'))
   }
   memo.set(key,out);return out
  }
  for(const tree of trees(0,count))consider(tree)
 }else{
  for(const axis of ['row','column'])for(let size=1;size<=count;size++)for(const remainderFirst of [false,true]){
   const groups=[];let start=0
   if(remainderFirst&&count%size){groups.push(leaves.slice(0,count%size));start=count%size}
   for(let i=start;i<count;i+=size)groups.push(leaves.slice(i,i+size))
   const subtrees=groups.map(g=>g.reduce((a,b)=>join(a,b,axis)))
   consider(subtrees.reduce((a,b)=>join(a,b,axis==='row'?'column':'row')))
  }
 }
 return best?{height:best.height,frames:best.frames}:{height:0,frames:[]}
}
// Vertical gravity: keep every chosen width/height and horizontal position; an
// unavailable blank slot does not prevent a visible tile from moving upward.
export function compactCameraFrames(frames,visible,gap=0){
 const ordered=frames.map((frame,index)=>({frame,index})).filter(x=>visible[x.index]).sort((a,b)=>a.frame.y-b.frame.y||a.frame.x-b.frame.x||a.index-b.index)
 const result=frames.map(f=>({...f})),placed=[]
 for(const {frame,index} of ordered){
  const blockers=placed.filter(p=>Math.min(p.x+p.width,frame.x+frame.width)-Math.max(p.x,frame.x)>1e-7)
  const y=Math.max(0,...blockers.map(p=>p.y+p.height+gap))
  const next={...frame,y:Math.min(frame.y,y)};result[index]=next;placed.push(next)
 }
 return {height:Math.max(0,...placed.map(f=>f.y+f.height)),frames:result}
}
// Round only convex vertices of the visible rectangle union. A corner adjacent
// to another tile (including a T-junction or a concave notch) stays square.
export function cameraMosaicCorners(frames,visible){
 const occupancy=(x,y)=>frames.some((f,i)=>visible[i]&&x>f.x&&x<f.x+f.width&&y>f.y&&y<f.y+f.height)
 const probes=[[-1,-1],[1,-1],[1,1],[-1,1]],epsilon=1e-4
 return frames.map((f,i)=>{
  if(!visible[i])return [false,false,false,false]
  return [[f.x,f.y],[f.x+f.width,f.y],[f.x+f.width,f.y+f.height],[f.x,f.y+f.height]].map(([x,y])=>probes.filter(([dx,dy])=>occupancy(x+dx*epsilon,y+dy*epsilon)).length===1)
 })
}
function cameraFramePresentable(card){
 const v=card.video,i=card.img,f=card.freeze
 return !v.hidden&&v.readyState>=2&&v.videoWidth>0&&v.videoHeight>0||
        !i.hidden&&i.complete&&i.naturalWidth>0&&i.naturalHeight>0||
        !f.hidden&&f.width>0&&f.height>0||card.sourceStatus==='live'
}
let cameraPackFrame=0,cameraPackObserver=null,cameraPackKey=''
function cameraFrameAspect(card){
 const v=card.video,i=card.img,f=card.freeze
 // During an authorized held-frame transition, use the frame actually displayed.
 const decoded=!f.hidden&&f.width>0&&f.height>0?f.width/f.height:!v.hidden&&v.videoWidth>0&&v.videoHeight>0?v.videoWidth/v.videoHeight:!i.hidden&&i.naturalWidth>0&&i.naturalHeight>0?i.naturalWidth/i.naturalHeight:card.sourceStatus!=='live'&&card.lastAspect?card.lastAspect:card.feedAspect
 if(Number.isFinite(decoded)&&decoded>0)card.lastAspect=decoded
 return card.lastAspect||1 // neutral placeholder only until actual dimensions are observed
}
function layoutCameraArea(){
 cameraPackFrame=0
 const holder=q('hb-cameras'),side=holder?.closest('.hb-side')
 if(!holder||!side||full.hidden)return
 const width=holder.getBoundingClientRect().width,viewport=Math.min(document.documentElement.clientHeight,window.visualViewport?.height||Infinity)
 const limit=Math.min(full.getBoundingClientRect().height,Math.max(0,viewport-Math.max(0,full.getBoundingClientRect().top)))
 const outer=getComputedStyle(holder.parentElement),gutter=parseFloat(outer.paddingTop)+parseFloat(outer.paddingBottom)
 const height=(matchMedia('(max-width:900px)').matches?limit:Math.min(limit,side.getBoundingClientRect().height))-gutter
 if(!(width>0&&height>0))return
 const cards=[...cameraCards.values()].filter(c=>c.card.isConnected)
 const aspects=cards.map(cameraFrameAspect),visible=cards.map(()=>true)
 const key=JSON.stringify([width,height,cards.map(c=>c.id),aspects])
 if(key===cameraPackKey)return
 cameraPackKey=key
 const packed=compactCameraFrames(packCameraFrames(aspects,width,height,0).frames,visible,0),corners=cameraMosaicCorners(packed.frames,visible)
 holder.style.height=packed.height+'px'
 for(const [i,card] of cards.entries()){
  const f=packed.frames[i];if(!f)continue
  card.card.dataset.packVisible=String(visible[i])
  Object.assign(card.card.style,{left:f.x+'px',top:f.y+'px',width:f.width+'px',height:f.height+'px',borderRadius:corners[i].map(round=>round?'var(--hb-camera-mosaic-radius)':'0').join(' ')})
 }
}
function scheduleCameraLayout(){
 if(!cameraPackObserver){
  const holder=q('hb-cameras'),side=holder?.closest('.hb-side')
  if(holder&&side&&typeof ResizeObserver==='function'){cameraPackObserver=new ResizeObserver(()=>scheduleCameraLayout());cameraPackObserver.observe(full);cameraPackObserver.observe(side);window.addEventListener('resize',scheduleCameraLayout,{passive:true});window.visualViewport?.addEventListener('resize',scheduleCameraLayout,{passive:true})}
 }
 if(!cameraPackFrame)cameraPackFrame=requestAnimationFrame(layoutCameraArea)
}
const feedIsFresh=at=>Number.isFinite(Date.parse(at))&&Date.now()-Date.parse(at)<2500&&Date.now()-Date.parse(at)>-5000
function newCameraCard(id){
 const card=node('article',null,'hb-camera-card'),head=node('div',null,'hb-camera-head'),name=node('strong',id),status=node('span','','hb-muted'),meta=node('small'),registration=node('p','','hb-registration'),angle=node('p','','hb-camera-angle'),motion=node('p','','hb-muted')
 const nameGroup=node('div');nameGroup.style.cssText='display:flex;flex-direction:column;min-width:0;flex:1 1 auto';const sceneRegistration=node('span','Not registered','hb-camera-registration-state');sceneRegistration.style.cssText='display:block;font:11px/14px var(--mono);height:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:#ffbd8a';nameGroup.append(name,sceneRegistration);const lens=node('span','Lens unknown','hb-lens-label'),fps=node('span','— FPS','hb-camera-fps'),stats=node('div',null,'hb-camera-stats');stats.style.cssText='font:11px var(--mono);color:#b7d7ff;line-height:1.25';fps.style.cssText='min-width:44px;text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums';const inactive=node('span','','hb-camera-inactive');inactive.style.cssText='color:#ffbd8a;white-space:nowrap;font-variant-numeric:tabular-nums';inactive.style.visibility='hidden';const latency=node('span','Rx —','hb-camera-latency');latency.style.cssText='grid-column:1/-1;grid-row:2;white-space:nowrap;font-variant-numeric:tabular-nums;text-align:right;min-width:0';latency.title='Capture-to-Box and total not calibrated; Rx is browser frame receive to expected display, not Box ingress';stats.style.gridTemplateColumns='minmax(0,14ch) 6ch';stats.style.flex='0 0 21ch';stats.style.gridTemplateRows='14px 14px';stats.style.blockSize='28px';stats.style.maxWidth='100%';stats.append(lens,fps,inactive,latency);head.append(nameGroup,stats);card.append(head,meta,registration,angle,motion)
 const preview=node('div',null,'hb-camera-preview hb-feed-preview'),img=node('img'),badge=node('span','Waiting for camera feed','hb-feed-badge')
 img.alt=id+' live camera view with actual observed pose overlay';img.hidden=true;
 const video=node('video');video.autoplay=true;video.muted=true;video.playsInline=true;video.hidden=true;video.setAttribute('aria-label',id+' direct live camera video')
 const segments=node('canvas');segments.className='hb-segmentation-overlay';segments.hidden=true;segments.setAttribute('aria-label',id+' current matched object masks')
 const overlay=node('canvas');overlay.className='hb-native-overlay';overlay.hidden=true;overlay.setAttribute('aria-hidden','true')
 const freeze=node('canvas');freeze.className='hb-lens-frozen-frame';freeze.hidden=true;freeze.style.cssText='display:none;position:absolute;inset:0;width:100%;height:100%;object-fit:contain;background:#080c0d;pointer-events:none;z-index:2';freeze.setAttribute('aria-label',id+' last displayed native frame held during lens switching');const lensOutline=lensOutlineElement();preview.append(img,video,segments,overlay,freeze,lensOutline);card.append(preview)
 video.addEventListener('loadedmetadata',scheduleCameraLayout);video.addEventListener('resize',scheduleCameraLayout);img.addEventListener('load',scheduleCameraLayout)
 const senseBox=node('div',null,'hb-sense-query-box');senseBox.hidden=true;senseBox.setAttribute('aria-hidden','true');preview.append(senseBox)
 return {id,card,name,senseBox,status,meta,registration,sceneRegistration,angle,motion,lens,fps,inactive,latency,preview,img,video,segments,overlay,freeze,lensOutline,reader:null,videoFreshAt:0,videoFrameCallback:null,nextVideoRetry:0,badge,version:null,observedAt:null,url:null,request:null,nextRetry:0,frameDetections:null}
}
const nativeSketchW=48,nativeSketchH=27
function clearNativeOverlay(card){
 const c=card.overlay,ctx=c.getContext('2d');ctx.clearRect(0,0,c.width,c.height);c.hidden=true;c.dataset.silhouettes='0';card.personMaskCache=null
}
// Actual per-person MediaPipe mask, matched to the same accepted pose index and exact frame.
function personMaskCanvas(card,packet,index){
 if(card.personMaskCache?.version!==packet.version)card.personMaskCache={version:packet.version,canvases:new Map()}
 const cache=card.personMaskCache.canvases;if(cache.has(index))return cache.get(index)
 const m=packet.masks?.find(x=>x.personIndex===index)?.mask;if(!m)return null
 try{
  const b=Uint8Array.from(atob(m.bits),c=>c.charCodeAt(0));if(b.length!==Math.ceil(m.width*m.height/8))return null
  const c=document.createElement('canvas');c.width=m.width;c.height=m.height
  const ctx=c.getContext('2d'),pixels=ctx.createImageData(m.width,m.height)
  let count=0;for(let i=0;i<m.width*m.height;i++)if(b[i>>3]&(1<<(i&7))){const j=i*4;pixels.data[j]=49;pixels.data[j+1]=142;pixels.data[j+2]=255;pixels.data[j+3]=64;count++}
  if(!count)return null;ctx.putImageData(pixels,0,0);cache.set(index,c);return c
 }catch{return null}
}
// Shape is already projected into this exact calibrated native camera.
// Direct projections remain provisional/held on native video: packet pairing
// does not prove exact presented-frame exposure correspondence.
export function projectedCameraState(p,source,now){
 const v=p.cameraProjections?.[source],stamp=Date.parse(v?.observedAt);
 if(!Array.isArray(v?.points)||v.points.length!==15||!Number.isFinite(stamp)||now-stamp>2500||stamp-now>500)return null;
 const pose=v.points.map(q=>Array.isArray(q)&&q.length===2&&q.every(x=>Number.isFinite(x)&&x>=0&&x<=1)?[q[0],q[1],1]:null);
 if(!pose.some(Boolean))return null;
 return {item:{pose,direct:true,stamp,version:v.frameSha256},held:true,ageMs:Math.max(0,now-stamp)};
}
export function directCameraStates(hypotheses,source,now=Date.now()){
 return (hypotheses||[]).filter(p=>p.cameraOverlayEligible===true&&p.officialImageOverlayEligible===true&&p.provisional===true&&now-Date.parse(p.observedAt)<=1500&&Date.parse(p.observedAt)-now<=500).map(p=>projectedCameraState(p,source,now)).filter(Boolean);
}
function drawNativePoseState(card,shown,frameWidth=card.video.videoWidth,frameHeight=card.video.videoHeight,personMasks=null,maskStates=[]){
 shown=shown.filter(x=>x.item.direct)
 const overlay=card.overlay,r=card.preview.getBoundingClientRect(),dpr=window.devicePixelRatio||1,w=r.width,h=r.height
 overlay.dataset.geometry=shown.length?'joint-multiview-provisional':'none';overlay.dataset.held=String(shown.filter(x=>x.held).length);overlay.dataset.live=String(shown.filter(x=>!x.held).length)
 overlay.dataset.poseState=shown.length?(shown.some(x=>x.held)?shown.some(x=>!x.held)?'mixed':'held':'live'):'none'
 overlay.dataset.evidenceAgeMs=shown.length?String(Math.round(Math.max(...shown.map(x=>x.ageMs)))):''
 if((!shown.length&&(!personMasks||!maskStates.length))||!w||!h||!frameWidth||!frameHeight){clearNativeOverlay(card);return}
 if(overlay.width!==Math.round(w*dpr)||overlay.height!==Math.round(h*dpr)){overlay.width=Math.round(w*dpr);overlay.height=Math.round(h*dpr)}
 overlay.hidden=false;const ctx=overlay.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h)
 const scale=Math.min(w/frameWidth,h/frameHeight),vw=frameWidth*scale,vh=frameHeight*scale,ox=(w-vw)/2,oy=(h-vh)/2
 // Composite only current matched silhouettes, behind the existing 1.5px skeleton.
 let silhouettes=0
 if(!card.video.hidden&&personMasks&&personMasks.nativeFrameWidth*frameHeight===personMasks.nativeFrameHeight*frameWidth){
  ctx.imageSmoothingEnabled=true;ctx.imageSmoothingQuality='high';ctx.globalAlpha=1
  for(const state of maskStates){
   const item=state.item
   if(state.held||item.version!==personMasks.feedVersion||item.stamp!==Date.parse(personMasks.observedAt))continue
   const c=personMaskCanvas(card,personMasks,item.personIndex);if(!c)continue
   ctx.drawImage(c,ox,oy,vw,vh);silhouettes++
  }
 }else card.personMaskCache=null
 overlay.dataset.silhouettes=String(silhouettes);if(!shown.length&&!silhouettes){clearNativeOverlay(card);return}
 ctx.strokeStyle='#67a5ff';ctx.lineWidth=1.5;ctx.lineCap='round';ctx.fillStyle='#67a5ff'
 for(const state of shown){
  const p=state.item.pose;ctx.globalAlpha=state.held ? .72 : 1
  ctx.setLineDash(state.item.direct?[3,3]:[]);ctx.beginPath();for(const [a,b] of state.item.direct?directLinks:links){if(!p[a]||!p[b]||p[a][2]<=.45||p[b][2]<=.45)continue;ctx.moveTo(ox+p[a][0]*vw,oy+p[a][1]*vh);ctx.lineTo(ox+p[b][0]*vw,oy+p[b][1]*vh)}ctx.stroke()
  for(const l of p){if(!l||l[2]<=.45)continue;ctx.beginPath();ctx.arc(ox+l[0]*vw,oy+l[1]*vh,1.5,0,Math.PI*2);ctx.fill()}
 }
 ctx.setLineDash([]);ctx.globalAlpha=1
}
function sampleNativeLuma(card,force=false){
 const now=performance.now()
 if(!force&&card.nativeLuma&&now-card.nativeLumaAt<=100)return card.nativeLuma
 if(!card.scratch){card.scratch=document.createElement('canvas');card.scratch.width=nativeSketchW;card.scratch.height=nativeSketchH;card.sketchContext=card.scratch.getContext('2d',{willReadFrequently:true});card.sketchContext.imageSmoothingQuality='high'}
 const ctx=card.sketchContext;ctx.drawImage(card.video,0,0,nativeSketchW,nativeSketchH)
 const rgba=ctx.getImageData(0,0,nativeSketchW,nativeSketchH).data,out=new Float32Array(nativeSketchW*nativeSketchH)
 for(let i=0;i<out.length;i++)out[i]=.299*rgba[4*i]+.587*rgba[4*i+1]+.114*rgba[4*i+2]
 card.nativeLuma=out;card.nativeLumaAt=now;return out
}
// One exact luminance/reference difference map per synchronous paint, no cache across frames.
function referenceDeltaCache(luma){
 const byReference=new Map()
 return ref=>{
  if(byReference.has(ref))return byReference.get(ref)
  let avg=0;const diffs=new Float32Array(ref.length)
  for(let i=0;i<ref.length;i++){diffs[i]=luma[i]-ref[i];avg+=diffs[i]}avg/=ref.length
  const value={diffs,avg,mae:diffs.reduce((sum,x)=>sum+Math.abs(x-avg),0)/ref.length}
  byReference.set(ref,value);return value
 }
}
function clearObjectSegmentation(card){if(card.segments){card.segments.hidden=true;card.segments.dataset.instances='0';card.segments.dataset.labels='';card.segments.dataset.trackIds='';card.segments.dataset.propagated='0';card.segments.dataset.staticHeld='0';card.segmentDrawKey=null}}
function paintObjectSegmentation(card,meta){
 const seg=card.segmentMeta,now=Date.now(),recv=performance.timeOrigin+meta.receiveTime
 if(card.lensEpoch&&(card.lensEpoch.phase!=='settled'||!seg||Date.parse(seg.frameTimestamp)<Date.parse(card.lensEpoch.firstFreshFrameAt))){clearObjectSegmentation(card);return}
 const registeredAt=card.archProjection?.registeredAt,registrationFresh=!!registeredAt&&now-Date.parse(card.archObservedAt)<2500
 card.staticMasks??=new Map()
 if(card.video.hidden||!registrationFresh||seg?.cameraStable===false||seg?.registrationGeneration&&seg.registrationGeneration!==registeredAt)card.staticMasks.clear()
 if(card.video.hidden){clearObjectSegmentation(card);return}
 const stamp=Date.parse(seg?.frameTimestamp),delta=recv-stamp,stable=seg?.cameraStable===true&&registrationFresh&&seg.registrationGeneration===registeredAt,maxDelta=stable?900:350
 const fresh=!!seg?.instances?.length&&Number.isFinite(delta)&&Math.abs(delta)<=maxDelta&&now-stamp<=1200&&now-stamp>=-500
 if(card.segmentCheckedVersion===seg?.frameVersion&&now-card.segmentCheckedAt<125)return
 const start=performance.now();card.segmentCheckedVersion=seg?.frameVersion;card.segmentCheckedAt=now
 const luma=sampleNativeLuma(card),matched=[],gate=[],deltaFor=referenceDeltaCache(luma);let staticNativeSnapshot=null
 const compare=(ref,b,polygons)=>{
  if(!Array.isArray(b)||b.length!==4||ref.length!==luma.length)return null
  const {diffs,avg,mae}=deltaFor(ref)
  const x0=Math.max(0,Math.floor(b[0]*nativeSketchW)),x1=Math.min(nativeSketchW-1,Math.ceil(b[2]*nativeSketchW)),y0=Math.max(0,Math.floor(b[1]*nativeSketchH)),y1=Math.min(nativeSketchH-1,Math.ceil(b[3]*nativeSketchH))
  let sum=0,n=0;const values=[],boxValues=[];const contains=(px,py,poly)=>{let odd=false;for(let j=0,k=poly.length-1;j<poly.length;k=j++){const a=poly[j],b=poly[k];if((a[1]>py)!==(b[1]>py)&&px<(b[0]-a[0])*(py-a[1])/(b[1]-a[1])+a[0])odd=!odd}return odd};for(let y=y0;y<=y1;y++)for(let x=x0;x<=x1;x++){const diff=diffs[y*nativeSketchW+x];sum+=Math.abs(diff-avg);n++;boxValues.push(diff);if(polygons?.some(p=>p.length>=3&&contains((x+.5)/nativeSketchW,(y+.5)/nativeSketchH,p)))values.push(diff)}
  const localValues=(values.length>=6?values:boxValues).sort((a,b)=>a-b),shift=localValues[Math.floor(localValues.length/2)]??999,deviations=localValues.map(x=>Math.abs(x-shift)).sort((a,b)=>a-b),localAdjusted=deviations.reduce((s,x)=>s+x,0)/Math.max(1,deviations.length),localP90=deviations[Math.floor((deviations.length-1)*.9)]??999;return n?{mae,local:sum/n,localAdjusted,localP90,localShift:shift,localCells:localValues.length}:null
 }
 const localMatch=m=>m&&m.localAdjusted<20&&m.localP90<38&&Math.abs(m.localShift)<35;const dynamicMatch=m=>m&&m.mae<14&&m.local<20;const report=(i,m,reason)=>{if(gate.length<24)gate.push({id:i.instanceTrackId??i.id,label:i.label,reason,globalMae:m?Math.round(m.mae*10)/10:null,localMae:m?Math.round(m.localAdjusted*10)/10:null,localP90:m?Math.round(m.localP90):null,localShift:m?Math.round(m.localShift):null})};let mae=0
 const suppressed=new Set((Array.isArray(seg?.temporal?.suppressed)?seg.temporal.suppressed:[]).map(x=>x.trackId))
 if(stable&&now-stamp<=1200&&now-stamp>=-500)for(const [id,v] of card.staticMasks)if(suppressed.has(v.instance.trackId))card.staticMasks.delete(id)
 const ref=typeof seg?.frameSketch==='string'?Uint8Array.from(atob(seg.frameSketch),c=>c.charCodeAt(0)):null
 if(ref&&(fresh||stable&&now-stamp<=1200&&now-stamp>=-500))for(const i of seg.instances||[]){
  const observedAge=now-Date.parse(i.observedDetectionAt),cutie=i.provenance==='video-propagated'&&i.propagation?.method==='cutie-video-memory',held=i.provenance==='static-prior-held'&&i.knownStatic===true,stationary=i.knownStatic===true&&!cutie&&(held||i.provenance==='model-observed'||['photometric-static','optical-flow'].includes(i.propagation?.method))
  if(i.provenance!=='model-observed'&&(!stable||!Number.isFinite(observedAge)||observedAge< -500||observedAge>(stationary?60000:i.confirmationStatus==='established'&&i.provenance==='video-propagated'?10000:cutie?6500:1550)))continue
  if(i.provenance==='static-prior-held'&&!held)continue
  const id=i.instanceTrackId??i.id,b=i.bboxNormalized,m=compare(ref,b,i.contoursNormalized),cached=card.staticMasks.get(id),prior=cached?.registeredAt===registeredAt&&cached?.session===seg.trackingSession?cached:null
  const nativeComparison=prior?compare(prior.nativeRef,b,i.contoursNormalized):null
  const bootstrap=!!(fresh&&!prior&&i.confirmationStatus==='established'&&m&&m.mae<14&&m.localAdjusted<28&&m.localP90<60&&Math.abs(m.localShift)<35&&!suppressed.has(i.trackId))
  if(!(stationary&&stable?(localMatch(nativeComparison)||!prior&&(localMatch(m)||bootstrap)):dynamicMatch(m))){report(i,m,'local-or-frame-mismatch');continue}
  mae=m.mae
  if(stationary&&stable&&observedAge>=-500&&observedAge<=60000&&!suppressed.has(i.trackId)){
   card.staticMasks.set(id,{instance:i,ref,nativeRef:prior?.nativeRef??(staticNativeSnapshot??=Uint8Array.from(luma)),registeredAt,session:seg.trackingSession,lastVerifiedAt:now,localMismatchSince:null});report(i,m,'stationary-local-match')
   matched.push(fresh?i:{...i,provenance:'static-prior-held'})
  }else if(fresh){matched.push(i);report(i,m,'dynamic-frame-match')}
 }
 // Known stationery only: current native luminance still matches the actual
 // last verified contour. A miss alone never erases it, positive change does.
 if(registrationFresh)for(const [id,v] of card.staticMasks){
  const i=v.instance,age=now-Date.parse(i.observedDetectionAt)
  if(v.registeredAt!==registeredAt||age>60000||age< -500||seg?.trackingSession&&v.session!==seg.trackingSession||suppressed.has(i.trackId)){card.staticMasks.delete(id);continue}
  if(matched.some(x=>(x.instanceTrackId??x.id)===id))continue
  const m=compare(v.nativeRef,i.bboxNormalized,i.contoursNormalized)
  if(localMatch(m)){v.lastVerifiedAt=now;v.localMismatchSince=null;matched.push({...i,provenance:'static-prior-held'});mae=m.mae;report(i,m,'stationary-local-hold')}
  else {v.localMismatchSince??=now;if(now-v.localMismatchSince<250&&now-(v.lastVerifiedAt??0)<1000){matched.push({...i,provenance:'static-prior-held',visualUncertain:true});report(i,m,'brief-uncertain-local-hold')}else report(i,m,'local-change-suppressed')}
 }
 card.segments.dataset.objectGate=JSON.stringify(gate);card.segments.dataset.registrationFresh=String(registrationFresh);card.segments.dataset.segmentationFresh=String(fresh);if(!matched.length){clearObjectSegmentation(card);return}
 const canvas=card.segments,r=card.preview.getBoundingClientRect(),w=r.width,h=r.height,dpr=window.devicePixelRatio||1
 if(!w||!h){clearObjectSegmentation(card);return}
 const key=(seg?.frameVersion??'held')+':'+matched.map(i=>(i.instanceTrackId??i.id)+':'+i.provenance).join(',')+':'+w+':'+h+':'+dpr
 canvas.dataset.instances=String(matched.length);canvas.dataset.labels=matched.map(i=>i.label).join(',');canvas.dataset.trackIds=matched.map(i=>i.instanceTrackId??i.id).join(',');canvas.dataset.trackColors=matched.map(i=>((Number(i.trackId??i.classId)*137.508+(card.id==='living'?195:165))%360).toFixed(2)).join(',');canvas.dataset.propagated=String(matched.filter(i=>i.provenance==='video-propagated').length);canvas.dataset.staticHeld=String(matched.filter(i=>i.provenance==='static-prior-held').length);canvas.dataset.deltaMs=String(Math.round(delta));canvas.dataset.mae=String(Math.round(mae*100)/100)
 if(card.segmentDrawKey!==key||canvas.hidden){
  card.segmentDrawKey=key;canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);canvas.hidden=false
  const ctx=canvas.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h)
  const scale=Math.min(w/card.video.videoWidth,h/card.video.videoHeight),vw=card.video.videoWidth*scale,vh=card.video.videoHeight*scale,ox=(w-vw)/2,oy=(h-vh)/2
  ctx.lineWidth=1.1;ctx.lineJoin='round';ctx.font='10px system-ui'
  for(const i of matched){
   const hue=(Number(i.trackId??i.classId)*137.508+(card.id==='living'?195:165))%360,propagated=i.provenance!=='model-observed',stroke='hsla('+hue+',80%,72%,'+(propagated?.76:.92)+')',fill='hsla('+hue+',80%,62%,'+(propagated?.045:.07)+')'
   ctx.strokeStyle=stroke;ctx.fillStyle=fill
   for(const p of i.contoursNormalized||[]){if(p.length<3)continue;ctx.beginPath();p.forEach((v,j)=>{const x=ox+v[0]*vw,y=oy+v[1]*vh;j?ctx.lineTo(x,y):ctx.moveTo(x,y)});ctx.closePath();ctx.fill();ctx.stroke()}
   const label=i.label,x=Math.max(2,Math.min(w-ctx.measureText(label).width-8,ox+i.bboxNormalized[0]*vw)),y=Math.max(12,oy+i.bboxNormalized[1]*vh-2)
   ctx.fillStyle='#10151bdc';ctx.fillRect(x,y-11,ctx.measureText(label).width+6,13);ctx.fillStyle=stroke;ctx.fillText(label,x+3,y-1)
  }
 }
 canvas.dataset.costMs=String(Math.round((performance.now()-start)*100)/100)
}
function poseVisualMatch(ref,luma,b,deltaFor=referenceDeltaCache(luma)){
  if(!ref||!luma||ref.length!==luma.length||!b)return null
  const {diffs:d,avg,mae}=deltaFor(ref)
  const x0=Math.max(0,Math.floor(b[0]*nativeSketchW)-1),x1=Math.min(nativeSketchW-1,Math.ceil(b[2]*nativeSketchW)+1)
  const y0=Math.max(0,Math.floor(b[1]*nativeSketchH)-1),y1=Math.min(nativeSketchH-1,Math.ceil(b[3]*nativeSketchH)+1)
  let local=0,n=0;for(let y=y0;y<=y1;y++)for(let x=x0;x<=x1;x++){local+=Math.abs(d[y*nativeSketchW+x]-avg);n++}
  return {mae,localMae:local/Math.max(1,n),match:mae<14&&local/Math.max(1,n)<20}
 }
 // Camera presentation owns the last actual receipt. Missing browser frames,
 // SSE stalls and changed pixels are not negative detector evidence. Only a
 // newer complete pose receipt can mark a previously reported person absent.
 export class NativePoseReceipt {
  constructor(){this.reset()}
  reset(){this.tracks=[];this.lastStamp=-Infinity}
  update(items,stamp,now=Date.now()){
   if(!Number.isFinite(stamp)||stamp<=this.lastStamp)return false
   this.lastStamp=stamp
   this.tracks=this.tracks.filter(t=>t.present||t.qualified&&now-t.absentAt<=HOLD_EXPIRE_MS)
   const pairs=[]
   for(let i=0;i<items.length;i++)for(let j=0;j<this.tracks.length;j++){const score=poseAffinity(items[i],this.tracks[j].item);if(score>0)pairs.push({i,j,score})}
   pairs.sort((a,b)=>b.score-a.score);const matchedI=new Set(),matchedJ=new Set()
   for(const p of pairs){
    if(matchedI.has(p.i)||matchedJ.has(p.j))continue
    if(pairs.some(q=>q!==p&&Math.abs(q.score-p.score)<.10&&((q.i===p.i&&q.j!==p.j&&!matchedJ.has(q.j))||(q.j===p.j&&q.i!==p.i&&!matchedI.has(q.i)))))continue
    const t=this.tracks[p.j];matchedI.add(p.i);matchedJ.add(p.j)
    if(!t.present&&!t.qualified){t.first=stamp;t.samples=0}
    t.present=true;t.absentAt=null;t.item=items[p.i];t.last=stamp;t.samples++
    // Stability is based on repeated accepted source poses spanning 2.5 s.
    // Ordinary delivery gaps alone neither mark a person absent nor hide it.
    t.qualified=t.qualified||t.samples>=3&&t.last-t.first>=HOLD_QUALIFY_MS
   }
   for(let j=0;j<this.tracks.length;j++)if(!matchedJ.has(j)&&this.tracks[j].present){const t=this.tracks[j];t.present=false;t.absentAt=now}
   for(let i=0;i<items.length;i++)if(!matchedI.has(i))this.tracks.push({item:items[i],first:stamp,last:stamp,samples:1,present:true,qualified:false,absentAt:null})
   this.tracks=this.tracks.filter(t=>t.present||t.qualified&&now-t.absentAt<=HOLD_EXPIRE_MS)
   return true
  }
  view(now=Date.now()){
   this.tracks=this.tracks.filter(t=>t.present||t.qualified&&now-t.absentAt<=HOLD_EXPIRE_MS)
   const present=this.tracks.filter(t=>t.present),out=present.map(t=>({item:t.item,held:false,observedAt:t.last,ageMs:Math.max(0,now-t.last)}))
   for(const t of this.tracks){if(t.present||!t.qualified)continue
    // If the current source set contains a plausibly overlapping or
    // ambiguous partial pose, never draw a second held person over it.
    if(present.some(q=>!q.item.bounds||!t.item.bounds||poseAffinity(q.item,t.item)>0||boundsIou(q.item.bounds,t.item.bounds)>.10))continue
    out.push({item:t.item,held:true,observedAt:t.last,ageMs:Math.max(0,now-t.last)})
   }
   return out
  }
 }
 export function lensPoseReady(card,f){
 const e=card.lensEpoch
 return !e||(f?.lensEpoch?.epoch===e.epoch&&f?.lensReady===true&&(e.phase==='settled'&&Date.parse(f.observedAt)>=Date.parse(e.firstFreshFrameAt)||e.phase==='commanding'&&f.lensOldVerified===true&&Date.parse(f.observedAt)<=Date.parse(e.lastVerifiedOldFrameAt)&&Date.now()-Date.parse(e.lastVerifiedOldFrameAt)<=750))
}
function captureInactiveFrame(card){
 if(!card.freeze||card.inactiveHold||!card.lastPresentedAt)return
 const c=card.freeze,v=card.video
 const old=card.lensLatch&&card.lastOldFrameMode===card.lensLatch.from&&card.lastOldFrame?.width>1?card.lastOldFrame:v;if(old===v&&(v.hidden||v.readyState<2||!v.videoWidth||!v.videoHeight))return;c.width=old===v?Math.min(960,v.videoWidth):old.width;c.height=old===v?Math.round(c.width*v.videoHeight/v.videoWidth):old.height
 try{c.getContext('2d').drawImage(old,0,0,c.width,c.height)}catch{c.width=1;c.height=1;return}
 card.inactiveHold=true;c.hidden=false;c.style.display='block';if(card.lensLatch)animateLensGap(card);drawNativePoseState(card,[],c.width,c.height);clearObjectSegmentation(card);card.presentationRate?.reset();card.fpsLastAt=null
}
function releaseInactiveFrame(card){
 if(!card.inactiveHold)return
 stopLensGap(card);card.inactiveHold=false;card.freeze.hidden=true;card.freeze.style.display='none';card.freeze.width=1;card.freeze.height=1
 card.presentationRate?.reset();card.fpsLastAt=null
}
export function freshLensPresentation(card,meta){
 if(!card.lensAwaitEpoch)return true
 const e=card.lensEpoch,f=card.overlayMeta||card.feedMeta
 if(!['settled','commanding'].includes(e?.phase)||e.epoch!==card.lensAwaitEpoch||!lensPoseReady(card,f))return false
 const recv=performance.timeOrigin+(Number.isFinite(meta.receiveTime)?meta.receiveTime:meta.presentationTime)
 const minRecv=e.phase==='commanding'?Date.parse(e.startedAt)-500:Date.parse(e.firstFreshFrameAt)
 if(!Number.isFinite(recv)||recv<minRecv||!f.frameSketch)return false
 try{const ref=Uint8Array.from(atob(f.frameSketch),c=>c.charCodeAt(0)),actual=sampleNativeLuma(card,true),m=poseVisualMatch(ref,actual,[0,0,1,1]);if(!m?.match)return false}catch{return false}
 return true
}
export function applyLensEpoch(card,e){
 if(!e)return false
 const old=card.lensEpoch
 if(old&&Date.parse(e.startedAt)<Date.parse(old.startedAt))return false
 if(old?.epoch===e.epoch&&(['commanding','transitioning','settled'].indexOf(e.phase)<['commanding','transitioning','settled'].indexOf(old.phase)))return false
 const changed=old?.epoch!==e.epoch||old?.phase!==e.phase
 if(changed&&old?.phase==='settled'&&['commanding','transitioning'].includes(e.phase)&&card.lastPresentedAt&&Date.now()-card.lastPresentedAt<250){savePresentedOldFrame(card);latchLensTarget(card,e)}
 card.lensEpoch=e
 if(changed)card.lensAwaitEpoch=e.epoch
 if(e.phase!=='settled')updateLensOutline(card,null)
 if(!changed)return false
 card.poseReceipt?.reset();card.poseHold?.reset();card.fallbackHold?.reset()
 card.lastReceiptVersion=null;card.lastFallbackVersion=null;card.personMaskCache=null;card.refSketch=null;card.sketchVersion=null;card.segmentMeta=null;card.staticMasks?.clear()
 drawNativePoseState(card,[],card.video.videoWidth||1920,card.video.videoHeight||1080)
 clearObjectSegmentation(card)
 card.overlay.dataset.reason=e.phase==='transitioning'?'lens-transition':'lens-await-fresh'
 feedBadge(card)
 return true
}
function paintNativeOverlay(card,meta){
  const now=Date.now()
  if(now-(card.nativePosePaintAt||0)<80)return
  card.nativePosePaintAt=now;card.poseReceipt??=new NativePoseReceipt()
  const receipt=card.poseReceipt,f=card.overlayMeta||card.feedMeta,stamp=Date.parse(f?.observedAt)
  if(!lensPoseReady(card,f)){drawNativePoseState(card,[],card.video.videoWidth,card.video.videoHeight);return}
  const luma=sampleNativeLuma(card),recv=performance.timeOrigin+meta.receiveTime,delta=recv-stamp
  let reason='waiting-metadata'
  if(f?.version!==card.lastReceiptVersion&&Array.isArray(f?.poseLandmarks)&&Number.isFinite(stamp)&&stamp<=now+500){
   const items=f.poseLandmarks.map((pose,personIndex)=>({pose,bounds:poseBounds(pose),stamp,personIndex,version:f.version})).filter(x=>x.pose.some(j=>j&&j[2]>.45))
   // An explicit zero has to come from the real detector count, not
   // an empty/malformed packet or a skipped callback.
   const complete=items.length>0&&items.length===f.poseLandmarks.length&&Number.isSafeInteger(f.detections)&&Math.min(8,f.detections)===f.poseLandmarks.length
   const explicitEmpty=f.detections===0&&f.poseLandmarks.length===0
   if(complete||explicitEmpty){receipt.update(items,stamp,now);card.lastReceiptVersion=f.version;reason=explicitEmpty?'explicit-empty':'received-pose'}
  }
  // Only the silhouette is subject to exact frame/timestamp/visual matching.
  // Render every last received skeleton; mark delayed/retained evidence as held.
  let exactCount=0,exactReason='no-current-pose'
  const currentTimestamp=Number.isFinite(delta)&&Math.abs(delta)<=500&&now-stamp<=350
  let ref=null;if(currentTimestamp&&f?.frameSketch){if(card.sketchVersion!==f.version){card.refSketch=Uint8Array.from(atob(f.frameSketch),c=>c.charCodeAt(0));card.sketchVersion=f.version}ref=card.refSketch}
  const deltaFor=referenceDeltaCache(luma)
  const shown=receipt.view(now).map(x=>{
   const current=!x.held&&x.item.version===f?.version
   let exact=false
   if(current){exactReason=currentTimestamp?'visual':'timestamp'
    if(ref){const m=poseVisualMatch(ref,luma,x.item.bounds,deltaFor);if(m){card.overlay.dataset.localMae=String(m.localMae);card.overlay.dataset.mae=String(m.mae);exact=m.match}}
    if(exact){exactCount++;exactReason='matched'}
   }
   return {...x,held:x.held||!exact}
  })
  card.overlay.dataset.delta=String(delta);card.overlay.dataset.good=String(exactCount);card.overlay.dataset.reason=reason;card.overlay.dataset.exactReason=exactReason
  card.overlay.dataset.delayedMatches=String(shown.filter(x=>x.held).length)
  card.overlayMatch={delta,poses:shown.length}
  const shared=directCameraStates(card.directPoseHypotheses,card.id,now);drawNativePoseState(card,shared,card.video.videoWidth,card.video.videoHeight,f?.personMasks,shown)
 }
 // Numeric-only actual Station browser telemetry. No media, history, or requests.
 export class PresentationRate {
 constructor(){this.samples=[];this.counter=0}
 reset(){this.samples=[];this.counter=0}
 observe(now,presentedFrames){
  if(!Number.isFinite(now))return
  const n=Number.isSafeInteger(presentedFrames)&&presentedFrames>=0?presentedFrames:this.counter+1
  const q=this.samples.at(-1)
  if(q&&(now<q[0]||n<q[1]))this.reset()
  if(this.samples.at(-1)?.[1]===n)return
  this.counter=n;this.samples.push([now,n])
  while(this.samples.length>2&&now-this.samples[1][0]>=3000)this.samples.shift()
 }
 value(now){
  const a=this.samples[0],b=this.samples.at(-1)
  if(!b)return null
  if(now-b[0]>=2000)return 0
  if(b[0]-a[0]<1800)return null
  return Math.max(0,Math.round((b[1]-a[1])*1000/(b[0]-a[0])))
 }
}
function nativeFrameStats(card,now,m,work){
  card.presentationRate??=new PresentationRate();card.presentationRate.observe(now,m.presentedFrames)
  const d=card.frameStats??={last:null,lastReceive:null,lastPresentation:null,gaps:[],receiveGaps:[],presentationGaps:[],rxDisplay:[],work:[],late:[],samples:0,start:now,lastReport:now,previousQuality:null,previousRtp:null}
  const put=(arr,v)=>{if(Number.isFinite(v)&&v>=0)arr.push(v);if(arr.length>180)arr.shift()}
  if(d.last!==null)put(d.gaps,now-d.last)
  if(d.lastReceive!==null)put(d.receiveGaps,m.receiveTime-d.lastReceive)
  if(d.lastPresentation!==null)put(d.presentationGaps,m.presentationTime-d.lastPresentation)
  if(Number.isFinite(m.receiveTime)&&Number.isFinite(m.expectedDisplayTime)&&m.expectedDisplayTime>=m.receiveTime&&m.expectedDisplayTime-m.receiveTime<10000)put(d.rxDisplay,m.expectedDisplayTime-m.receiveTime);
  d.last=now;d.lastReceive=m.receiveTime;d.lastPresentation=m.presentationTime;put(d.work,work);put(d.late,now-m.presentationTime);d.samples++
  if(now-d.lastReport<4000)return
  const percentile=(x,p)=>x.length?Math.round([...x].sort((a,b)=>a-b)[Math.min(x.length-1,Math.floor(x.length*p))]):0
  const summarize=x=>[percentile(x,.95),percentile(x,.99),Math.round(Math.max(0,...x)),x.filter(v=>v>=250).length,x.filter(v=>v>=500).length].join('/')
  const rx=d.rxDisplay.length>=5?percentile(d.rxDisplay,.5):null;card.latencyMeasured=rx;card.latencyAt=Date.now();
  const q=card.video.getVideoPlaybackQuality?.(),old=d.previousQuality
  const dq=q&&old?Math.max(0,q.droppedVideoFrames-old.droppedVideoFrames):0
  const total=q&&old?Math.max(0,q.totalVideoFrames-old.totalVideoFrames):0
  const base=card.id+' direct live camera video | callback p95/p99/max/>250/>500 '+summarize(d.gaps)+' | receive '+summarize(d.receiveGaps)+' | present '+summarize(d.presentationGaps)+' | work '+summarize(d.work)+' | callback late '+summarize(d.late)+' | dropped '+dq+'/'+total+' | callback fps '+(d.samples*1000/(now-d.lastReport)).toFixed(1)
  card.video.setAttribute('aria-label',base)
  const read=card.reader?.stats?.()
  if(read)void read.then(report=>{if(!card.reader)return;for(const x of report.values())if(x.type==='inbound-rtp'&&x.kind==='video'){
    const p=d.previousRtp,delta=(k)=>p?Math.max(0,(x[k]||0)-(p[k]||0)):0,em=delta('jitterBufferEmittedCount')
    card.video.setAttribute('aria-label',base+' | rtp received/decoded '+delta('framesReceived')+'/'+delta('framesDecoded')+' | loss '+delta('packetsLost')+' | freeze '+delta('freezeCount')+' | jitter ms '+Math.round((x.jitter||0)*1000)+' | buffer ms '+Math.round(em?delta('jitterBufferDelay')*1000/em:0))
    d.previousRtp={...x};break
  }}).catch(()=>{})
  d.previousQuality=q;d.samples=0;d.lastReport=now;d.gaps=[];d.receiveGaps=[];d.presentationGaps=[];d.rxDisplay=[];d.work=[];d.late=[]
 }
function paintFallbackOverlay(card){
 if(!card.video.hidden)return
 // The external JPEG is already an actual sampled frame. The legacy native
 // pose-on-black fallback must not conceal it on subsequent status/pose ticks.
 // Keep the existing exact sample-expiry rule; no independent 2D overlay.
 if(card.external){card.img.hidden=!feedIsFresh(card.observedAt);clearNativeOverlay(card);clearObjectSegmentation(card);scheduleCameraLayout();return}
 if(card.rtmpSource||card.inactiveHold||card.lensAwaitEpoch){drawNativePoseState(card,[],1920,1080);clearObjectSegmentation(card);return}
 clearObjectSegmentation(card);card.img.hidden=true
 const now=Date.now(),f=card.overlayMeta||card.fallbackMeta||card.feedMeta
 if(!lensPoseReady(card,f)){drawNativePoseState(card,[],f?.width||1920,f?.height||1080);return}
 card.fallbackHold??=new DisplayPoseHold()
 const hold=card.fallbackHold
 let shown
 if(card.lastFallbackVersion===f?.version)shown=hold.view(now)
 else{
  card.lastFallbackVersion=f?.version
  const p=(f?.poseLandmarks||[]).map(pose=>({pose,bounds:poseBounds(pose),stamp:Date.parse(f.observedAt)})).filter(x=>x.bounds)
  shown=hold.update(p,now)
 }
 const shared=directCameraStates(card.directPoseHypotheses,card.id,now);drawNativePoseState(card,shared,f?.width||1920,f?.height||1080)
 card.overlay.dataset.mode='pose-only'
}
function stopPoseStream(card){card.poseStream?.close();card.poseStream=null;card.overlayMeta=null;card.personMaskCache=null;card.archProjection=null;card.archObservedAt=null;card.segmentMeta=null;card.staticMasks?.clear();card.nativeLuma=null;clearObjectSegmentation(card);card.fallbackHold?.reset();card.lastFallbackVersion=null}
const RTMP_TRANSPORT='local_rtmp_via_loopback_rtsp_pts_unregistered'
const nativeTransport=meta=>meta?.transport==='direct_gopro_cohn_udp_ts_low_delay'||meta?.transport===RTMP_TRANSPORT||meta?.transport==='registered-encoded-h264'||meta?.transport==='registered-encoded-video'
function ensurePoseStream(card,meta){
 if(card.poseStream||meta?.transport!=='direct_gopro_cohn_udp_ts_low_delay')return
 const poseStream=new EventSource('/api/housebot/video/'+encodeURIComponent(card.id)+'/pose');card.poseStream=poseStream
 poseStream.onmessage=e=>{if(card.poseStream!==poseStream)return;try{const incoming=JSON.parse(e.data);applyLensEpoch(card,incoming.lensEpoch);card.overlayMeta=incoming;if(Object.hasOwn(card.overlayMeta,'architecture'))card.archProjection=card.overlayMeta.architecture;if(Object.hasOwn(card.overlayMeta,'segmentation'))card.segmentMeta=card.overlayMeta.segmentation;card.archObservedAt=card.overlayMeta.architectureObservedAt;if(card.video.hidden){paintFallbackOverlay(card);feedBadge(card)}}catch{}}
}
function stopNative(card,interrupted=false){
 if(interrupted)captureInactiveFrame(card);else{releaseInactiveFrame(card);card.lastPresentedAt=null;card.currentDisplayIncident=null}
 if(card.videoFrameCallback!==null&&card.video.cancelVideoFrameCallback)card.video.cancelVideoFrameCallback(card.videoFrameCallback)
 card.poseHold?.reset();card.poseReceipt?.reset();card.lastReceiptVersion=null;card.frameStats=null;card.latencyMeasured=null;card.latencyAt=null;card.presentationRate?.reset();card.fpsLastAt=null;card.nativePosePaintAt=0;card.videoFrameCallback=null;card.lastDrawVersion=null;card.reader?.close();card.reader=null;card.video.srcObject=null;card.video.hidden=true;card.overlay.hidden=true;clearObjectSegmentation(card);card.nativeLuma=null;card.videoFreshAt=0
 card.img.hidden=true;paintFallbackOverlay(card)
}
function ensureNative(card,meta){
 if(full.hidden||document.hidden||document.documentElement.dataset.crtSuspended==='true'){if(card.reader)stopNative(card);stopPoseStream(card);return}
 if(!meta?.transport)return
 if(!card.secureDirect&&!nativeTransport(meta)){if(card.reader)stopNative(card);stopPoseStream(card);return}
 ensurePoseStream(card,meta)
 if(card.reader||Date.now()<card.nextVideoRetry)return
 let reader=null
 try{
  reader=card.secureDirect?attachStationPairedCamera(card.video,card.id,{current:()=>card.reader===reader&&!document.hidden&&!full.hidden,onError:()=>{if(card.reader===reader){stopNative(card,true);card.nextVideoRetry=Date.now()+3000}},onStatus:status=>{if(card.reader===reader)card.lens.title=status}}):new window.MediaMTXWebRTCReader({
    url:new URL('/api/housebot/video/'+encodeURIComponent(card.id)+(card.rtmpSource?'/rtmp-whep':card.udpDirect?'/udp-whep':'/whep'),location.href).href,
    videoOnly:card.rtmpSource===true||card.udpDirect===true,
    onTrack:evt=>{if(card.reader!==reader||evt.track.kind!=='video')return;card.video.srcObject=evt.streams[0]||new MediaStream([evt.track]);void card.video.play().catch(()=>{})},
    onError:()=>{if(card.reader!==reader)return;stopNative(card,true);card.nextVideoRetry=Date.now()+2000;feedBadge(card)}
  })
  card.reader=reader
  const frame=(now,m)=>{
   if(card.reader!==reader)return
   const workStart=performance.now();card.videoFreshAt=Date.now();setIfChanged(card.video,'hidden',false);setIfChanged(card.img,'hidden',true);setIfChanged(card.overlay.dataset,'mode','native');notePresentedFrame(card,Date.now());if(card.external){paintNativeOverlay(card,m);card.segments.hidden=true;nativeFrameStats(card,now,m,performance.now()-workStart);feedBadge(card);card.videoFrameCallback=card.video.requestVideoFrameCallback(frame);return}const verified=freshLensPresentation(card,m),phase=card.lensEpoch?.phase;
   if(phase==='settled'&&!card.lensAwaitEpoch&&(!card.lastOldFrameAt||Date.now()-card.lastOldFrameAt>=180)||phase==='commanding'&&verified)savePresentedOldFrame(card);
   const returningOld=phase==='commanding'&&verified,newOptics=phase==='settled'&&verified;
   const promote=()=>{releaseInactiveFrame(card);card.lensAwaitEpoch=null;updateLensOutline(card,card.pendingLensVisual)};
   if(card.inactiveHold&&card.lensLatch){if(returningOld){releaseInactiveFrame(card);updateLensOutline(card,null)}else if(newOptics){if(card.gapAnimation&&card.gapAnimation.progress<1){card.verifiedNewPresentation=promote}else promote()}}else if(card.inactiveHold)releaseInactiveFrame(card);
   if(!card.rtmpSource&&verified&&!card.inactiveHold){if(phase!=='commanding'&&card.lensAwaitEpoch){card.lensAwaitEpoch=null;updateLensOutline(card,card.pendingLensVisual)}paintNativeOverlay(card,m);paintObjectSegmentation(card,m)}else{drawNativePoseState(card,[],card.video.videoWidth,card.video.videoHeight);clearObjectSegmentation(card)}
   nativeFrameStats(card,now,m,performance.now()-workStart);feedBadge(card)
   card.videoFrameCallback=card.video.requestVideoFrameCallback(frame)
  }
  card.videoFrameCallback=card.video.requestVideoFrameCallback(frame)
 }catch{stopNative(card);card.nextVideoRetry=Date.now()+2000}
}
function lensLabel(e){
 if(!e)return 'Lens unknown'
 const label=x=>typeof x==='string'&&x?x:typeof x==='number'?String(x):'unknown'
 const requested=label(e.requestedName??e.requestedMode)
 if(e.phase==='commanding'){const previous=e.previousRequestedName??({0:'Wide',2:'Narrow',3:'SuperView',4:'Linear'}[e.previousRequestedMode]);return label(previous)+' → '+requested}
 if(e.phase==='transitioning')return 'Lens '+requested+' · switching'
 const verified=e.phase==='settled'&&Number.isFinite(Date.parse(e.firstFreshFrameAt))&&typeof e.firstFreshFrameSha==='string'&&/^[a-f0-9]{64}$/i.test(e.firstFreshFrameSha)
 return verified?requested:'Lens unknown'
}
export function cameraInactivity(card,now){
 const h=card.videoHealth||{},sourceAt=Date.parse(h.lastFrameAt),planned=h.plannedPause,e=card.lensEpoch
 const last=card.lastPresentedAt||null,sourceAge=Number.isFinite(sourceAt)?Math.max(0,now-sourceAt):null
 const gap=last?now-last>=1000:(sourceAge!==null&&sourceAge>=2500||h.watchdogState&&h.watchdogState!=='healthy'||planned||e?.phase==='transitioning')
 if(!gap)return null
 if(['commanding','transitioning'].includes(e?.phase))return {kind:'lens switch',since:last||Date.parse(e.startedAt)||null}
 if(planned)return {kind:/lens/i.test(planned.state)?'lens calibration':/qr|firmware/i.test(planned.state)?'maintenance':'planned pause',since:last||Date.parse(planned.at)||null}
 if(last)return {kind:sourceAge!==null&&sourceAge>=2500?'source inactive':'display reconnect',since:last}
 return {kind:'source inactive',since:Number.isFinite(sourceAt)?sourceAt:null}
}
function durationLabel(ms){if(!Number.isFinite(ms)||ms<0)return '-';const seconds=Math.floor(ms/1000);return seconds<60?seconds+'s':Math.floor(seconds/60)+'m '+seconds%60+'s'}
export function notePresentedFrame(card,now){
 if(card.currentDisplayIncident){const q=card.currentDisplayIncident;card.lastDisplayIncident={...q,recoveredAt:now,durationMs:Number.isFinite(q.since)?Math.max(0,now-q.since):null};card.currentDisplayIncident=null}
 card.lastPresentedAt=now
}
function setIfChanged(el,property,value){if(el[property]!==value)el[property]=value}
function feedBadge(card){
 if(card.external){if(!card.encodedReady||card.video.hidden)return;const now=performance.now(),fps=card.presentationRate?.value(now);setIfChanged(card.lens,'textContent',card.secureDirect?'Secure video':'H.264');setIfChanged(card.lens,'title',card.secureDirect?'Encrypted owner direct video':'Native encoded video');setIfChanged(card.fps,'textContent',(fps??'—')+' FPS');setIfChanged(card.fps,'title','Measured browser presented frames');setIfChanged(card.latency,'textContent','Rx '+(Number.isFinite(card.latencyMeasured)&&Date.now()-card.latencyAt<6000?card.latencyMeasured+'ms':'—'));setIfChanged(card.latency,'title','Browser receive to display only; camera capture clock unverified');return}
 const label=card.rtmpSource?'RTMP Wide':card.udpDirect?(card.lensEpoch?.phase==='settled'?'UDP '+lensLabel(card.lensEpoch):'UDP lens ?'):lensLabel(card.lensEpoch);if(card.lens.textContent!==label)card.lens.textContent=label;const le=card.lensEligibility;card.lens.title=label+' — '+(le?.currentInsideNextLens===true?'Current observed body inside next lens':le?.currentInsideNextLens===false?'Current observed body outside next lens':'Current body fit unknown');if(le?.block)card.lens.title+=' · Switch: '+le.block
 const wallNow=Date.now(),incident=cameraInactivity(card,wallNow)
 if(incident){captureInactiveFrame(card);if(card.inactiveHold&&card.lensLatch)animateLensGap(card);card.currentDisplayIncident=incident}
 const measured=!incident&&Number.isFinite(card.latencyMeasured)&&Date.now()-card.latencyAt<6000?card.latencyMeasured+'ms':'—';const lag='Rx '+measured;if(card.latency.textContent!==lag)card.latency.textContent=lag;card.latency.style.visibility=incident?'hidden':'visible';
 const now=performance.now()
 if(card.fpsLastAt!=null&&now-card.fpsLastAt<1000)return
 card.fpsLastAt=now
 const value=card.presentationRate?.value(now),stopped=card.video.hidden&&(card.sourceStatus!=='live'||card.lensEpoch?.phase==='transitioning')
 const next=(card.inactiveHold||incident||stopped?0:value??'-')+' FPS'
 if(card.fps.textContent!==next)card.fps.textContent=next
 const msg=incident?({'lens switch':'Switching','lens calibration':'Calibrating','maintenance':'Maintenance','planned pause':'Paused','source inactive':'Offline','display reconnect':'Reconnecting'}[incident.kind]||'Inactive')+' '+durationLabel(Number.isFinite(incident.since)?wallNow-incident.since:null):''
 if(card.inactive.textContent!==msg)card.inactive.textContent=msg;card.inactive.style.visibility=incident?'visible':'hidden'
 const last=card.lastDisplayIncident,source=card.videoHealth?.lastSourceGap
 const diag=[incident?'Current: '+msg:null,last?'Last display gap: '+last.kind+' '+durationLabel(last.durationMs):null,source?'Last recorded source gap: '+durationLabel(source.durationMs)+' (cause unknown)':null].filter(Boolean).join(' | ')
 card.fps.title=diag;card.inactive.title=diag;card.fps.setAttribute('aria-label',next+(diag?' · '+diag:''))
}
// Stable diagnostics use the server's registration authority, never a held
// visual pose or raw detection count to infer geometry eligibility.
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
 const positionSources=(g.positionSources||[]).filter(x=>['living','kitchen'].includes(x));const position={stereo:'stereo',single:'single-view '+(positionSources.length?'('+positionSources.join(', ')+')':'estimate'),mixed:'stereo + single-view estimates','not-observed':'awaiting position'}[g.positionMode]||'position unknown'
 const scale={'learned-body':'learned body scale',metric:'metric scale','unscaled-map':'unscaled map',mixed:'mixed scale'}[g.scaleMode]||'unknown scale'
 return 'Geometry '+count+'/'+total+' · '+ready+' · '+position+' · '+scale
}
// Latest exact receipt only; size against the actual letterboxed video, not the card.
function paintSenseQuery(card,query){
 const box=card.senseBox;box.hidden=true
 const v=query?.views?.find(v=>v.source===card.id)
 if(!v||card.freeze&&!card.freeze.hidden||card.video.hidden&&card.img.hidden)return
 const epoch=card.feedMeta?.lensEpoch??card.lensEpoch
 if(!v.lensEpoch||String(epoch?.epoch??epoch)!==String(v.lensEpoch)||epoch?.phase&&epoch.phase!=='settled')return
 const frame=card.video.hidden?card.img:card.video,w=card.video.hidden?frame.naturalWidth:frame.videoWidth,h=card.video.hidden?frame.naturalHeight:frame.videoHeight
 if(!w||!h||Math.abs(w/h-v.parentSize[0]/v.parentSize[1])>.01)return
 const r=card.preview.getBoundingClientRect(),scale=Math.min(r.width/w,r.height/h)
 if(!scale)return
 const fw=w*scale,fh=h*scale,ox=(r.width-fw)/2,oy=(r.height-fh)/2,[l,t,rr,b]=v.bounds
 Object.assign(box.style,{left:(ox+l*fw)+'px',top:(oy+t*fh)+'px',width:((rr-l)*fw)+'px',height:((b-t)*fh)+'px'})
 box.dataset.stale=String(Date.now()-Date.parse(v.observedAt)>15000||!feedIsFresh(card.feedMeta?.observedAt))
 box.hidden=false
 box.setAttribute('aria-label',query.label+' last visual query at '+new Date(v.observedAt).toLocaleTimeString())
}
// The player can show video without an accepted camera pose. The reader
// verifies the optical binding and current view separately from people.
export function updateExternalRegistration(card,c){
 const proof=c.independentCalibration
 clearTimeout(card.calibrationExpiry)
 const until=Math.min(Date.parse(proof?.updatedAt),Date.parse(proof?.observedAt))+3500
 const remaining=until-Date.now()
 const registered=c.status==='live'&&proof?.state==='registered'&&proof.validCameraGeometry===true&&remaining>0
 const label=registered?'Registered':proof?.state==='calibrating'&&remaining>0?'Calibrating':proof||c.registrationStatus==='Unverified'?'Unverified':'Uncalibrated'
 const el=card.sceneRegistration
 // A lost status response must never stop healthy media or leave the card
 // asserting a stale registration indefinitely.
 if(registered||label==='Calibrating')card.calibrationExpiry=setTimeout(()=>{
   if(el.isConnected)updateExternalRegistration(card,c)
 },Math.ceil(remaining)+1)
 if(el.textContent!==label)el.textContent=label
 el.style.color=registered?'var(--hb-nominal,#098DEB)':'var(--hb-attention,#F5D000)'
 el.title=registered?'Camera position verified against the room scan. Person tracking is separate.':
   label==='Unverified'?'An earlier calibration exists. The current view has not been confirmed.':
   label==='Calibrating'?'Checking the current camera position.':'No accepted camera calibration.'
}

function renderCameraCards(d){
 const holder=q('hb-cameras'),active=new Set()
 holder.setAttribute('role','group');holder.setAttribute('aria-label','Camera feeds')
 const mic=q('hb-mic-strip'),sense=d.latestSenseQuery;if(mic){mic.removeAttribute('data-sense-query');mic.removeAttribute('data-sense-query-stale');if(sense?.audioRange)mic.setAttribute('aria-label',sense.label+' audio observation from '+new Date(sense.audioRange.startAt).toLocaleTimeString()+' to '+new Date(sense.audioRange.endAt).toLocaleTimeString());else mic.removeAttribute('aria-label')}
 for(const c of new Map([...d.cameras,...(d.externalCameras||[])].map(c=>[c.id,c])).values()){
  active.add(c.id);let card=cameraCards.get(c.id)
  if(!card){card=newCameraCard(c.id);cameraCards.set(c.id,card);holder.append(card.card)}
  if(!card.card.isConnected)holder.append(card.card)
  card.card.setAttribute('aria-label',cameraDisplayName(c));if(c.feed?.width>0&&c.feed?.height>0)card.feedAspect=c.feed.width/c.feed.height
  card.sourceStatus=c.status;card.videoHealth=c.videoHealth||null;card.name.textContent=cameraDisplayName(c);card.directPoseHypotheses=d.directPoseHypotheses||[];
  if(['sampled-jpeg','encoded-h264','encoded-video'].includes(c.streamType)){
   if(!card.external){card.external=true;stopNative(card,true);stopPoseStream(card);card.video.hidden=true;card.segments.hidden=true;card.overlay.hidden=true;card.freeze.hidden=true;card.lensOutline.hidden=true;card.img.alt=c.displayName+' sampled live camera';}
   const secure=c.pairedSecureVideo===true;if(card.secureDirect!==secure&&card.reader)stopNative(card,true);card.secureDirect=secure;card.encodedReady=secure||['encoded-h264','encoded-video'].includes(c.streamType);if(!card.encodedReady&&card.reader)stopNative(card);if(card.encodedReady&&card.videoFreshAt&&Date.now()-card.videoFreshAt>5000){stopNative(card,true);card.nextVideoRetry=Date.now()+1000}updateExternalRegistration(card,c);card.lens.textContent='Sampled';card.fps.textContent=c.sampleTargetHz?c.sampleTargetHz+' Hz':'—';card.fps.title='Sample target, not measured video FPS';card.latency.textContent='Rx —';card.latency.title='Capture clock not calibrated';card.angle.hidden=true;card.motion.hidden=true;card.meta.textContent=age(card.observedAt||c.observedAt);card.meta.title=c.feed?.width&&c.feed?.height?c.feed.width+'×'+c.feed.height+' original frame':'';
   if(card.encodedReady){card.feedMeta=c.feed;const pose=d.pose2d?.find(p=>p.source===c.id);if(pose&&!pose.stale&&pose.brokerFrameSha256){card.overlayMeta={observedAt:pose.observedAt,version:pose.observedAt+':'+pose.brokerFrameSha256,frameSketch:pose.frameSketch||null,frameWidth:pose.frameWidth,frameHeight:pose.frameHeight,width:pose.frameWidth,height:pose.frameHeight,detections:pose.poses.length,poseLandmarks:pose.poses.map(p=>p.map(l=>l?[l.x,l.y,Math.min(l.visibility??0,l.presence??0)]:null)),captureClock:pose.captureClock}}else card.overlayMeta=null;card.rtmpSource=false;card.udpDirect=false;ensureNative(card,c.feed);if(!card.video.hidden){feedBadge(card);continue}card.lens.textContent='Connecting';card.fps.textContent='— FPS';card.fps.title='Waiting for native presented frames'}
   if(!card.request&&c.status==='live'&&c.feed?.version&&card.version!==c.feed.version&&!document.hidden&&!full.hidden){const controller=new AbortController();card.request=controller;void(async()=>{try{const r=await fetch('/api/housebot/feed/'+encodeURIComponent(c.id),{cache:'no-store',signal:controller.signal});if(!r.ok)throw Error('sample unavailable');const blob=await r.blob(),at=r.headers.get('x-housebot-observed-at'),version=r.headers.get('x-housebot-frame-version');if(!feedIsFresh(at)||!version||card.request!==controller)return;const url=URL.createObjectURL(blob),prior=card.url;card.url=url;card.img.src=url;card.img.hidden=!card.video.hidden;card.observedAt=at;card.version=version;if(prior)URL.revokeObjectURL(prior)}catch{}finally{if(card.request===controller)card.request=null}})()}
   if(!feedIsFresh(card.observedAt)){card.img.hidden=true;card.meta.textContent='Awaiting current sampled frame'}continue;
  }
  card.meta.textContent=age(card.observedAt||c.observedAt)+(card.observedAt?(card.frameDetections===null?'':' · '+card.frameDetections+' detected'):(c.persons===null?'':' · '+c.persons+' detected'))+(c.inferenceMs===null?'':' · '+Math.round(c.inferenceMs)+' ms inference')
  if(cameraRelocating(c)){card.poseHold?.reset();card.fallbackHold?.reset()}
  // Stable scene contribution authority; independent of frame-level pose detections.
  const rtmp=c.id==='living'&&c.feed?.transport===RTMP_TRANSPORT,udpDirect=c.id==='living'&&c.feed?.transport==='direct_gopro_cohn_udp_ts_low_delay';
  if(card.rtmpSource!==rtmp||card.udpDirect!==udpDirect){if(card.rtmpSource!==undefined){stopNative(card,true);stopPoseStream(card);card.lensEpoch=null;card.lensAwaitEpoch=null;card.lensLatch=null;card.lensVisual=null;card.pendingLensVisual=null;stopLensGap(card)}card.rtmpSource=rtmp;card.udpDirect=udpDirect}
  const independent=c.independentCalibration,registration=!rtmp&&(independent?.state==='registered'||(!independent&&c.geometryStatus?.validForWorldGeometry===true))?'Registered':!rtmp&&independent?.state==='calibrating'?'Calibrating':'Not registered';
  if(card.registrationShown===undefined||typeof card.registrationShown!=='string'||rtmp||registration==='Calibrating'){card.registrationShown=registration;card.registrationPending=null}
  else if(card.registrationShown===registration){card.registrationPending=null}
  else if(card.registrationPending?.registration!==registration){card.registrationPending={registration,at:performance.now()}}
  else if(performance.now()-card.registrationPending.at>=1500){card.registrationShown=registration;card.registrationPending=null}
  if(card.sceneRegistration.textContent!==card.registrationShown)card.sceneRegistration.textContent=card.registrationShown;
  card.sceneRegistration.style.color=card.registrationShown==='Registered'?'var(--hb-nominal,#098DEB)':'var(--hb-attention,#F5D000)';
  const angle=cameraTilt(c);card.angle.textContent=angle?'Optical axis '+angle:'';card.angle.hidden=!angle
  card.motion.textContent=c.motion?.status?'Last motion: '+c.motion.status:'';card.motion.hidden=!c.motion?.status
  if(card.videoFreshAt&&Date.now()-card.videoFreshAt>5000){stopNative(card,true);card.nextVideoRetry=Date.now()+1000}
  if(!rtmp)applyLensEpoch(card,c.feed?.lensEpoch||c.lensEpoch);card.feedMeta=c.feed;card.lensEligibility=rtmp?null:c.lensEligibility;updateLensOutline(card,rtmp?null:c.lensVisual)
  const row=d.pose2d?.find(p=>p.source===c.id)
  card.fallbackMeta=c.feed?.poseLandmarks?c.feed:row?{version:row.observedAt,observedAt:row.observedAt,width:row.frameWidth,height:row.frameHeight,poseLandmarks:(row.poses||[]).map(p=>p.map(l=>l?[l.x,l.y,Math.min(l.visibility??0,l.presence??0)]:null))}:null
  ensureNative(card,c.feed)
  if(card.video.hidden)paintFallbackOverlay(card);feedBadge(card);paintSenseQuery(card,d.latestSenseQuery)
 }
 for(const [id,card] of cameraCards)if(!active.has(id)){clearTimeout(card.calibrationExpiry);card.request?.abort();stopNative(card);stopPoseStream(card);if(card.url)URL.revokeObjectURL(card.url);card.card.remove();cameraCards.delete(id)}
 scheduleCameraLayout()
}
export function occupancyLabel(o){
 const expected=Number.isSafeInteger(o?.expectedCount)&&o.expectedCount>=0?(o.expectedCountStatus==='confirmed'?'':'~')+o.expectedCount:'-'
 const visible=o?.worldEvidenceFresh===true&&Number.isSafeInteger(o.visibleConfirmedCount)&&o.visibleConfirmedCount>=0?String(o.visibleConfirmedCount):'-'
 return 'Apartment '+expected+' · Visible '+visible
}
function renderOccupancy(d){
 let el=q('hb-occupancy-count')
 if(!el){el=node('span',null,'hb-occupancy-count');el.id='hb-occupancy-count';el.style.cssText='font:13px var(--mono);color:#b7d7ff;white-space:nowrap;flex-shrink:0;font-variant-numeric:tabular-nums';q('hb-full-status').parentNode.append(el)}
 const label=occupancyLabel(d.homeOccupancy);if(el.textContent!==label)el.textContent=label
 el.title='Anonymous apartment occupancy estimate; visible count is independently observed. Unknown initial occupancy and unseen crossings may change accuracy.'
}
let restoredHouseScroll=false;const houseScrollKey='th.station.housebot.scroll.v1';full.addEventListener('scroll',()=>{if(restoredHouseScroll&&!full.hidden)try{localStorage.setItem(houseScrollKey,String(full.scrollTop))}catch{}},{passive:true});
function render(){
 if(!latest)return
 const d=latest;const live=d.cameras.filter(c=>c.status==='live').length,cal=d.calibration?.state||'pending'
 q('hb-mini-status').textContent=d.available?live+' / '+d.cameras.length+' cameras live':'Sensing unavailable'
 q('hb-mini-caption').textContent=dense?(d.trackedPositions?.length?'Dense reconstruction · '+d.trackedPositions.length+' inferred position'+(d.trackedPositions.length===1?'':'s'):'Dense reconstruction · provisional'):d.room?.visibilityEnvelope?(d.trackedPositions?.length?'Visibility envelope · '+d.trackedPositions.length+' inferred position'+(d.trackedPositions.length===1?'':'s'):'Visibility envelope · provisional'):d.room?.floor?(d.trackedPositions?.length?(d.room.walls?.length?'Observed surfaces · estimated position':'Observed floor · estimated position'):(d.room.walls?.length?'Observed surfaces · no current position':'Observed floor · no current estimated position')):d.room?(cal==='verified'?'Calibrated room':'Provisional spatial map'):'Camera views · calibration pending'
 for(const id of ['hb-full-status','hb-mini-status'])q(id).dataset.availability=d.available?'available':'unavailable';
 q('hb-full-status').textContent=(d.available?'Local sensing':'Sensing unavailable')+' · '+live+' cameras live'
 const registered=d.cameras.filter(c=>c.position&&cameraForward(c.orientation)&&!cameraRelocating(c)).length
 q('hb-calibration').textContent=cal==='verified'?'Verified calibration':cal==='registered'?registered+' / '+d.cameras.length+' cameras provisionally registered':'Calibration pending'
 q('hb-scene-caption').textContent=dense?('Provisional two-view dense depth reconstruction · '+dense.points.length.toLocaleString()+' colored points · '+dense.faces.length.toLocaleString()+' observed adjacent-depth triangles · Visibility envelope is not a surveyed boundary · '+(d.trackedPositions?.length?d.trackedPositions.length+' provisional tracked position'+(d.trackedPositions.length===1?'':'s'):'No current estimated position')+' · Unscaled room coordinates'):d.room?.visibilityEnvelope?('Observed line-of-sight envelope · '+(d.room.visibilityEnvelope.rayViews??'Measured')+' walkthrough views / '+(d.room.visibilityEnvelope.landmarks??'measured')+' landmarks · Not a surveyed room boundary · '+(d.trackedPositions?.length?d.trackedPositions.length+' provisional tracked position'+(d.trackedPositions.length===1?'':'s'):'No current estimated position')+' · Unscaled reconstruction; arrows indicate camera direction'):d.room?.floor?((d.room.walls?.length?d.room.walls.length+' provisional observed vertical surfaces (may include furniture) · ':'')+'Reconstructed COLMAP cloud ('+d.room.points.length+' reference landmarks) · Observed floor footprint · '+(d.room.floor.observedPoints??'Measured')+' floor points · '+(d.trackedPositions?.length?d.trackedPositions.length+' provisional tracked '+(d.trackedPositions.length===1?'position':'positions')+(d.trackedPositions.some(t=>t.rigPose)?' · Inferred monocular joints'+(d.trackedPositions.every(t=>t.rigPose?.roomUnitsPerMeter||d.room.roomUnitsPerMeter)?'':' (display scale)'):''):'No current estimated position')+' · '+(d.room.units||'Scale not calibrated')+(registered?' · Camera arrows = optical axis (not field of view)':'')):d.room?((d.room.coordinateFrame||'Reconstruction coordinate frame')+' · '+(d.room.units||'Scale not calibrated')+(d.poses3d.length?' · 3D tracked pose':' · No verified live 3D pose')):'Actual independent 2D pose estimates; not world locations.'
 const roomTarget=activeRoomTarget();if(roomTarget)splatRoom(roomTarget,d);else if(document.documentElement.dataset.crtSuspended==='true'||document.querySelector('.body-grid').hidden)releaseSplat()
 if(!full.hidden){
  
  renderCameraCards(d);if(!restoredHouseScroll){restoredHouseScroll=true;requestAnimationFrame(()=>{try{full.scrollTop=Math.max(0,Number(localStorage.getItem(houseScrollKey))||0)}catch{}})}
  const occ=d.occupancy,raw=d.cameras.map(c=>c.id+' '+(c.feed?.detections??c.persons??'–')).join(' / ');q('hb-sensing-count').textContent=(occ?'Confirmed tracks '+occ.confirmedPeople:'Confirmed tracks unavailable')+(raw?' · Raw detections '+raw:'')
  // Learning remains hidden while sensing is being validated.
 }
}
export function chooseHousebotMode(status){
 // The microphone wake/listen/recording lifecycle alone owns this tile.
 // The existing music output visualizer remains independent.
 return ['listening','transcribing'].includes(status?.phase)||(status?.metricFresh===true&&status?.points?.at(-1)?.recording===true)?'recording':'room'
}
function switchMode(status){const next=chooseHousebotMode(status);if(mode===next)return;mode=next;audio.dataset.housebotMode=mode;mini.hidden=mode!=='room';render();schedule()}
// Reuse Station's authenticated numeric RMS event, not another microphone,
 // recording, output visualizer or polling loop.
export function houseMicPath(d,level='rms'){
 const running=['ready','listening','transcribing','busy'].includes(d?.phase)
 if(!running||d.metricFresh!==true||!Number.isFinite(d.at))return ''
 const points=(Array.isArray(d.points)?d.points:[]).filter(p=>Number.isFinite(p.at)&&Number.isFinite(p[level])&&p[level]>=0&&p[level]<=32768&&p.at>=d.at-45000&&p.at<=d.at+1000).sort((a,b)=>a.at-b.at)
 const x=t=>Math.max(0,Math.min(800,800*(t-(d.at-45000))/45000)),y=rms=>Math.max(3,Math.min(67,67-64*Math.max(0,Math.min(1,(20*Math.log10(Math.max(1,rms)/32768)+75)/75))))
 let last=null
 return points.map(p=>{const op=last===null||p.at-last>1800?'M':'L';last=p.at;return op+x(p.at).toFixed(1)+' '+y(p[level]).toFixed(1)}).join(' ')
}

export function houseMicWakePaths(d){
 if(!['ready','listening','transcribing','busy'].includes(d?.phase)||d.metricFresh!==true||!Number.isFinite(d.at))return {raw:'',gated:'',threshold:'',title:''}
 const valid=v=>typeof v==='number'&&Number.isFinite(v)&&v>=0&&v<=1;
 const pts=(Array.isArray(d.points)?d.points:[]).filter(p=>Number.isFinite(p.at)&&p.at>=d.at-45000&&p.at<=d.at+1000&&valid(p.wakeRawScore)).sort((a,b)=>a.at-b.at);
 const x=t=>Math.max(0,Math.min(800,800*(t-(d.at-45000))/45000)),y=v=>67-64*v;
 function path(key,onlyDiff=false){let last=null;return pts.map(p=>{
  if(!valid(p[key])||onlyDiff&&Math.abs(p.wakeRawScore-p[key])<.02){last=null;return ''}
  const op=last===null||p.at-last>200?'M':'L';last=p.at;return op+x(p.at).toFixed(1)+' '+y(p[key]).toFixed(1)
 }).filter(Boolean).join(' ')}
 const latest=pts.at(-1),threshold=latest&&d.at-latest.at<=1800&&valid(latest.wakeThreshold)?'M0 '+y(latest.wakeThreshold).toFixed(1)+'H800':'';
 const pct=v=>valid(v)?Math.round(v*100)+'%':'unavailable';
 const title=latest?'Wake activation (normalized 0–1, separate from microphone dB): raw '+pct(latest.wakeRawScore)+'; VAD-gated '+pct(latest.wakeScore)+'; threshold '+pct(latest.wakeThreshold)+'; VAD '+pct(latest.wakeVAD):'';
 return {raw:path('wakeRawScore'),gated:path('wakeScore',true),threshold,title};
}

export function houseMicOutputLabel(d){
 const points=(d?.points||[]).filter(p=>Number.isFinite(p.cleanRms)&&Number.isFinite(p.rms)&&['active','shadow'].includes(p.aecMode)&&Number.isFinite(p.at)&&d.at-p.at>=0&&d.at-p.at<1800);
 const last=points.at(-1);if(!last)return 'AEC OUTPUT UNAVAILABLE';
 const same=points.every(p=>p.cleanRms===p.rms);
 return 'AEC OUTPUT'+(last.aecMode==='shadow'?' (SHADOW)':same?' (MATCHES RAW)':'');
}
function renderHouseMic(d){
 const line=q('hb-mic-path'),missing=q('hb-mic-unavailable');if(!line||!missing)return
 const path=houseMicPath(d);line.setAttribute('d',path)
 let clean=q('hb-mic-clean');if(!clean){clean=document.createElementNS('http://www.w3.org/2000/svg','path');clean.id='hb-mic-clean';clean.setAttribute('fill','none');line.parentElement.append(clean)}
 clean.setAttribute('d',houseMicPath(d,'cleanRms'));
 let row=q('hb-mic-caption-row');if(!row){row=document.createElement('div');row.id='hb-mic-caption-row';q('hb-mic-strip').append(row)}
 let label=q('hb-mic-clean-caption');if(!label){label=document.createElement('span');label.id='hb-mic-clean-caption';row.append(label)}
 let rawLabel=q('hb-mic-raw-caption');if(!rawLabel){rawLabel=document.createElement('span');rawLabel.id='hb-mic-raw-caption';row.prepend(rawLabel)}rawLabel.textContent='RAW';
 label.textContent=houseMicOutputLabel(d);
 const heard=houseMicFallback?.housebotWake?.heard||d?.housebotWake?.heard;
 let heardPath=q('hb-mic-jarvis-heard');if(!heardPath){heardPath=document.createElementNS('http://www.w3.org/2000/svg','path');heardPath.id='hb-mic-jarvis-heard';heardPath.setAttribute('fill','none');line.parentElement.append(heardPath)}
 heardPath.setAttribute('d',heard?houseMicPath({...d,phase:'ready',metricFresh:true,points:heard.points}):'')
 let heardLabel=q('hb-jarvis-heard-caption');if(!heardLabel){heardLabel=document.createElement('div');heardLabel.id='hb-jarvis-heard-caption';q('hb-mic-strip').append(heardLabel)}
 heardLabel.hidden=!heard||!path;heardLabel.textContent=heard?'HEARD: '+(heard.text||'No words recognized'):'';heardLabel.title=heard?.text||'';
 const wake=houseMicWakePaths(d),parent=line.parentElement;
 // Draw only the actual returned, contiguous clip interval in the same 45-second time coordinates as the waveform. Metadata-only sense_audio calls have no clip.
 let region=q('hb-mic-sense-range');if(!region){region=document.createElementNS('http://www.w3.org/2000/svg','rect');region.id='hb-mic-sense-range';region.setAttribute('y','1.5');region.setAttribute('height','67');region.setAttribute('aria-hidden','true');parent.prepend(region)}
 const range=latest?.latestSenseQuery?.audioRange,t=d?.at,lo=Math.max(t-45000,range?.startAt),hi=Math.min(t,range?.endAt);
 if(path&&Number.isFinite(lo)&&Number.isFinite(hi)&&hi>lo){region.style.display='';region.setAttribute('x',String(800*(lo-(t-45000))/45000));region.setAttribute('width',String(800*(hi-lo)/45000))}else{region.style.display='none'}
 for(const [id,value] of [['hb-mic-wake-threshold',wake.threshold],['hb-mic-wake-raw',wake.raw],['hb-mic-wake-gated',wake.gated]]){
  let p=q(id);if(!p){p=document.createElementNS('http://www.w3.org/2000/svg','path');p.id=id;p.setAttribute('fill','none');parent.append(p)}
  p.setAttribute('d',value);
 }
 let title=q('hb-mic-wake-title');if(!title){title=document.createElementNS('http://www.w3.org/2000/svg','title');title.id='hb-mic-wake-title';parent.prepend(title)}title.textContent=wake.title||'Microphone level';

 missing.hidden=!!path;missing.textContent=d?.phase==='off'?'Mic off':'Mic unavailable'
}
let houseMicSource=null,houseMicTimer=null,houseMicPoints=[],houseMicLastAt=0,houseMicFallback=null
const homeJarvisHost=q('hb-home-jarvis-host'),roomJarvisHost=q('hb-room-jarvis-host'),jarvisStrip=q('hb-jarvis-strip'),mainGrid=document.querySelector('.body-grid');
function visibleJarvisHost(){if(document.documentElement.dataset.crtSuspended==='true')return null;return !full.hidden?roomJarvisHost:!mainGrid.hidden?homeJarvisHost:null}
function placeJarvisStrip(){const host=visibleJarvisHost();if(host&&jarvisStrip.parentNode!==host)host.append(jarvisStrip)}
function measureMainHeight(){if(mainGrid.hidden)return;const top=mainGrid.getBoundingClientRect().top,station=document.querySelector('.station'),bottom=parseFloat(getComputedStyle(station).paddingBottom)||0;mainGrid.style.setProperty('--station-main-available',Math.max(120,innerHeight-top-bottom)+'px')}
addEventListener('resize',measureMainHeight,{passive:true});if(globalThis.ResizeObserver){const observer=new ResizeObserver(measureMainHeight);observer.observe(document.querySelector('.generic-header'))}
const micHouseVisible=()=>!!visibleJarvisHost()
function houseMicHighFresh(){return houseMicLastAt>0&&Date.now()-houseMicLastAt<1800&&!['off','error','unavailable'].includes(houseMicFallback?.phase)}
function paintHouseMic(){
 if(!houseMicHighFresh()){renderHouseMic(houseMicFallback);return}
 // One 80ms jitter buffer; reveal two independently measured windows at
 // their real 40ms cadence. Scroll actual observations, never interpolate
 // amplitudes or manufacture signal between samples.
 const at=Date.now()-80
 renderHouseMic({at,phase:houseMicFallback?.phase||'ready',metricFresh:true,points:houseMicPoints.filter(p=>p.at<=at)})
}
function syncHouseMic(){
 placeJarvisStrip();measureMainHeight();
 if(!micHouseVisible()){
  houseMicSource?.close();houseMicSource=null;clearInterval(houseMicTimer);houseMicTimer=null;houseMicPoints=[];houseMicLastAt=0;return
 }
 if(houseMicSource)return
 const source=new EventSource('/api/housebot/mic-stream');houseMicSource=source
 source.onmessage=e=>{if(source!==houseMicSource)return;try{
  const d=JSON.parse(e.data);if(!['snapshot','samples'].includes(d.kind)||!Array.isArray(d.points))return
  if(d.kind==='snapshot'){houseMicPoints=[];houseMicLastAt=0}
  for(const p of d.points)if(Number.isSafeInteger(p.at)&&p.at>houseMicLastAt&&Number.isFinite(p.rms)&&p.rms>=0&&p.rms<=32768){houseMicPoints.push(p);houseMicLastAt=p.at}
  const cutoff=Date.now()-45100;while(houseMicPoints.length&&houseMicPoints[0].at<cutoff)houseMicPoints.shift()
 }catch{}}
 source.onerror=()=>{if(source===houseMicSource){houseMicLastAt=0;renderHouseMic(houseMicFallback)}}
 houseMicTimer=setInterval(paintHouseMic,40)
}
document.addEventListener('station-audio-status',e=>{houseMicFallback=e.detail;switchMode(e.detail);syncHouseMic();if(!houseMicHighFresh())renderHouseMic(e.detail)})
function needed(){return document.documentElement.dataset.crtSuspended!=='true'&&(!full.hidden||!mini.hidden&&!document.querySelector('.body-grid').hidden)}
function schedule(){if(timer||request||!needed())return;timer=setTimeout(()=>{timer=null;void poll()},200)}
async function poll(){if(!needed()||request)return;request=new AbortController();try{const r=await fetch('/api/housebot',{cache:'no-store',signal:AbortSignal.any([request.signal,AbortSignal.timeout(7000)])});if(!r.ok)throw Error();latest=await r.json();render()}catch{if(latest){latest={...latest,available:false,cameras:latest.cameras.map(c=>({...c,status:'stale',persons:null})),pose2d:latest.pose2d.map(p=>({...p,stale:true,poses:[]})),poses3d:[],trackedPositions:[],personProjections:[],directPoseHypotheses:[]};render()}}finally{request=null;schedule()}}
function viewChanged(){if(full.hidden||document.documentElement.dataset.crtSuspended==='true'){for(const card of cameraCards.values()){stopNative(card);stopPoseStream(card)}}syncHouseMic();const target=activeRoomTarget();if(!target&&(document.documentElement.dataset.crtSuspended==='true'||document.querySelector('.body-grid').hidden))releaseSplat();clearTimeout(timer);timer=null;if(!needed())request?.abort();else{if(target&&!latest)splatRoom(target,{cameras:[]});render();schedule()}}
document.addEventListener('visibilitychange',()=>{if(document.hidden){for(const card of cameraCards.values()){stopNative(card);stopPoseStream(card)}}else render()})
document.addEventListener('station-housebot-view',viewChanged)
document.addEventListener('station-display-power',viewChanged)
q('hb-mini-open').addEventListener('click',()=>q('station-housebot').click())
q('hb-room-scene').addEventListener('pointerdown',e=>{if(!latest?.room)return;roomViewInitialized=true;drag={x:e.clientX,y:e.clientY};e.currentTarget.setPointerCapture(e.pointerId)})
q('hb-room-scene').addEventListener('pointermove',e=>{if(!drag)return;yaw+=(e.clientX-drag.x)*.008;pitch=Math.max(-1.4,Math.min(1.4,pitch+(e.clientY-drag.y)*.008));drag={x:e.clientX,y:e.clientY};try{localStorage.setItem('th.station.housebot.fallback.view.v1',JSON.stringify({yaw,pitch}))}catch{};scene(q('hb-room-scene'),latest,false)})
for(const k of ['pointerup','pointercancel'])q('hb-room-scene').addEventListener(k,()=>drag=null)
switchMode()

// Owner-directed local Jarvis stop / re-arm, independent of the room agent.
{const button=document.getElementById('hb-jarvis-control');if(button){let enabled=true,busy=false;const render=()=>{button.textContent=enabled?'STOP JARVIS':'ENABLE JARVIS';button.dataset.enabled=String(enabled)};const refresh=async()=>{if(busy)return;try{const r=await fetch('/api/jarvis/control',{cache:'no-store'});if(r.ok){enabled=(await r.json()).enabled;render()}}catch{}};button.addEventListener('click',async()=>{if(busy)return;busy=true;button.disabled=true;const action=enabled?'stop':'enable';try{const r=await fetch('/api/jarvis/control',{method:'POST',headers:{'X-Station-Jarvis':'1','X-Jarvis-Action':action}});const d=await r.json();if(!r.ok)throw Error(d.error);enabled=d.enabled;render();button.title=''}catch(e){button.title=String(e.message);button.textContent='RETRY JARVIS CONTROL'}finally{busy=false;button.disabled=false}});render();refresh();setInterval(refresh,2000)}}
