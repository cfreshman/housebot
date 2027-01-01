/** One per-room semaphore, limit two total including preview. Existing authorization is per chunk. */
function createRoomRequestBudget(limit=2){
 if(!Number.isInteger(limit)||limit<1||limit>2)throw Error('Invalid room download budget')
 let active=0;const wait=[];let closed=false
 const drain=()=>{while(!closed&&active<limit&&wait.length){active++;wait.shift().resolve()}}
 return {async run(fn){if(closed)throw Error('Room closed');await new Promise((resolve,reject)=>{wait.push({resolve,reject});drain()});try{if(closed)throw Error('Room closed');return await fn()}finally{active--;drain()}},close(){closed=true;while(wait.length)wait.shift().reject(Error('Room closed'))},get active(){return active}}
}
/** No unbounded promises or prefetch; fixed two workers filling only the exact manifest output. */
async function orderedRoomDownload({asset,workers=2,request,onProgress=()=>{},active=()=>true}){
 if(!Number.isSafeInteger(asset.size)||asset.size<=0||!Number.isSafeInteger(asset.chunkBytes)||asset.chunkBytes<=0||workers<1||workers>2)throw Error('Manifest invalid')
 const bytes=new Uint8Array(asset.size);let next=0,done=0,failed=null
 const work=async()=>{while(active()&&!failed){const offset=next;next+=asset.chunkBytes;if(offset>=asset.size)return;try{const b=await request(offset);if(!active())throw Error('Room cancelled');if(!(b instanceof Uint8Array)||b.length!==Math.min(asset.chunkBytes,asset.size-offset))throw Error('Range incomplete');bytes.set(b,offset);done+=b.length;onProgress(done,asset.size)}catch(e){failed=e;throw e}}}
 const result=await Promise.allSettled(Array.from({length:workers},work));if(failed)throw failed;if(!active()||done!==asset.size||result.some(x=>x.status==='rejected'))throw Error('Room download incomplete');return bytes
}


