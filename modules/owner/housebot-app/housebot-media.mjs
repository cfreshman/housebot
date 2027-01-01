const decode=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0))
const hex=b=>Array.from(new Uint8Array(b),x=>x.toString(16).padStart(2,'0')).join('')
const waitEvent=(target,event)=>new Promise((resolve,reject)=>{const clean=()=>{target.removeEventListener(event,ok);target.removeEventListener('error',fail)},ok=e=>{clean();resolve(e)},fail=()=>{clean();reject(Error('Media decoding failed'))};target.addEventListener(event,ok);target.addEventListener('error',fail)})
export function attachCameraStream(video,client,camera,status){
 let alive=true,session=null,url=null,media=null,buffer=null
 const close=()=>{if(!alive)return;alive=false;if(session){void client.request('camera.stream.close',{id:session}).catch(()=>{}).finally(()=>client.close())}else client.close();video.pause();video.removeAttribute('src');video.load();if(url)URL.revokeObjectURL(url)}
 const run=(async()=>{
  try{
   const M=globalThis.ManagedMediaSource||globalThis.MediaSource;if(!M)throw Error('Browser does not support fragmented MP4 playback')
   session=(await client.request('camera.stream.open',{camera})).id;if(!alive)return
   media=new M();video.muted=true;video.playsInline=true;video.disableRemotePlayback=true;url=URL.createObjectURL(media);video.src=url
   await waitEvent(media,'sourceopen')
   while(alive){
     const p=await client.request('camera.stream.pull',{id:session});if(!alive)return;if(p.waiting)continue
     if(!buffer){if(p.kind!=='init'||!p.codec)throw Error('Missing video initialization');const mime='video/mp4; codecs="'+p.codec+'"';if(!M.isTypeSupported(mime))throw Error('Native H264 format not supported');buffer=media.addSourceBuffer(mime);buffer.mode='segments'}
     const bytes=p.bytes??decode(p.base64);buffer.appendBuffer(bytes);await waitEvent(buffer,'updateend');if(!alive)return
     if(p.kind==='media'&&buffer.buffered.length){
      const end=buffer.buffered.end(buffer.buffered.length-1),first=buffer.buffered.start(0)
      if(video.paused){video.currentTime=Math.max(first,end-.25);await video.play().catch(()=>{});status('Native video connected')}
      if(video.currentTime-first>12&&!buffer.updating){buffer.remove(first,video.currentTime-5);await waitEvent(buffer,'updateend')}
     }
   }
  }catch(e){if(alive){status('Native camera stream unavailable: '+e.message);close()}}
 })();run.catch(()=>{})
 return {close}
}
export function attachMeasuredRoom(container,client,status){
 let alive=true,viewer=null
 const close=()=>{alive=false;client.close();viewer?.dispose();viewer=null}
 const run=(async()=>{
  try{
   const m=await client.request('room.asset.manifest');if(!alive)return
   if(m.format!=='ply'||!Number.isSafeInteger(m.size)||m.size<=0||m.size>250000000||!Number.isSafeInteger(m.chunkBytes)||m.chunkBytes<=0)throw Error('Invalid measured-room manifest')
   const bytes=new Uint8Array(m.size)
   for(let offset=0;offset<m.size&&alive;offset+=m.chunkBytes){
     const chunk=await client.request('room.asset.chunk',{offset,version:m.version});const b=chunk.bytes??decode(chunk.base64)
     if(chunk.offset!==offset||chunk.version!==m.version||b.length!==Math.min(m.chunkBytes,m.size-offset)||hex(await crypto.subtle.digest('SHA-256',b))!==chunk.sha256)throw Error('Room asset changed or failed integrity check')
     bytes.set(b,offset);status('Downloading measured room: '+Math.round((offset+b.length)/m.size*100)+'%')
   }
   if(!alive)return
   status('Preparing 3D renderer…')
   const {createRoomSplatViewer}=await import('./room-viewer.mjs')
   if(!alive)return
   const v=await createRoomSplatViewer(container,{checkpointUrl:'room.ply?scan=normal',checkpointBytes:bytes,transform:m.transform,floor:m.floor??undefined,objectSurfaces:m.architecture?.objects||[],pixelRatio:1})
   if(!alive){v.dispose();return}viewer=v
   status(v.stats().splats.toLocaleString()+' measured Gaussians · drag to orbit')
   let yaw=Math.atan2(.85,1.25),elevation=1.1/Math.hypot(.85,1.25),drag=null
   container.onpointerdown=e=>{drag={x:e.clientX,y:e.clientY,pan:e.shiftKey};container.setPointerCapture(e.pointerId);v.beginNavigation()}
   container.onpointermove=e=>{if(!drag)return;const dx=e.clientX-drag.x,dy=e.clientY-drag.y;drag.x=e.clientX;drag.y=e.clientY;if(drag.pan)v.pan(dx,dy);else{yaw-=dx*.008;elevation=Math.max(.1,Math.min(3,elevation+dy*.008));v.setView([Math.sin(yaw),elevation,Math.cos(yaw)])}}
   for(const name of ['pointerup','pointercancel','lostpointercapture'])container.addEventListener(name,()=>{drag=null;v.endNavigation()})
   container.addEventListener('wheel',e=>{e.preventDefault();v.navigationPulse();v.zoom(Math.exp(e.deltaY*.001))},{passive:false})
  }catch(e){if(alive){status('Measured 3D room unavailable: '+e.message);close()}}
 })();run.catch(()=>{})
 return {close}
}
