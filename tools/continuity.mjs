// Adapters for the paired, shared Room/Camera renderer and current RPC client.
function one(s,before,after){
 if(s.split(before).length!==2)throw Error('Review client binding '+before.slice(0,55))
 return s.replace(before,()=>after)
}
function between(s,begin,end,body){
 const start=s.indexOf(begin),stop=s.indexOf(end,start+1)
 if(start<0||stop<0)throw Error('Review client range '+begin)
 return s.slice(0,start)+body+s.slice(stop)
}
export function integrateContinuity({edit,uiFile,next,brand}){
 const modify=(file,fn)=>{edit('public/'+file,s=>fn(s.replaceAll('\r\n','\n')));brand.push('public/'+file)}
 modify('housebot-layout.mjs',s=>s+'\n'+uiFile('continuity.mjs'))
 modify('housebot/shared-room-camera.css',s=>s+'\n'+uiFile('theme.css').replace(':root',':host').replace('--line:','--housebot-line:')+'\n'+uiFile('continuity.css'))
 modify('housebot/app.mjs',s=>{
  s=one(s,'import {retainedTabs,bindTabs','import {retainOwnerWindow,retainedTabs,bindTabs')
  s=one(s,"from './housebot-rpc.mjs'","from './housebot-rpc.mjs?v="+next+"'")
  s=one(s,"from './owner-room-reader.mjs'","from './owner-room-reader.mjs?v="+next+"'")
  const start=s.lastIndexOf("window.addEventListener('pagehide',e=>{saveScroll(presented);")
  const end=s.indexOf("window.addEventListener('online',",start)
  if(start<0||end<start||s.slice(s.indexOf('\n',end)).trim())throw Error('Review owner page events')
  return s.slice(0,start)+`
retainOwnerWindow({
 offline:()=>$('state').dataset.status!=='online',
 background(){
  clearOwnerRetry()
  saveScroll(presented)
  sharedOwnerView?.visibilityChanged(true)
  if(view==='history')for(const m of panes.get(view).media)m.hide?.()
 },
 async resume(returned){
  if(booting)return
  if(ownerReconnect){clearOwnerRetry();return boot(null,true)}
  if($('views').hidden||!client)return
  if(returned&&view==='history')for(const m of panes.get(view).media)m.show?.()
  if(['room','cameras'].includes(view)){
   if(returned)sharedOwnerView?.visibilityChanged(false)
   sharedOwnerLastInventory=0
   void refreshRoom()
  }
  // Connection is idempotent. Do not replay any pending user action.
  await client.connect()
 },
 dispose(){
  clearInterval(roomTick)
  syncOptics?.stop();syncClient?.close();cleanupMedia()
  void residentIntercom?.close();client?.close()
 }
})
`
 })
 modify('housebot/owner-room-reader.mjs',s=>one(s,'return {grant,device:binding,','return {grant,ownerViewScope:cacheScope,device:binding,'))
 modify('housebot/housebot-rpc.mjs',s=>{
  s=one(s,'async function connect(){\n  if(ready)return;if(ws)throw Error(\'Connecting\')',`let opening=null
 function connect(){
  if(ready&&ws?.readyState===1)return Promise.resolve()
  if(opening)return opening
  if(ready)close()
  const job=open().finally(()=>{if(opening===job)opening=null})
  opening=job
  return job
 }
 async function open(){`)
  s=one(s,"setTimeout(()=>{close();no(Error('Connection timed out'))}","setTimeout(()=>{if(ws===s)close();no(Error('Connection timed out'))}")
  s=one(s,'if(!ready)await connect()','await connect()')
  return one(s,"current=null;reject(Error('Request timed out'))","current=null;reject(Error('Request timed out'));close()")
 })
 modify('housebot/shared-room-camera.mjs',s=>{
  s=one(s,'import {mediaDeck}', 'import {mediaDeck,presentCamera}')
  s=one(s,'ownerPreview,rememberRoomView=false','ownerPreview,ownerViewScope=null,rememberRoomView=false')
  s=one(s,"if(!rememberRoomView||typeof device?.grantId!=='string')return null;const key='housebot-guest-room-view-v1:'+JSON.stringify([device.grantId,cap.resource]);",`const owner=device?.owner===true&&ownerViewScope
 if(!owner&&(!rememberRoomView||typeof device?.grantId!=='string'))return null
 const key=(owner?'housebot-owner-room-view-v1:':'housebot-guest-room-view-v1:')+JSON.stringify([owner||device.grantId,cap.resource])
 `)
  s=one(s,'return JSON.parse(localStorage.getItem(key)||\'null\')',"const saved=JSON.parse((owner?sessionStorage:localStorage).getItem(key)||'null');if(owner&&saved)restoredOwner=true;return saved")
  s=one(s,'if(localStorage.getItem(key)!==value)localStorage.setItem(key,value)','const storage=owner?sessionStorage:localStorage;if(storage.getItem(key)!==value)storage.setItem(key,value)')
  s=one(s,'// Only the guest opts in: store camera preferences per accepted device grant and room.','// Session-only owner pose and existing per-grant guest preferences.')
  s=one(s,'function roomViewPreferences(cap)','let restoredOwner=false;\nfunction roomViewPreferences(cap)')
  s=one(s,'if(!manipulated&&!rememberRoomView&&','if(!manipulated&&!rememberRoomView&&!restoredOwner&&')
  s=one(s,'if(hadPreview||rememberRoomView){','if(hadPreview||rememberRoomView||restoredOwner||manipulated){')
  s=one(s,'function visibilityChanged(){if(document.hidden){','function visibilityChanged(hidden=document.hidden){if(hidden){')
  // The preview signals a completed point render. The Gaussian renderer calls
  // onReady only after presenting its first frame. Preserve all pin layers.
  s=one(s,'let restoredOwner=false;', 'let restoredOwner=false,geometryVisible=false;')
  s=one(s,'drawRoomWireframe(roomOverlay,','if(!geometryVisible)drawRoomWireframe(roomOverlay,')
  s=one(s,'onReady:v=>{if(at!==epoch)return;', 'onReady:v=>{if(at!==epoch)return;geometryVisible=true;')
  s=one(s,'onFrame:({project})=>paintOverlay(project)', 'onFrame:({project,preview,pointCount})=>{if(at!==epoch)return;if(preview&&pointCount>0)geometryVisible=true;paintOverlay(project)}')
  s=one(s,'function clearSnapshot(t){t.hasFrame=false;',`function clearSnapshot(t){t.hasFrame=false;t.freeze?.removeAttribute('data-stale');`)
  s=one(s,'Math.min(1,320/v.videoWidth,180/v.videoHeight)','Math.min(1,640/v.videoWidth,360/v.videoHeight)')
  s=one(s,'c.width=Math.max(1,Math.round(v.videoWidth*scale));c.height=Math.max(1,Math.round(v.videoHeight*scale));','const w=Math.max(1,Math.round(v.videoWidth*scale)),h=Math.max(1,Math.round(v.videoHeight*scale));if(c.width!==w)c.width=w;if(c.height!==h)c.height=h;')
  s=one(s,'}catch{clearSnapshot(t)}}\nfunction markTile','}catch{if(!t.hasFrame)clearSnapshot(t)}}\nfunction markTile')
  s=between(s,"t.button.dataset.state=playing?'live'","function stopTile(",`presentCamera(t,{live:playing,unavailable:status==='Unavailable',status,detail:expanded===t&&shadow.querySelector('#detailBody .detail-status')});updateCameraOverlay()}
`)
  s=between(s,'const show=(text,good)=>{if(!alive())return;', 'const watchdog=setInterval',`const show=(status,live)=>{if(!alive())return;t.playBlocked=false;presentCamera(t,{sampled:true,status,live,unavailable:!live&&!t.hasFrame,detail:expanded===t&&shadow.querySelector('#detailBody .detail-status')});updateCameraOverlay()};
  const clear=()=>show('Reconnecting',false);
  `)
  s=one(s,'if(denied(e)){clear();readDenied();return}', 'if(denied(e)){clearSnapshot(t);readDenied();return}')
  s=one(s,"onFreeze:()=>{if(current())rememberFrame(t)}","onFreeze:()=>{if(current()){rememberFrame(t);markTile(t,'Reconnecting')}}")
  s=one(s,'if(t.button.hidden&&t.handle)stopTile(t);', 'if(t.button.hidden){if(t.handle)stopTile(t);else clearSnapshot(t)}')
  return s
 })
}