import {OrbitControls} from './orbit-controls-r180.mjs?v=190e03bd';
import * as THREE from '/housebot/vendor/three.module.min.js';
import {createProgressiveRoomPreview} from './progressive-room-preview.mjs?v=roomfit257';
const decode=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0))
const hex=b=>Array.from(new Uint8Array(b),x=>x.toString(16).padStart(2,'0')).join('')
const waitEvent=(target,event,signal,{ready=()=>false,timeout=15000}={})=>new Promise((resolve,reject)=>{
 let elapsed=0,last=performance.now(),clock;const clean=()=>{clearInterval(clock);target.removeEventListener(event,ok);target.removeEventListener('error',fail);signal?.removeEventListener('abort',abort)},ok=e=>{clean();resolve(e)},fail=()=>{clean();reject(Error(event+' media decoding failed'))},abort=()=>{clean();reject(Error('Media closed'))};
 if(signal?.aborted)return abort();if(ready())return ok();target.addEventListener(event,ok);target.addEventListener('error',fail);signal?.addEventListener('abort',abort,{once:true});clock=setInterval(()=>{const now=performance.now();if(!document.hidden)elapsed+=Math.min(1000,now-last);last=now;if(ready())ok();else if(elapsed>=timeout){clean();reject(Error(event+' timed out'))}},100)
})
const waitVisible=signal=>new Promise((resolve,reject)=>{const cleanup=()=>{document.removeEventListener('visibilitychange',step);signal.removeEventListener('abort',abort)},abort=()=>{cleanup();reject(Error('Media closed'))},step=()=>{if(!document.hidden){cleanup();resolve()}};if(signal.aborted)return abort();if(!document.hidden)return resolve();document.addEventListener('visibilitychange',step);signal.addEventListener('abort',abort,{once:true})})
// Use newest decodable buffered range, not wall-clock timestamps. This is
// decoder-buffer lead only: it is not a claim of actual capture-to-display latency.
export function liveEdgeDecision(start,end,time,starting=false){
 if(![start,end,time].every(Number.isFinite)||end<=start)return null;
 const target=Math.max(start,end-Math.min(.25,(end-start)*.45)),lead=end-time;
 const seek=starting||time<start-.05||time>end+.05||lead>.75?target:null;
 return {lead,seek,rate:seek!==null?1:lead>.60?1.12:lead>.50?1.04:1};
}
export function attachCameraStream(video,client,camera,status){
 let alive=true,session=null,url=null,media=null,buffer=null,webmStream=false,playPending=false;const cancel=new AbortController(),signal=cancel.signal
 const close=()=>{if(!alive)return;alive=false;cancel.abort();if(session){void client.request('camera.stream.close',{id:session}).catch(()=>{}).finally(()=>client.close())}else client.close();video.pause();video.removeAttribute('src');video.load();if(url)URL.revokeObjectURL(url)}
 const run=(async()=>{
  try{
   await waitVisible(signal);const M=globalThis.ManagedMediaSource||globalThis.MediaSource;if(!M)throw Error('Browser does not support native fragmented video')
   session=(await client.request('camera.stream.open',{camera})).id;if(!alive)return
   await waitVisible(signal);media=new M();video.muted=true;video.defaultMuted=true;video.playsInline=true;video.disableRemotePlayback=true;video.setAttribute('muted','');video.setAttribute('playsinline','');video.setAttribute('disableremoteplayback','');url=URL.createObjectURL(media)
   const sourceOpened=waitEvent(media,'sourceopen',signal,{ready:()=>media.readyState==='open',timeout:12000});sourceOpened.catch(()=>{});video.src=url;status('Opening native media')
   while(alive){
     await waitVisible(signal);const p=await client.request('camera.stream.pull',{id:session});if(!alive)return;await waitVisible(signal);if(p.waiting)continue
     if(!buffer){if(p.kind!=='init'||(!p.codec&&!p.mime))throw Error('Missing video initialization');const nativeMp4=p.codec?'video/mp4; codecs="'+p.codec+'"':null,webm='video/webm; codecs="vp8"';const mime=p.mime===webm?webm:p.mime===undefined||p.mime===null?nativeMp4:p.mime===nativeMp4?nativeMp4:null;if(!mime||!M.isTypeSupported(mime))throw Error(p.mime===webm?'Native WebM VP8 format not supported':'Native H264 format not supported');webmStream=mime===webm;status('Waiting for native decode');await sourceOpened;if(!alive)return;buffer=media.addSourceBuffer(mime);buffer.mode='segments'}
     const bytes=p.bytes??decode(p.base64),appended=waitEvent(buffer,'updateend',signal);appended.catch(()=>{});buffer.appendBuffer(bytes);await appended;if(!alive)return
     if(p.kind==='media'&&p.complete!==false&&buffer.buffered.length){
      const first=buffer.buffered.start(0),start=buffer.buffered.start(buffer.buffered.length-1),end=buffer.buffered.end(buffer.buffered.length-1),decision=liveEdgeDecision(start,end,video.currentTime,video.paused&&!playPending);
      if(decision){video.dataset.bufferLeadMs=String(Math.round(Math.max(0,decision.lead)*1000));if(decision.seek!==null&&!video.seeking)video.currentTime=decision.seek;if(video.playbackRate!==decision.rate)video.playbackRate=decision.rate;}
      if(video.paused&&!playPending){playPending=true;void video.play().then(()=>{if(alive)status('Native video connected')}).catch(()=>{}).finally(()=>playPending=false)}
      if(end-first>6&&video.currentTime-first>3&&!buffer.updating){const trimmed=waitEvent(buffer,'updateend',signal);trimmed.catch(()=>{});buffer.remove(first,video.currentTime-2.5);await trimmed}
     }
   }
  }catch(e){if(alive){status('Native camera stream unavailable: '+e.message);close()}}
 })();run.catch(()=>{})
 return {close}
}
// Aggregate only actual required room assets, not optional compact preview or estimated stage time.
// Keep a receipt of verified offsets (not payloads) so retries never count a chunk twice.
function createMeasuredRoomProgress(report){
 const key=a=>JSON.stringify([a.key,a.version,a.size,a.chunkBytes]);
 const usable=a=>!!a&&Number.isSafeInteger(a.size)&&a.size>0&&a.size<=250000000&&Number.isSafeInteger(a.chunkBytes)&&a.chunkBytes>0;
 let targets=new Map(),verified=new Map(),total=null,last=null;
 const emit=()=>{if(total===null)return;const loaded=[...targets.keys()].reduce((n,k)=>n+(verified.get(k)?.bytes||0),0),percent=Math.min(99,Math.floor(loaded/total*100)),receipt=loaded+':'+total;if(last===receipt)return;last=receipt;report({percent,loadedBytes:loaded,totalBytes:total})};
 function configure(m){const measured=m.format==='hybrid-ply',first=measured?m.levels?.[0]:null,full=measured&&first?.name!=='full'?m.levels?.slice(1).find(l=>l.name==='full'):null;
  const assets=measured?[...(first?.assets||[]),...(full?.assets||[])]:[m],complete=!measured||first?.name==='full'||!!full;
  targets=new Map(assets.filter(usable).map(a=>[key(a),a]));for(const k of verified.keys())if(!targets.has(k))verified.delete(k);
  const n=[...targets.values()].reduce((sum,a)=>sum+a.size,0);total=complete&&assets.length>0&&assets.every(usable)&&Number.isSafeInteger(n)&&n>0?n:null;emit()}
 function received(asset,offset,bytes){const k=key(asset);if(!targets.has(k))return;let r=verified.get(k);if(!r){r={offsets:new Set(),bytes:0};verified.set(k,r)}if(r.offsets.has(offset))return;r.offsets.add(offset);r.bytes+=bytes;emit()}
 return {configure,received}
}
export function attachMeasuredRoom(container,client,status,{variant='hybrid',viewPreferences=null,onPreview=()=>{},onReady=()=>{},onFrame=()=>{},onProgress=()=>{}}={}){
 let alive=true,viewer=null,preview=null,unmountPreview=null,unmountNavigation=null,baseIdentity=null,previewStarted=false,retryDelay=1000
 const cancel=new AbortController(),signal=cancel.signal;
 const retryWait=ms=>new Promise((resolve,reject)=>{let timer;const clean=()=>{clearTimeout(timer);signal.removeEventListener('abort',abort)},abort=()=>{clean();reject(Error('Room closed'))};if(signal.aborted)return abort();timer=setTimeout(()=>{clean();resolve()},ms);signal.addEventListener('abort',abort,{once:true})});
 const revoked=e=>/grant unavailable|proof rejected|capability not granted|revoked|owner scope ended|^Closed$|^Room closed$/i.test(String(e?.message));
 const sameBase=m=>JSON.stringify([m.format,m.bounds,m.floor,m.transform,m.architecture,m.levels?.[0]]);
 const yaw=Math.atan2(.85,1.25)+Math.PI/2,elevation=1.1/Math.hypot(.85,1.25),defaultDirection=[Math.sin(yaw),elevation,Math.cos(yaw)],responsiveFraming=!!viewPreferences,initialSavedView=viewPreferences?.load();
 let userView=initialSavedView;
 const saveView=state=>{if(alive){userView=state;viewPreferences?.save(state)}};

 const budget=createRoomRequestBudget(2),progress=createMeasuredRoomProgress(onProgress);const close=()=>{if(!alive)return;alive=false;cancel.abort();budget.close();unmountNavigation?.();unmountNavigation=null;client.close();unmountPreview?.();unmountPreview=null;preview?.dispose();preview=null;viewer?.dispose();viewer=null}
 async function download(m,label){
   if(!Number.isSafeInteger(m.size)||m.size<=0||m.size>250000000||!Number.isSafeInteger(m.chunkBytes)||m.chunkBytes<=0)throw Error('Invalid measured-room manifest')
   return orderedRoomDownload({asset:m,workers:2,active:()=>alive,onProgress:(done,size)=>status(label+' '+Math.round(done/size*100)+'%'),request:offset=>budget.run(async()=>{
     if(!alive)throw Error('Cancelled');await waitVisible(signal);
     const chunk=await client.request('room.asset.chunk',{key:m.key,offset,version:m.version}),b=chunk.bytes??decode(chunk.base64);
     if(chunk.key!==m.key||chunk.offset!==offset||chunk.version!==m.version||b.length!==Math.min(m.chunkBytes,m.size-offset)||hex(await crypto.subtle.digest('SHA-256',b))!==chunk.sha256)throw Error('Room asset changed or failed integrity check')
     if(alive)progress.received(m,offset,b.length);return b
   })})
 }
 async function level(l){
  const result={name:l.name}
  for(const a of l.assets){const b=await download(a,'Loading '+l.name+' '+a.key.split('.')[1]);result[{splat:'checkpointUrl',mesh:'measuredSurfaceUrl',orientation:'orientationUrl'}[a.key.split('.')[1]]]=b}
  return result
 }
    function showPreview(m){if(preview||!alive)return;try{
    // Only discard an exact old owner auto-fit receipt (no absolute radius,
    // canonical unmanipulated target/direction and old responsive zoom formula).
    if(viewPreferences?.legacyOwner&&userView&&userView.baseRadius===undefined){
     const center=m.bounds?.min?.map((x,i)=>(x+m.bounds.max[i])/2),d=new THREE.Vector3(...defaultDirection).normalize().toArray(),old=Math.max(1.17,Math.min(1.45,container.clientHeight/container.clientWidth*1.22));
     if(center&&userView.target?.every((v,i)=>Math.abs(v-center[i])<1e-7)&&userView.direction?.every((v,i)=>Math.abs(v-d[i])<1e-7)&&Math.abs(userView.zoomFactor-old)<1e-7){userView=null;viewPreferences.clearLegacyAutoFit?.()}
    }preview=createProgressiveRoomPreview(container,{THREE,bounds:m.bounds,floor:m.floor,architecture:m.architecture,direction:defaultDirection,responsiveFraming,initialView:userView,onViewChange:saveView,onFrame});onPreview(preview);unmountPreview=bindGuestOrbitControls(container,preview);status('Room wireframe ready · loading points')}catch{preview?.dispose();preview=null}}
 async function attempt(){
   await waitVisible(signal);if(!alive)return;
   if(!viewer&&!previewStarted){
   let compact=null;try{compact=await client.request('room.asset.manifest',{variant:'hybrid-preview'})}catch(e){if(revoked(e))throw e}
   if(!alive)return;

   if(compact?.format==='hybrid-preview'){showPreview(compact);previewStarted=!!preview}
   async function pointChunk(a,offset){const c=await budget.run(()=>client.request('room.asset.chunk',{key:a.key,offset,version:a.version})),b=c.bytes??decode(c.base64);if(c.key!==a.key||c.offset!==offset||c.version!==a.version||b.length!==Math.min(a.chunkBytes,a.size-offset)||hex(await crypto.subtle.digest('SHA-256',b))!==c.sha256)throw Error('Preview integrity failed');if(alive&&preview)preview.addPointChunk(b,offset,a.version)}
   const a=compact?.preview;if(preview&&a?.key==='preview.points'&&a.format==='station-display-f32-rgba8-v1'&&Number.isSafeInteger(a.size)&&a.size>0&&a.size<=1048576&&a.size%16===0&&a.chunkBytes===65536){try{await pointChunk(a,0);void(async()=>{for(let o=a.chunkBytes;o<a.size&&alive&&preview;o+=a.chunkBytes)try{await pointChunk(a,o)}catch{break}})()}catch(e){if(revoked(e))throw e}}
   }
   const m=await client.request('room.asset.manifest',{variant});if(!alive)return;
   // A retained renderer may only refine its own exact base manifest. Do not count unrelated replacement bytes.
   if(!viewer||baseIdentity===sameBase(m))progress.configure(m);
   if(!viewer){showPreview(m);
   const {createRoomSplatViewer}=await import('/housebot/room-viewer.mjs?v=roomfit257');if(!alive)return
   const measured=m.format==='hybrid-ply'
   const opts=measured?await level(m.levels[0]):{name:'full',checkpointUrl:await download(m,'Loading original')}
   if(!alive)return
   status('Initializing Gaussian renderer')
   let firstFrame=false,expired=false,timeout
   const initialView=userView;const loading=createRoomSplatViewer(container,{...opts,initialView,responsiveFraming,...(responsiveFraming?{direction:defaultDirection,onViewChange:state=>{if(viewer)saveView(state)}}:{}),lodLevel:opts.name,referenceBounds:m.bounds,architecture:m.architecture,transform:m.transform,floor:m.floor??undefined,cutaway:true,objectSurfaces:m.architecture?.objects||[],pixelRatio:1,onFrame:data=>{firstFrame=true;if(alive&&!expired&&!preview)onFrame(data)}})
   loading.then(v=>{if(expired||!alive)v.dispose()},()=>{})
   let v;try{v=await Promise.race([loading,new Promise((_,reject)=>timeout=setTimeout(()=>{expired=true;reject(Error('Gaussian renderer initialization timed out'))},30000))])}catch(e){if(expired)await loading.catch(()=>{});throw e}finally{clearTimeout(timeout)}
   if(!alive)return
   status('Rendering first Gaussian frame')
   const deadline=performance.now()+12000;while(alive&&!firstFrame&&performance.now()<deadline)await new Promise(ok=>setTimeout(ok,100))
   if(!alive){v.dispose();return}if(!firstFrame){v.dispose();throw Error('Gaussian first frame timed out')}
   if(!alive){v.dispose();return}if(preview){if(userView)v.restoreView(userView);unmountPreview?.();unmountPreview=null;preview.dispose();preview=null}viewer=v;baseIdentity=sameBase(m);v.roomArchitecture=m.architecture||null;onReady(v);status(measured?'Room ready · refining detail':'Original room ready')
   unmountNavigation=bindGuestOrbitControls(container,v);
   }
   if(!alive||!viewer)return;
   if(m.format!=='hybrid-ply')return true;
   if(viewer.stats().bestLodLevel==='full')return true;
   if(baseIdentity!==sameBase(m))throw Error('Room manifest changed while refining');
   const full=m.levels.slice(1).find(l=>l.name==='full');
   if(!full)throw Error('Full room detail not available yet');
   const next=await level(full);if(!alive)return;
   await waitVisible(signal);if(!alive)return;
   await viewer.addDetailLevel(next);
   if(!alive)return;if(viewer.stats().bestLodLevel!=='full')throw Error('Room detail not installed');
   status('Room ready');return true;
 }
 // A dropped authority request, tab suspension, or incomplete level is not
 // a terminal renderer state. Retain the existing scene and one bounded loader.
 // Each retry obtains the currently authorized manifest and verifies all chunks.
 const run=(async()=>{while(alive){try{if(await attempt())return;if(!alive)return;throw Error('Room detail incomplete')}catch(e){if(!alive)return;if(revoked(e)){close();return}status(viewer?'Room ready – retrying detail':preview?'Room preview ready – retrying detail':'Reconnecting measured room');try{await retryWait(retryDelay);await waitVisible(signal)}catch{return}retryDelay=Math.min(10000,retryDelay*2)}}})();run.catch(()=>{})
 return {close}
}

