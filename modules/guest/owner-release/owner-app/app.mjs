import {get} from '/store.mjs'
import {installShell,initialView,rememberView} from './pwa-shell.mjs'
import {mountIpad} from './ipad-mode.mjs'
installShell()

import {channel} from '/keys.mjs'

import {createClient} from './housebot-rpc.mjs'
import {attachCameraStream,attachSampledCamera,attachMeasuredRoom} from './housebot-media.mjs?v=2026.12.29.externalcamera1'
import {cameraSync} from './camera-sync.mjs?v=2026.12.28.240-handsfree2'
import {scopedConnection} from './housebot-connect.mjs'
import {mountKnowledge} from './knowledge-explorer.mjs?v=2026.12.28.kb1'
import {mountGuestOwnerSettings} from './guest-owner-settings.mjs?v=owner-invite-v1'

const $=id=>document.getElementById(id),node=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n}

let client,newClient,syncOptics,syncClient,view=initialView(),roomTick=null,roomBusy=false,projection=null,statsEvent='home.entered',days=7

const titles={room:['Room'],cameras:['Cameras'],world:['World'],stats:['Living Stats'],knowledge:['Knowledge'],hooks:['Hooks'],research:['Research'],settings:['Settings'],ipad:['iPad mode']}

const panel=(title,...children)=>{const p=node('section',null,'panel');p.append(node('h2',title),...children);return p}

const row=(a,b)=>{const p=node('div',null,'row');p.append(node('span',String(a??'Unknown')),node('span',String(b??'Unknown'),'muted'));return p}

const metric=(label,value)=>panel(label,node('div',String(value??'Unknown'),'metric'))

const grid=(...children)=>{const n=node('div',null,'grid');n.append(...children);return n}

const when=t=>Number.isFinite(Date.parse(t))?new Date(t).toLocaleString():'No verified time'

const point=p=>Array.isArray(p)&&p.length>=3&&p.every(Number.isFinite)

function roomPlot(r,existing=null){

 const canvas=existing||node('canvas');canvas.width=720;canvas.height=450;canvas.setAttribute('aria-label','Projected room geometry');const c=canvas.getContext('2d')

 const points=r.room?.points?.filter(point)||[];if(!points.length)return node('p','No calibrated geometry available.','muted')

 const xs=points.map(p=>p[0]),zs=points.map(p=>p[2]),loX=Math.min(...xs),loZ=Math.min(...zs),hiX=Math.max(...xs),hiZ=Math.max(...zs),scale=Math.min(640/Math.max(.001,hiX-loX),370/Math.max(.001,hiZ-loZ))

 const x=p=>360+(p[0]-(loX+hiX)/2)*scale,y=p=>225+(p[2]-(loZ+hiZ)/2)*scale

 c.fillStyle='#141414';c.fillRect(0,0,720,450);c.strokeStyle='#252525';for(let i=0;i<720;i+=30){c.beginPath();c.moveTo(i,0);c.lineTo(i,450);c.stroke()}for(let i=0;i<450;i+=30){c.beginPath();c.moveTo(0,i);c.lineTo(720,i);c.stroke()}

 c.fillStyle='#747474';for(const p of points)c.fillRect(x(p),y(p),2,2)

 c.strokeStyle='#bdbdbd';c.lineWidth=2;for(const wall of r.room?.walls||[]){if(!point(wall.a)||!point(wall.b))continue;c.beginPath();c.moveTo(x(wall.a),y(wall.a));c.lineTo(x(wall.b),y(wall.b));c.stroke()}

 c.font='14px system-ui';for(const camera of r.cameras||[]){if(!point(camera.position))continue;c.fillStyle='#e2e2e2';c.fillRect(x(camera.position)-4,y(camera.position)-4,8,8);c.fillText(camera.id,x(camera.position)+8,y(camera.position))}

 for(const p of r.trackedPositions||[]){if(!point(p.position)||p.confirmed!==true)continue;c.fillStyle='#ffffff';c.beginPath();c.arc(x(p.position),y(p.position),7,0,Math.PI*2);c.fill()}

 return canvas

}

