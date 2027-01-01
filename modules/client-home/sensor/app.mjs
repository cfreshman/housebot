import {mountNames} from './device-names.mjs'
let closeNames=null,sensorSettings=null
import {displayPair,stopDisplayPair} from './display-pair.mjs';
import {installPwaUpdates} from './pwa-update.mjs';import {scopedConnection} from './connect.mjs?v=2';
import {createClient} from '/housebot/housebot-rpc.mjs';
import {mountIpad} from './sensors.mjs?v=31';
import {createSensorAppSettings} from './sensor-app-settings.mjs';
import {mountHybridKiosk} from './hybrid-kiosk-mirror.mjs?v=29';import {createDirectKioskClient} from './direct-kiosk-client.mjs';import {createSensorClient} from './sensor-client.mjs';
const $=id=>document.getElementById(id);const overlay=document.getElementById("overlayTap");function setOverlay(on){document.body.dataset.overlay=on?"on":"off";overlay.setAttribute("aria-label",on?"Hide sensor controls":"Show sensor controls")}overlay.onclick=()=>setOverlay(document.body.dataset.overlay!=="on");document.addEventListener("keydown",e=>{if(e.key==="Escape"&&document.body.dataset.settings!=="on")setOverlay(false)});const kiosk=document.getElementById("kioskToggle");try{document.body.dataset.kiosk=localStorage.getItem('hb-sensor-kiosk')==='off'?'off':'on'}catch{};function updateKiosk(){const on=document.body.dataset.kiosk==='on';kiosk.textContent=on?'Kiosk on':'Kiosk off';kiosk.setAttribute('aria-pressed',String(on))}kiosk.onclick=()=>{if(sensorSettings){void sensorSettings.local({kiosk:document.body.dataset.kiosk!=='on'});return}document.body.dataset.kiosk=document.body.dataset.kiosk==='on'?'off':'on';try{localStorage.setItem('hb-sensor-kiosk',document.body.dataset.kiosk)}catch{};updateKiosk()};updateKiosk();const toggle=document.getElementById("settingsToggle");toggle.onclick=()=>{const active=document.body.dataset.settings!=='on';document.body.dataset.settings=active?'on':'off';toggle.textContent=active?'Exit settings':'Settings';toggle.setAttribute('aria-expanded',String(active));if(!active)setOverlay(false)};let client=null,mounted=null,sharedSensor=null,mirror=null,booting=false,scanEpoch=0,scanStream=null,decoderPromise=null,queue=Promise.resolve();
// Hide only the unobstructed kiosk cursor, never settings or sensor controls.
let cursorTimer=null;function cursorEligible(){return document.body.dataset.kiosk==='on'&&document.body.dataset.settings!=='on'&&document.body.dataset.overlay!=='on'&&!$('sensor').hidden}function resetKioskCursor(){clearTimeout(cursorTimer);document.body.removeAttribute('data-kiosk-cursor');if(cursorEligible())cursorTimer=setTimeout(()=>{if(cursorEligible())document.body.dataset.kioskCursor='hidden'},2000)}document.addEventListener('pointermove',e=>{if(e.pointerType==='mouse'||e.pointerType==='pen')resetKioskCursor()},{passive:true});const kioskCursorObserver=new MutationObserver(resetKioskCursor);kioskCursorObserver.observe(document.body,{attributes:true,attributeFilter:['data-kiosk','data-settings','data-overlay']});kioskCursorObserver.observe($('sensor'),{attributes:true,attributeFilter:['hidden']});resetKioskCursor();
installPwaUpdates({release:'30',workerUrl:'/housebot/sensor/worker.js',scope:'/housebot/sensor/',beforeReload:()=>mounted?.saveResume?.()});
function request(op,input={}){const p=queue.then(()=>{if(!client)throw Error('Receiver unavailable');return client.request(op,input)});queue=p.catch(()=>{});return p}
function disconnect(){closeNames?.();closeNames=null;sensorSettings?.close();sensorSettings=null;mirror?.close();mirror=null;mounted?.close();mounted=null;sharedSensor?.close();sharedSensor=null;$('sensor').replaceChildren();client?.close();client=null}
async function boot(grant=null){if(booting)return;booting=true;stopDisplayPair();disconnect();$('connection').textContent='Connecting';$('gate').hidden=true;$('sensor').hidden=true;try{const credentials=await scopedConnection(grant);if(!credentials)throw Error('Scan Station pairing QR');client=createClient({...credentials,url:location.origin.replace(/^http/,'ws')+'/realtime/v1?lane=housebot',onState:s=>$('connection').textContent=s==='connected'?'Paired receiver':'Disconnected'});await client.connect();$('sensor').hidden=false;$('connection').textContent='Paired receiver';sharedSensor=createSensorClient({...credentials,onState:s=>{document.documentElement.dataset.sensorConnection=s}});sensorSettings=createSensorAppSettings({request,applyKiosk:on=>{document.body.dataset.kiosk=on?'on':'off';updateKiosk()}});mounted=mountIpad($('sensor'),{select:()=>void boot(),request,makeSensorClient:()=>sharedSensor,keepClient:true,appSettings:sensorSettings});closeNames=mountNames($('sensor'),request);const surface=document.getElementById('sensor').querySelector('.console-display');const current=sharedSensor;const reader=createDirectKioskClient({signal:async meta=>(await current.requestBinary(meta)).meta});
 mirror=mountHybridKiosk(surface,{client:current,directReader:reader,micOff:()=>mounted?.micOff()===true,enabled:()=>document.body.dataset.kiosk==='on',beforeReload:()=>mounted?.saveResume?.(),onControl:()=>sensorSettings?.refresh(),onStatus:s=>{kiosk.title=s}});}catch(e){$('connection').textContent='Not connected';$('gate').hidden=false;$('pairStatus').textContent=grant?'Pairing failed. Request a fresh QR from Station.':e.message==='Scan Station pairing QR'?'':'Receiver unavailable. Your previous connection is saved.';void displayPair(()=>boot())}finally{booting=false}}