// Registered sampled camera: true native JPEG snapshots, not interpolated video.
export function attachSampledCamera(image,client,camera,status,{rate=2}={}){
 let alive=true,timer=null,url=null,last=null;const cadence=1000/Math.max(.25,Math.min(4,Number(rate)||2));
 const wait=ms=>new Promise(ok=>timer=setTimeout(ok,ms));
 const close=()=>{if(!alive)return;alive=false;clearTimeout(timer);client.close();if(url){URL.revokeObjectURL(url);url=null}image.removeAttribute('src');image.hidden=true};
 const run=async()=>{while(alive){if(document.hidden||image.closest('.workspace-pane')?.hidden){await wait(cadence);continue}const started=performance.now();try{const f=await client.request('camera.snapshot',{camera});if(!alive)return;if(f.frameVersion!==last){const data=decode(f.jpeg);if(f.sha256&&hex(await crypto.subtle.digest('SHA-256',data))!==f.sha256)throw Error('Frame integrity mismatch');if(!alive)return;const next=URL.createObjectURL(new Blob([data],{type:'image/jpeg'}));const prior=url;url=next;image.src=next;image.hidden=false;if(prior)URL.revokeObjectURL(prior);last=f.frameVersion;status('Live sampled frame · '+new Date(f.observedAt).toLocaleTimeString())}}catch(e){if(alive)status('Waiting for fresh registered sensor frame')}if(alive)await wait(Math.max(50,cadence-(performance.now()-started)))}};void run();return{close};
}