// Persistent workspace panes, following Turtle Hares' mounted-page navigation.
const panes=new Map(Object.keys(titles).map(id=>[id,{root:$('pane-'+id),mounted:false,busy:false,media:[],notice:'',scroll:0}]))
const page=$('page')
let presented=null,queue=Promise.resolve()
function request(op,input){const pending=queue.then(()=>client.request(op,input));queue=pending.catch(()=>{});return pending}
function notice(id,message){const p=panes.get(id);p.notice=message;if(view===id)$('notice').textContent=message}
function release(p){for(const v of p.media)v.close();p.media=[]}
function cleanupMedia(){for(const p of panes.values())release(p)}
function saveScroll(id){if(!id)return;panes.get(id).scroll=page.scrollTop;try{localStorage.setItem('housebot:panel-scroll-v1',JSON.stringify(Object.fromEntries([...panes].map(([k,p])=>[k,p.scroll]))))}catch{}}
try{for(const [id,n] of Object.entries(JSON.parse(localStorage.getItem('housebot:panel-scroll-v1')||'{}')))if(panes.has(id)&&Number.isFinite(n))panes.get(id).scroll=n}catch{}

function renderRoom(root,r,mediaViews){
 const summary=node('div',null,'room-summary');summary.id='roomSummary'
 const map=node('section',null,'room-map'),plot=node('div');plot.id='roomPlot';plot.append(roomPlot(r));map.append(plot)
 const controls=node('div',null,'controls'),b=node('button','3D room'),toggle=node('button','Original'),m=node('p','Measured reconstruction','muted'),box=node('div',null,'splat-room');box.hidden=true;toggle.hidden=true;let handle=null,variant='hybrid',viewer=null;
 const overlay=document.createElementNS('http://www.w3.org/2000/svg','svg');overlay.classList.add('room-live-overlay');overlay.setAttribute('aria-label','Verified live positions projected into the calibrated room');box.append(overlay);
 const marker=(project)=>{overlay.replaceChildren();const w=box.clientWidth,h=box.clientHeight;if(!w||!h)return;overlay.setAttribute('viewBox','0 0 '+w+' '+h);for(const [items,tracked] of [[projection?.cameras||[],false],[projection?.trackedPositions||[],true]])for(const item of items){if(!point(item.position)||(tracked&&(item.confirmed!==true||!Number.isFinite(Date.parse(item.observedAt))||Date.now()-Date.parse(item.observedAt)>2500)))continue;const v=project(item.position);if(!v.visible)continue;const circle=document.createElementNS(overlay.namespaceURI,'circle');circle.setAttribute('cx',v.x);circle.setAttribute('cy',v.y);circle.setAttribute('r',tracked?'5':'3');circle.setAttribute('fill',tracked?'#fff':'#67a5ff');circle.setAttribute('stroke','#101010');overlay.append(circle)}}
 const show=()=>{handle?.close();viewer=null;box.replaceChildren(overlay);box.hidden=false;toggle.hidden=false;toggle.textContent=variant==='hybrid'?'Original':'Hybrid';b.textContent='Map';handle=attachMeasuredRoom(box,newClient(),x=>{m.textContent=x;if(x.includes('unavailable')&&!viewer){plot.hidden=false;box.hidden=true;b.textContent='3D room'}},{variant,onReady:v=>{viewer=v;plot.hidden=true;marker(v.project)},onFrame:({project})=>marker(project)});mediaViews.push(handle)}
 b.onclick=()=>{if(!box.hidden){handle?.close();viewer=null;box.hidden=true;plot.hidden=false;toggle.hidden=true;b.textContent='3D room'}else show()};toggle.onclick=()=>{variant=variant==='hybrid'?'original':'hybrid';show()};controls.append(b,toggle);map.append(summary,controls,m,box);root.append(map);map.refreshLive=()=>{if(viewer&&!root.hidden){marker(viewer.project);viewer.requestRender()}};if(r.roomAssetAvailable===true)show()
 updateRoomUI(r)
}
function updateRoomUI(r){
 const summary=$('roomSummary'),plot=$('roomPlot');if(!summary||!plot)return
 summary.replaceChildren(node('span','People: '+(r.occupancy?.confirmedPeople??'Unknown')),node('span','Cameras: '+(r.cameras?.length??0)),node('span',r.calibration?.state??'Unregistered'))
 const previous=plot.querySelector('canvas'),next=roomPlot(r,previous);if(next!==previous)plot.replaceChildren(next);plot.closest('.room-map')?.refreshLive?.()
}
async function refreshRoom(){
 if(view!=='room'||document.hidden||panes.get('room').busy||roomBusy||!projection)return;roomBusy=true
 try{const live=await request('room.live');projection={...projection,...live};updateRoomUI(projection);notice('room',live.available?'Live · '+new Date(live.at??Date.now()).toLocaleTimeString():'Room observations unavailable')}
 catch{notice('room','Update unavailable')}finally{roomBusy=false}
}
async function room(){return request('room')}

