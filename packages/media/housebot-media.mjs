const decode=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0))
const hex=b=>Array.from(new Uint8Array(b),x=>x.toString(16).padStart(2,'0')).join('')
const waitEvent=(target,event)=>new Promise((resolve,reject)=>{const clean=()=>{target.removeEventListener(event,ok);target.removeEventListener('error',fail)},ok=e=>{clean();resolve(e)},fail=()=>{clean();reject(Error('Media decoding failed'))};target.addEventListener(event,ok);target.addEventListener('error',fail)})
export function attachCameraStream(video,client,camera,status){
 let alive=true,session=null,url=null,media=null,buffer=null,webmStream=false
 const close=()=>{if(!alive)return;alive=false;if(session){void client.request('camera.stream.close',{id:session}).catch(()=>{}).finally(()=>client.close())}else client.close();video.pause();video.removeAttribute('src');video.load();if(url)URL.revokeObjectURL(url)}
 const run=(async()=>{
  try{
   const M=globalThis.ManagedMediaSource||globalThis.MediaSource;if(!M)throw Error('Browser does not support fragmented MP4 playback')
   session=(await client.request('camera.stream.open',{camera})).id;if(!alive)return
   media=new M();video.muted=true;video.playsInline=true;video.disableRemotePlayback=true;url=URL.createObjectURL(media);video.src=url
   await waitEvent(media,'sourceopen')
   while(alive){
     const p=await client.request('camera.stream.pull',{id:session});if(!alive)return;if(p.waiting)continue
     if(!buffer){if(p.kind!=='init'||(!p.codec&&!p.mime))throw Error('Missing video initialization');const nativeMp4=p.codec?'video/mp4; codecs="'+p.codec+'"':null,webm='video/webm; codecs="vp8"';const mime=p.mime===webm?webm:p.mime===undefined||p.mime===null?nativeMp4:p.mime===nativeMp4?nativeMp4:null;if(!mime||!M.isTypeSupported(mime))throw Error(p.mime===webm?'Native WebM VP8 format not supported':'Native H264 format not supported');webmStream=mime===webm;buffer=media.addSourceBuffer(mime);buffer.mode='segments'}
     const bytes=p.bytes??decode(p.base64);buffer.appendBuffer(bytes);await waitEvent(buffer,'updateend');if(!alive)return
     if(p.kind==='media'&&p.complete!==false&&buffer.buffered.length){
      const end=buffer.buffered.end(buffer.buffered.length-1),first=buffer.buffered.start(0)
      if(video.paused){video.currentTime=Math.max(first,end-.25);if(webmStream){void video.play().then(()=>{if(alive)status('Native video connected')}).catch(()=>{})}else{await video.play().catch(()=>{});status('Native video connected')}}
      if(end-video.currentTime>3)video.currentTime=Math.max(first,end-.5);
      if(video.currentTime-first>12&&!buffer.updating){buffer.remove(first,video.currentTime-5);await waitEvent(buffer,'updateend')}
     }
   }
  }catch(e){if(alive){status('Native camera stream unavailable: '+e.message);close()}}
 })();run.catch(()=>{})
 return {close}
}
export function attachMeasuredRoom(container,client,status,{variant='hybrid',onReady=()=>{},onFrame=()=>{}}={}){
 let alive=true,viewer=null
 const close=()=>{alive=false;client.close();viewer?.dispose();viewer=null}
 async function download(m,label){
   if(!Number.isSafeInteger(m.size)||m.size<=0||m.size>250000000||!Number.isSafeInteger(m.chunkBytes)||m.chunkBytes<=0)throw Error('Invalid measured-room manifest')
   const bytes=new Uint8Array(m.size)
   for(let offset=0;offset<m.size;offset+=m.chunkBytes){
     if(!alive)throw Error('Cancelled')
     const chunk=await client.request('room.asset.chunk',{key:m.key,offset,version:m.version}),b=chunk.bytes??decode(chunk.base64)
     if(chunk.key!==m.key||chunk.offset!==offset||chunk.version!==m.version||b.length!==Math.min(m.chunkBytes,m.size-offset)||hex(await crypto.subtle.digest('SHA-256',b))!==chunk.sha256)throw Error('Room asset changed or failed integrity check')
     bytes.set(b,offset);status(label+' '+Math.round((offset+b.length)/m.size*100)+'%')
   }
   return bytes
 }
 async function level(l){
  const result={name:l.name}
  for(const a of l.assets){const b=await download(a,'Loading '+l.name+' '+a.key.split('.')[1]);result[{splat:'checkpointUrl',mesh:'measuredSurfaceUrl',orientation:'orientationUrl'}[a.key.split('.')[1]]]=b}
  return result
 }
 const run=(async()=>{
  try{
   const m=await client.request('room.asset.manifest',{variant});if(!alive)return
   const {createRoomSplatViewer}=await import('./room-viewer.mjs');if(!alive)return
   const measured=m.format==='hybrid-ply'
   const opts=measured?await level(m.levels[0]):{name:'full',checkpointUrl:await download(m,'Loading original')}
   if(!alive)return
   const v=await createRoomSplatViewer(container,{...opts,lodLevel:opts.name,referenceBounds:m.bounds,architecture:m.architecture,transform:m.transform,floor:m.floor??undefined,cutaway:true,objectSurfaces:m.architecture?.objects||[],pixelRatio:1,onFrame})
   if(!alive){v.dispose();return}viewer=v;onReady(v);status(measured?'Room ready · refining detail':'Original room ready')
   let yaw=Math.atan2(.85,1.25),elevation=1.1/Math.hypot(.85,1.25),drag=null
   container.onpointerdown=e=>{drag={x:e.clientX,y:e.clientY,pan:e.shiftKey};container.setPointerCapture(e.pointerId);v.beginNavigation()}
   container.onpointermove=e=>{if(!drag)return;const dx=e.clientX-drag.x,dy=e.clientY-drag.y;drag.x=e.clientX;drag.y=e.clientY;if(drag.pan)v.pan(dx,dy);else{yaw-=dx*.008;elevation=Math.max(.1,Math.min(3,elevation+dy*.008));v.setView([Math.sin(yaw),elevation,Math.cos(yaw)])}}
   for(const name of ['pointerup','pointercancel','lostpointercapture'])container['on'+name]=()=>{drag=null;v.endNavigation()}
   container.onwheel=e=>{e.preventDefault();v.navigationPulse();v.zoom(Math.exp(e.deltaY*.001))}
   if(measured)for(const l of m.levels.slice(1)){
     if(!alive)return
     try{const next=await level(l);if(!alive)return;await v.addDetailLevel(next);if(alive)status(l.name==='full'?'Room ready':'Room ready · refining detail')}catch(e){if(alive)status('Room ready · further detail unavailable');break}
   }
  }catch(e){if(alive){status('Measured 3D room unavailable: '+e.message);close()}}
 })();run.catch(()=>{})
 return {close}
}