// Upstream OrbitControls runs against a camera clone. The measured viewer
// remains the sole renderer and authority for calibrated target, cutaway and projection.
export function bindGuestOrbitControls(container,viewer){
 const proxy=viewer.camera.clone(),controls=new OrbitControls(proxy,container),oldTab=container.getAttribute('tabindex');container.setAttribute('tabindex','0');
 controls.enableDamping=false;controls.enablePan=true;controls.enableZoom=true;controls.screenSpacePanning=true;controls.minPolarAngle=Math.atan(1/3);controls.maxPolarAngle=Math.atan(10);controls.listenToKeyEvents(container);
 let previousZoom=proxy.zoom,mutating=false,active=false;
 const sync=()=>{if(mutating)return;mutating=true;const state=viewer.viewState(),c=viewer.camera;proxy.copy(c);proxy.zoom=1;proxy.updateProjectionMatrix();controls.target.set(...state.target);controls.minZoom=state.zoomFactor/4;controls.maxZoom=state.zoomFactor/.35;previousZoom=proxy.zoom;controls.update();mutating=false};
 const begin=()=>{if(active)return;active=true;viewer.beginNavigation()};
 const end=()=>{if(!active)return;active=false;viewer.endNavigation()};
 const change=()=>{if(mutating)return;mutating=true;try{
  const before=viewer.viewState(),from=proxy.position.clone().sub(controls.target).normalize(),direction=from.toArray();
  if(direction.some((n,i)=>Math.abs(n-before.direction[i])>1e-7))viewer.setView(direction);
  const c=viewer.camera,delta=controls.target.clone().sub(proxy.position.clone().set(...viewer.viewState().target)),unit=2*c.top/Math.max(1,container.clientHeight),right=proxy.position.clone().setFromMatrixColumn(c.matrixWorld,0),up=proxy.position.clone().setFromMatrixColumn(c.matrixWorld,1);
  if(unit>0&&delta.lengthSq()>1e-14)viewer.pan(-delta.dot(right)/unit,delta.dot(up)/unit);
  if(Math.abs(previousZoom/proxy.zoom-1)>1e-7)viewer.zoom(previousZoom/proxy.zoom);
  previousZoom=proxy.zoom;viewer.requestRender();
 }finally{mutating=false}};
 sync();controls.addEventListener('start',begin);controls.addEventListener('change',change);controls.addEventListener('end',end);
 let w=container.clientWidth,h=container.clientHeight;const resize=new ResizeObserver(()=>{if(w!==container.clientWidth||h!==container.clientHeight){w=container.clientWidth;h=container.clientHeight;requestAnimationFrame(sync)}});resize.observe(container);
 return ()=>{end();resize.disconnect();controls.removeEventListener('start',begin);controls.removeEventListener('change',change);controls.removeEventListener('end',end);controls.dispose();if(oldTab===null)container.removeAttribute('tabindex');else container.setAttribute('tabindex',oldTab)};
}