const statsInput=(kind,extra={})=>({kind,start:new Date(Date.now()-days*86400000).toISOString(),end:new Date().toISOString(),timezone:'America/New_York',...extra})

function showError(e,id=view){notice(id,'Housebot data unavailable. '+(e.message==='provider-offline'?'The local Housebot publisher is offline.':'Try refreshing.'))}

async function load(selected=view,refresh=false){

 const pane=panes.get(selected);if(!pane||pane.busy||pane.mounted&&!refresh)return;
 const root=pane.root;pane.busy=true;notice(selected,'Loading verified data')
 if(pane.mounted&&selected==='room'){try{projection=await room();updateRoomUI(projection);notice(selected,'Live')}catch(e){showError(e,selected)}finally{pane.busy=false}return}
 if(pane.mounted){release(pane);root.replaceChildren()}
 const mediaViews=pane.media

 try{

  if(selected==='room'){projection=await room();renderRoom(root,projection,mediaViews)}

  else if(selected==='cameras'){const r=await room();for(const c of new Map([...(r.cameras||[]),...(r.externalCameras||[])].map(c=>[c.id,c])).values()){const box=panel(c.displayName||c.id,node('p',c.status+' · '+when(c.observedAt),'muted'));const image=node('img',null,'camera');image.alt='Current private camera snapshot';const receipt=node('p','','muted');const b=node('button','Get current frame');b.onclick=async()=>{b.disabled=true;try{const v=await request('camera.snapshot',{camera:c.id});image.src='data:image/jpeg;base64,'+v.jpeg;image.hidden=false;b.textContent='Refresh frame';receipt.textContent='Frame receipt · '+when(v.observedAt)}catch(e){showError(e,'cameras')}finally{b.disabled=false}};image.hidden=true;if(c.streamType==='encoded-h264')box.append(node('p','Uncalibrated sensor · native encoded live video','muted'));if(c.streamType==='sampled-jpeg'){const label=node('p','Uncalibrated sensor · sampled live frames','muted');const live=node('button','Live video'),msg=node('p','','muted');let handle=null;live.onclick=()=>{if(handle){handle.close();handle=null;live.textContent='Live video';return}image.hidden=false;live.textContent='Stop live';handle=attachSampledCamera(image,newClient(),c.id,x=>msg.textContent=x,{rate:c.sampleTargetHz});mediaViews.push(handle)};box.append(label,live,msg)}else if(r.mediaAvailable===true){const v=node('video',null,'camera');v.hidden=true;const live=node('button','Live video'),msg=node('p','','muted');live.onclick=()=>{live.disabled=true;v.hidden=false;mediaViews.push(attachCameraStream(v,newClient(),c.id,x=>msg.textContent=x))};box.append(v,live,msg)}box.append(image,b,receipt);root.append(box)}}

  else if(selected==='world'){const r=await room();root.append(panel('Occupancy',row('Confirmed people',r.occupancy?.confirmedPeople),row('Method',r.occupancy?.method)),panel('Current tracks',...(r.trackedPositions||[]).map(t=>row(t.trackId??t.source,when(t.observedAt))),node('p','Only observations available in the canonical world projection appear here.','muted')),panel('Reflection',node('p',r.brain?.lastReflection?.text??'No reflection available.'),node('small',when(r.brain?.lastReflection?.observedAt))))}

  else if(selected==='knowledge'){const kb=mountKnowledge(root,newClient());mediaViews.push(kb);await kb.ready}
  else if(selected==='stats'){

    const taxonomy=(await request('stats',statsInput('taxonomy'))).taxonomy||[]

    const sel=node('select');for(const t of taxonomy){const o=node('option',t.label);o.value=t.type;sel.append(o)}sel.value=statsEvent;sel.onchange=()=>{statsEvent=sel.value;load('stats',true)}

    const ranges=node('select');for(const n of [7,30,365]){const o=node('option',n===7?'Week':n===30?'Month':'Year');o.value=n;ranges.append(o)}ranges.value=days;ranges.onchange=()=>{days=+ranges.value;load('stats',true)}

    const controls=node('div',null,'controls');controls.append(sel,ranges);root.append(controls)

    const res=await request('stats',statsInput('series',{event:statsEvent,bucket:days===365?'month':days===30?'week':'day'}));const bins=res.bins||[],total=bins.reduce((n,b)=>n+(b.confirmedCount||0),0),covered=bins.some(b=>b.coverageSampleCount>0);root.append(metric('Confirmed observations',covered?total:'Unmeasured'))

    const chart=node('div',null,'chart'),max=Math.max(1,...bins.map(b=>b.confirmedCount||0));for(const b of bins){const bin=node('div',null,'bin'),bar=node('div',null,'bar'+(b.coverageStatus==='unknown'?' unknown':''));bar.style.height=Math.max(3,(b.confirmedCount||0)/max*100)+'%';bin.title=(b.confirmedCount||0)+' confirmed; '+b.coverageStatus;bin.append(bar,node('span',b.label,'label'));chart.append(bin)}root.append(panel('Activity timeline',chart,node('p','No coverage is not evidence that nothing happened.','muted')))

    const events=await request('stats',statsInput('events',{event:statsEvent,limit:30}));root.append(panel('Observation record',...(events.events||events.records||[]).map(e=>row(e.status??e.eventType,when(e.observedAt??e.startAt))),node('small','Latest 30 recorded events')))

  }

  else if(selected==='hooks'){const h=await request('stats',statsInput('hooks'));root.append(panel('Subscriptions',...(h.subscriptions||[]).map(s=>row(s.eventType,s.enabled?'Enabled':'Disabled')),node('p','Current configured hooks; no event actions are sent by this view.','muted')),panel('Delivery',metric('Outbox records',h.outbox?.length),row('Dispatch mode',h.dispatchMode)))}

  else if(selected==='ipad'){mediaViews.push(mountIpad(root,{select}))}
  else if(selected==='settings'){for(const [id,label] of [['world','World'],['hooks','Hooks'],['research','Research'],['ipad','Enter iPad mode']]){const b=node('button',label,'settings-row');b.onclick=()=>select(id);root.append(b)}const guests=mountGuestOwnerSettings(root,{request});mediaViews.push(guests);await guests.ready}
  else if(selected==='research'){const r=await room(),a=await request('agent.catalog');root.append(panel('Perception evidence',row('Availability',r.available?'Available':'Unavailable'),row('Calibration',r.calibration?.state),row('Reflections',r.brain?.cycleCount)),panel('Shared agent capabilities',...(a.tools||[]).map(t=>row(typeof t==='string'?t:t.name,t.description??'Shared tool')),node('p','Shared Turtle Hares tools.','muted')))}

  pane.mounted=true;notice(selected,selected==='room'?'Live':'Updated '+new Date().toLocaleTimeString());if(view===selected&&pane.scroll>0)requestAnimationFrame(()=>{if(view===selected)page.scrollTop=pane.scroll})

 }catch(e){showError(e,selected);release(pane);root.replaceChildren();pane.mounted=false}finally{pane.busy=false}

}