// Registered sampled camera: true native JPEG snapshots, not interpolated video.
export function attachSampledCamera(image,client,camera,status,{rate=2}={}){
 let alive=true,timer=null,url=null,last=null;const cadence=1000/Math.max(.25,Math.min(4,Number(rate)||2));
 const wait=ms=>new Promise(ok=>timer=setTimeout(ok,ms));
 const close=()=>{if(!alive)return;alive=false;clearTimeout(timer);client.close();if(url){URL.revokeObjectURL(url);url=null}image.removeAttribute('src');image.hidden=true};
 const run=async()=>{while(alive){if(document.hidden||image.closest('.workspace-pane')?.hidden){await wait(cadence);continue}const started=performance.now();try{const f=await client.request('camera.snapshot',{camera});if(!alive)return;if(f.frameVersion!==last){const data=decode(f.jpeg);if(f.sha256&&hex(await crypto.subtle.digest('SHA-256',data))!==f.sha256)throw Error('Frame integrity mismatch');if(!alive)return;const next=URL.createObjectURL(new Blob([data],{type:'image/jpeg'}));const prior=url;url=next;image.src=next;image.hidden=false;if(prior)URL.revokeObjectURL(prior);last=f.frameVersion;status('Live sampled frame · '+new Date(f.observedAt).toLocaleTimeString())}}catch(e){if(alive)status('Waiting for fresh registered sensor frame')}if(alive)await wait(Math.max(50,cadence-(performance.now()-started)))}};void run();return{close};
}