function invitation(raw){try{const u=new URL(raw);if(u.origin!==location.origin||!['/housebot/','/housebot/ipad/','/housebot/sensor/'].includes(u.pathname)||u.search||u.username||u.password)return null;return /^#pair=([A-Za-z0-9_-]{43})$/.exec(u.hash)?.[1]??null}catch{return null}}
function releaseCamera(){
 ++scanEpoch;
 const v=$('finder');v.pause();v.srcObject=null;
 scanStream?.getTracks().forEach(t=>t.stop());scanStream=null;
}
function stopScan(){
 const shown=!$('reader').hidden;releaseCamera();
 $('reader').hidden=true;$('pairStart').hidden=false;$('scan').disabled=false;
 $('scanCamera').replaceChildren();$('scanDevices').hidden=true;
 if(shown&&!$('gate').hidden&&!document.hidden){$('scan').focus({preventScroll:true});void displayPair(()=>boot())}
}
function qrDecoder(){if(globalThis.jsQR)return Promise.resolve(globalThis.jsQR);return decoderPromise??=new Promise((resolve,reject)=>{const script=document.createElement('script');script.src='/jsQR.js';script.onload=()=>typeof globalThis.jsQR==='function'?resolve(globalThis.jsQR):reject(Error('QR reader unavailable'));script.onerror=()=>{decoderPromise=null;reject(Error('QR reader unavailable'))};document.head.append(script)})}
async function scan(deviceId=''){
 stopDisplayPair();
 releaseCamera();
 const epoch=scanEpoch,live=()=>epoch===scanEpoch&&!document.hidden;
 const status=$('scanStatus'),v=$('finder'),picker=$('scanCamera');
 $('pairStart').hidden=true;$('reader').hidden=false;$('tryScan').hidden=true;
 $('cancel').focus({preventScroll:true});picker.disabled=true;
 status.textContent='Allow camera access to scan the code.';
 try{
  if(!navigator.mediaDevices?.getUserMedia)throw Error('no-camera');
  const video=deviceId?{deviceId:{exact:deviceId}}:{facingMode:{ideal:'environment'}};
  const stream=await navigator.mediaDevices.getUserMedia({video,audio:false});
  if(!live()){stream.getTracks().forEach(t=>t.stop());return}
  scanStream=stream;v.muted=true;v.srcObject=stream;
  const track=stream.getVideoTracks()[0];
  track.addEventListener('ended',()=>{if(live())fail('Camera disconnected. Select a camera or try again.')},{once:true});
  void navigator.mediaDevices.enumerateDevices().then(devices=>{
   if(!live())return;
   const cameras=devices.filter(d=>d.kind==='videoinput'&&d.deviceId);
   picker.replaceChildren(...cameras.map((d,i)=>new Option(d.label||'Camera '+(i+1),d.deviceId)));
   picker.value=track.getSettings().deviceId||deviceId||cameras[0]?.deviceId||'';
   picker.disabled=cameras.length<2;$('scanDevices').hidden=cameras.length<1
  }).catch(()=>{});
  await v.play();if(!live())return;
  const decode=await qrDecoder();if(!live())return;
  const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d',{willReadFrequently:true});
  status.textContent='Hold your phone’s QR code inside the corners.';
  while(live()){
   await new Promise(r=>setTimeout(r,125));
   if(!live()||v.readyState<2||!v.videoWidth||!v.videoHeight)continue;
   const scale=Math.min(1,960/Math.max(v.videoWidth,v.videoHeight));
   const w=Math.round(v.videoWidth*scale),h=Math.round(v.videoHeight*scale);
   if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}
   ctx.drawImage(v,0,0,w,h);
   const raw=decode(ctx.getImageData(0,0,w,h).data,w,h,{inversionAttempts:'attemptBoth'})?.data;
   if(!raw)continue;
   const grant=invitation(raw);
   if(!grant){status.textContent='Use a fresh Housebot pairing QR from Station Settings.';continue}
   stopScan();stopDisplayPair();$('pairStatus').textContent='Pairing this sensor…';await boot(grant);return
  }
 }catch(e){
  if(!live())return;
  fail(e.name==='NotAllowedError'?'Allow camera access in the browser and system settings, then try again.':
    e.name==='NotReadableError'?'Camera busy. Close other camera apps or choose another camera.':
    e.name==='NotFoundError'||e.message==='no-camera'?'No camera found. Connect one or use the pairing link.':
    e.message==='QR reader unavailable'?'Could not load the QR reader. Check the connection and try again.':'Camera unavailable. Try again or choose another camera.')
 }
 function fail(text){
  releaseCamera();status.textContent=text;$('tryScan').hidden=false;picker.disabled=picker.options.length<2
 }
}
$('scanCamera').onchange=e=>void scan(e.currentTarget.value);
$('tryScan').onclick=()=>void scan($('scanCamera').value);
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('reader').hidden)stopScan()});
$('replaceQR').onclick=()=>void displayPair(()=>boot());
window.addEventListener('pageshow',e=>{if(e.persisted&&!$('gate').hidden)void displayPair(()=>boot())});
$('pairPaste').onclick=()=>{const raw=$('pairLink').value.trim();const grant=invitation(raw);$('pairLink').value='';if(grant)void boot(grant);else $('pairStatus').textContent='Paste the complete Station pairing URL.'};$('scan').onclick=()=>void scan();$('cancel').onclick=stopScan;$('retry').onclick=()=>void boot();window.addEventListener('pagehide',()=>{stopScan();stopDisplayPair();disconnect()});document.addEventListener('visibilitychange',()=>{if(document.hidden&&!$('reader').hidden)stopScan();else if(!document.hidden&&!$('gate').hidden&&$('sensorQR').hidden&&$('replaceQR').hidden)void displayPair(()=>boot())});void boot();

