function select(viewName){
 if(!panes.has(viewName)||presented===viewName)return;
 if(presented){saveScroll(presented);const old=panes.get(presented);old.root.hidden=true;if(presented==='ipad'){release(old);old.root.replaceChildren();old.mounted=false}}
 view=presented=viewName;const current=panes.get(view);current.root.hidden=false;rememberView(view);$('shell').dataset.currentView=view;$('openCameraSync').hidden=view!=='cameras';if(view!=='cameras'){syncOptics?.stop();syncClient?.close();syncClient=null}
 for(const b of document.querySelectorAll('[data-view]'))b.setAttribute('aria-current',b.dataset.view===view||b.dataset.view==='settings'&&['world','hooks','research','ipad'].includes(view)?'page':'false');$('title').textContent=titles[view][0];$('notice').textContent=current.notice;const selected=view;requestAnimationFrame(()=>{if(view!==selected)return;page.scrollTop=current.scroll;current.root.querySelector('.room-map')?.refreshLive?.()});if(!current.mounted)void load(selected)
}
let residentIntercom=null;
async function startResidentIntercom(){
 const probe=newClient();try{
  const cfg=await probe.request('intercom.owner.config',{});if(!cfg.available||!cfg.output?.destinationId||!cfg.output?.referenceSourceId)return;
  const [{mountResidentIntercom},{createIntercomPlaybackGraph}]=await Promise.all([import('./intercom/intercom-resident-console.candidate.mjs'),import('./intercom/intercom-playback-graph.mjs')]);
  if(!globalThis.LivekitClient)await new Promise((ok,no)=>{const script=document.createElement('script');script.src='./vendor/livekit-client.umd.js';script.onload=ok;script.onerror=no;document.head.append(script)});
  await residentIntercom?.close();
  residentIntercom=await mountResidentIntercom({root:$('views'),newClient,sdk:globalThis.LivekitClient,createPlaybackGraph:createIntercomPlaybackGraph,destinationId:cfg.output.destinationId,referenceSourceId:cfg.output.referenceSourceId});
 }catch{}finally{probe.close()}
}
let booting=false;async function boot(scannedGrant=null){if(booting)return;booting=true;
 try{
 const grant=scannedGrant??new URLSearchParams(location.hash.slice(1)).get('pair')
 let credentials=null
 const self=await get('device')
 if(self?.paired&&self.token&&self.desk){
  const keys=await channel(self,self.desk,'phone',self.code),ticket=async()=>{const r=await fetch('/v1/socket-ticket',{method:'POST',headers:{'content-type':'application/json','x-th-key':self.token},body:JSON.stringify({device:self.code}),cache:'no-store',credentials:'omit'});if(!r.ok)throw Error('Pairing unavailable');return r.json()}
  try{await ticket();credentials={keys,ticket}}catch{}
 }
 if(!credentials)credentials=await scopedConnection(grant)
 if(!credentials)throw Error('Scan Station pairing QR')
 if(grant)history.replaceState(null,'',location.pathname)
 newClient=(primary=false)=>createClient({...credentials,url:location.origin.replace(/^http/,'ws')+'/realtime/v1?lane=housebot',onState:s=>{if(primary)$('state').textContent=s==='connected'?'Online':'Offline'}})
 client=newClient(true);await client.connect()
 syncOptics=cameraSync({keys:()=>credentials.keys,send:async box=>{syncClient??=newClient();const v=await syncClient.request('camera.sync',{box});if(v.result)syncOptics.receive(v.result)}})
 document.getElementById('opticalClock')?.addEventListener('close',()=>{const current=syncClient;syncClient=null;setTimeout(()=>current?.close(),800)})
 $('gate').hidden=true;$('views').hidden=false;presented=null;select(view)
 clearInterval(roomTick);roomTick=setInterval(refreshRoom,1200);void startResidentIntercom()
 }catch(e){$('gate').hidden=false;$('views').hidden=true;$('state').textContent='Not paired';if(scannedGrant||location.hash.includes('pair='))$('pairStatus').textContent=e.message+'. Request a new QR from Station Settings.'}finally{booting=false}
}
for(const b of document.querySelectorAll('[data-view]'))b.onclick=()=>select(b.dataset.view)

