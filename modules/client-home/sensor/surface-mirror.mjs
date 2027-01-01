import {receiveSurface} from './surface-receiver.mjs';
export function mountKioskSurface(surface,{client,enabled=()=>true,onStatus=()=>{},beforeReload=()=>{},onControl=()=>{},receive=receiveSurface,interval=3000,controlInterval=5000,now=()=>performance.now()}){
 let closed=false,timer=null,controlTimer=null,displayId=null,registering=null,receiver=null,epoch=null,video=null,surfaceSession=null,openedAt=0,lastProgressAt=0,lastDecoded=0,mediaBusy=false,statusBusy=false,receiptBusy=false,controlBusy=false,diagnosticAt=0,diagnosticReason='';
 const src='kiosk-surface';
 const request=async meta=>(await client.requestBinary(meta)).meta;
 const missingDisplay=e=>String(e?.message||'').includes('Display not registered by this paired viewer');
 const missingSession=e=>String(e?.message||'').includes('No matching active display session');
 const current=(r,ep)=>!closed&&r===receiver&&ep===epoch;
 function diagnostic(reason){const t=now();if(!displayId||reason===diagnosticReason&&t-diagnosticAt<10000)return;diagnosticReason=reason;diagnosticAt=t;void client.requestBinary({type:'sensor-diagnostic',kind:'display',sourceId:displayId,event:'transport-error',reason,observedAtMs:Date.now()}).catch(()=>{})}
 async function ensureDisplay(){if(displayId)return displayId;if(!registering)registering=(async()=>{const r=await client.register([{key:'display-main',kind:'display'}]);const id=r.sources?.find(x=>x.kind==='display'&&x.key==='display-main')?.sourceId;if(!id)throw Error('Display registration unavailable');displayId=id;return id})().finally(()=>{registering=null});return registering}
 function stop(){const r=receiver;receiver=null;epoch=null;video?.remove();video=null;surfaceSession=null;openedAt=0;lastProgressAt=0;lastDecoded=0;if(r)void r.close().catch(()=>{})}
 function invalidate(r,ep,reason){if(!current(r,ep))return;diagnostic(reason);stop();onStatus('Kiosk reconnecting: '+reason)}
 async function checkStatus(r,ep,display,session){if(statusBusy)return;statusBusy=true;try{const a=await request({type:'read-video-status',sourceId:src,displayId:display,epoch:ep});if(current(r,ep)&&(!a.signalingSessionBound||!a.surfaceAvailable||a.surfaceSession!==session))invalidate(r,ep,'Kiosk source session changed')}catch(e){if(!current(r,ep))return;if(missingSession(e))invalidate(r,ep,'Kiosk signaling session expired');else{if(missingDisplay(e))displayId=null;diagnostic('Kiosk status transport unavailable')}}finally{statusBusy=false}}
 async function sendReceipt(r,ep,display,session,actual){if(receiptBusy)return;receiptBusy=true;try{await request({type:'surface-render-receipt',sourceId:src,displayId:display,epoch:ep,surfaceSession:session,framesPresented:actual.framesPresented,framesDecoded:actual.framesDecoded,width:actual.width,height:actual.height,codec:actual.codec})}catch(e){if(current(r,ep)){if(missingSession(e))invalidate(r,ep,'Kiosk signaling session expired');else diagnostic('Kiosk receipt transport unavailable')}}finally{receiptBusy=false}}
 // Reload discovery is independent: the Kiosk renderer status is not a media
 // health signal and transient control failure must not dispose a working peer.
 async function control(){if(closed||controlBusy)return;controlBusy=true;try{void Promise.resolve(onControl()).catch(()=>{});const display=await ensureDisplay();let resumed=null;try{resumed=sessionStorage.getItem('hb-browser-reload-pending')}catch{}if(resumed){await request({type:'kiosk-reload-ack',sourceId:display,requestId:resumed,phase:'reconnected'});try{sessionStorage.removeItem('hb-browser-reload-pending')}catch{}}const c=await request({type:'kiosk-snapshot',sourceId:display});if(c.reload?.requestId){await beforeReload();await request({type:'kiosk-reload-ack',sourceId:display,requestId:c.reload.requestId,phase:'accepted'});try{sessionStorage.setItem('hb-browser-reload-pending',c.reload.requestId)}catch{};location.reload()}}catch(e){if(missingDisplay(e))displayId=null;diagnostic('Kiosk control transport unavailable')}finally{controlBusy=false;if(!closed)controlTimer=setTimeout(control,controlInterval)}}
 async function tick(){if(closed||mediaBusy)return;mediaBusy=true;try{
 if(!enabled()){stop();onStatus('Kiosk off');return}
 const display=await ensureDisplay();
 if(!receiver){const cap=await request({type:'read-video-capabilities',sourceId:src,displayId:display});if(!cap.surfaceAvailable&&!cap.webRtcVideo)throw Error('Original kiosk surface not ready');const ep=epoch=crypto.randomUUID();video=document.createElement('video');video.style.cssText='position:absolute;inset:0;width:100%;height:100%;object-fit:contain;object-position:center;background:#000';surface.replaceChildren(video);
 const r=await receive({sourceId:src,displayId:display,video,signal:async m=>{const type=m.type==='surface-read-offer'?'read-video-offer':'read-video-stop';const a=await request({type,sourceId:src,displayId:display,epoch:ep,sdp:m.sdp});if(type==='read-video-offer'){if(!a.surfaceSession)throw Error('Surface session receipt missing');surfaceSession=a.surfaceSession}return {...a,displayId:display,session:ep}}});
 if(closed||!enabled()||epoch!==ep){void r.close();return}receiver=r;openedAt=lastProgressAt=now();lastDecoded=0}
 const r=receiver,ep=epoch,session=surfaceSession;const actual=await r.status(),t=now();if(!current(r,ep))return;
 if(actual.framesDecoded>lastDecoded){lastDecoded=actual.framesDecoded;lastProgressAt=t}
 if(['failed','closed'].includes(actual.connection)||(!document.hidden&&t-openedAt>12000&&t-lastProgressAt>12000)){invalidate(r,ep,'Kiosk video stalled');return}
 void checkStatus(r,ep,display,session);if(actual.framesFresh&&actual.framesDecoded>0&&actual.framesPresented>0){void sendReceipt(r,ep,display,session,actual);onStatus('Kiosk stream presented')}else onStatus('Waiting for actual Kiosk frames')
 }catch(e){if(missingDisplay(e))displayId=null;if(!receiver){stop();onStatus('Kiosk stream unavailable; retrying')}diagnostic('Kiosk media transport unavailable')}
 finally{mediaBusy=false;if(!closed)timer=setTimeout(tick,interval)}}
 void control();void tick();return {close(){closed=true;clearTimeout(timer);clearTimeout(controlTimer);stop()}}
}