let scanGeneration=0,scanStream=null,decoderPromise=null
function stopPairScan(){++scanGeneration;scanStream?.getTracks().forEach(t=>t.stop());scanStream=null;const v=$('pairFinder');v.pause();v.srcObject=null;$('pairReader').hidden=true;$('scanPair').disabled=false}
function qrDecoder(){if(globalThis.jsQR)return Promise.resolve(globalThis.jsQR);return decoderPromise??=new Promise((resolve,reject)=>{const script=document.createElement('script');script.src='/jsQR.js';script.onload=()=>typeof globalThis.jsQR==='function'?resolve(globalThis.jsQR):reject(Error('QR reader unavailable'));script.onerror=()=>{decoderPromise=null;reject(Error('QR reader unavailable'))};document.head.append(script)})}
function invitation(raw){try{const u=new URL(raw);if(u.origin!==location.origin||u.pathname!=='/housebot/'||u.search||u.username||u.password)return null;const match=/^#pair=([A-Za-z0-9_-]{43})$/.exec(u.hash);return match?.[1]??null}catch{return null}}
async function scanPair(){
 stopPairScan();const generation=scanGeneration,status=$('pairStatus'),video=$('pairFinder');$('scanPair').disabled=true;$('pairReader').hidden=false;status.textContent='Aim the rear camera at the pairing QR on Station.'
 try{
 const stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'},width:{ideal:1280},height:{ideal:720}},audio:false});if(generation!==scanGeneration){stream.getTracks().forEach(t=>t.stop());return}
 scanStream=stream;video.srcObject=stream;video.muted=true;video.playsInline=true;await video.play();const decode=await qrDecoder(),canvas=document.createElement('canvas'),ctx=canvas.getContext('2d',{willReadFrequently:true})
 while(generation===scanGeneration){await new Promise(r=>setTimeout(r,125));if(generation!==scanGeneration||video.readyState<2||!video.videoWidth)continue;const scale=Math.min(1,900/Math.max(video.videoWidth,video.videoHeight));canvas.width=Math.round(video.videoWidth*scale);canvas.height=Math.round(video.videoHeight*scale);ctx.drawImage(video,0,0,canvas.width,canvas.height);const raw=decode(ctx.getImageData(0,0,canvas.width,canvas.height).data,canvas.width,canvas.height,{inversionAttempts:'attemptBoth'})?.data;if(!raw)continue;const grant=invitation(raw);if(!grant){status.textContent='That is not a Housebot pairing QR. Scan the QR from Station Settings.';continue}stopPairScan();status.textContent='Pairing this app…';client?.close();await boot(grant);return}
 }catch(e){if(generation===scanGeneration){stopPairScan();status.textContent=e.name==='NotAllowedError'?'Allow camera access, then tap Scan pairing QR again.':e.message||'Could not start camera.'}}
}
$('scanPair').onclick=scanPair;$('scanClose').onclick=()=>{stopPairScan();$('pairStatus').textContent=''};window.addEventListener('pagehide',stopPairScan);document.addEventListener('visibilitychange',()=>{if(document.hidden)stopPairScan()})
$('refresh').onclick=()=>load(view,true);$('retry').onclick=()=>{client?.close();boot()};boot();window.addEventListener('hashchange',()=>{if(location.hash.includes('pair=')){client?.close();boot()}});window.addEventListener('pagehide',e=>{saveScroll(presented);if(e.persisted)return;syncOptics?.stop();syncClient?.close();cleanupMedia();void residentIntercom?.close();client?.close()});document.addEventListener('visibilitychange',()=>{if(document.hidden)saveScroll(presented);else if(!$('views').hidden){panes.get(view).root.querySelector('.room-map')?.refreshLive?.();if(view==='room')void refreshRoom()}})





