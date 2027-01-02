import {installSensorApproval} from './sensor-approval.mjs';
import {createRoomCameraView} from './shared-room-camera.mjs';
import {createOwnerRoomReader} from './owner-room-reader.mjs';
import {mountHistory} from './history-view.mjs';
import {get} from '/store.mjs'
import {installShell,initialView,rememberView} from './pwa-shell.mjs?v=2026.12.30.history1'
import {mountIpad} from './ipad-mode.mjs'
installShell()

import {channel} from '/keys.mjs'

import {createClient} from './housebot-rpc.mjs'
import {cameraSync} from './camera-sync.mjs?v=2026.12.28.240-handsfree2'
import {scopedConnection} from './housebot-connect.mjs'
import {mountKnowledge} from './knowledge-explorer.mjs?v=2026.12.28.kb1'
import {mountGuestOwnerSettings} from './guest-owner-settings.mjs?v=owner3'
import {mountIntercomAudioSettings} from './intercom/intercom-owner-audio-settings.mjs'

const $=id=>document.getElementById(id),node=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n}

let launchCapture,captureOpen=false;
let approvals;let client,newClient,syncOptics,syncClient,view=initialView(),roomTick=null,roomBusy=false,projection=null,statsEvent='home.entered',days=7

const titles={room:['Room'],cameras:['Cameras'],world:['World'],stats:['Living Stats'],knowledge:['Knowledge'],history:['History'],hooks:['Hooks'],research:['Research'],settings:['Settings'],ipad:['iPad mode']}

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

 c.font='14px system-ui';for(const camera of r.cameras||[]){if(!point(camera.position)||!(camera.geometryStatus?.validForWorldGeometry===true||camera.motion?.registrationValidity?.validForWorldGeometry===true))continue;c.fillStyle='#e2e2e2';c.fillRect(x(camera.position)-4,y(camera.position)-4,8,8);c.fillText(camera.displayName&&!/^browser-/.test(camera.displayName)?camera.displayName:camera.id==='living'?'Living':camera.id==='kitchen'?'Kitchen':'Camera',x(camera.position)+8,y(camera.position))}

 for(const p of r.trackedPositions||[]){if(!point(p.position)||p.confirmed!==true||!Number.isFinite(Date.parse(p.observedAt))||Date.now()-Date.parse(p.observedAt)>2500)continue;c.fillStyle='#ffffff';c.beginPath();c.arc(x(p.position),y(p.position),7,0,Math.PI*2);c.fill()}

 return canvas

}

// Persistent workspace panes, following Turtle Hares' mounted-page navigation.
const panes=new Map(Object.keys(titles).map(id=>[id,{root:$('pane-'+id),mounted:false,busy:false,media:[],notice:'',scroll:0}]))
const page=$('page')
let presented=null,queue=Promise.resolve()
function request(op,input){const bound=client;const pending=queue.then(()=>{if(bound!==client)throw Error('Connection replaced');return bound.request(op,input)});queue=pending.catch(()=>{});return pending}
function notice(id,message){const p=panes.get(id);p.notice=message;if(view===id)$('notice').textContent=message}
function release(p){for(const v of p.media)v.close();p.media=[]}
function cleanupMedia(){closeSharedOwner();for(const p of panes.values())release(p)}
function saveScroll(id){if(!id)return;panes.get(id).scroll=page.scrollTop;try{localStorage.setItem('housebot:panel-scroll-v1',JSON.stringify(Object.fromEntries([...panes].map(([k,p])=>[k,p.scroll]))))}catch{}}
try{for(const [id,n] of Object.entries(JSON.parse(localStorage.getItem('housebot:panel-scroll-v1')||'{}')))if(panes.has(id)&&Number.isFinite(n))panes.get(id).scroll=n}catch{}

let sharedOwnerView=null,sharedOwnerReader=null,sharedLoading=null,sharedOwnerGeneration=0,sharedOwnerCurrentView=null,sharedOwnerLastInventory=0;
function closeSharedOwner(){sharedOwnerGeneration++;sharedOwnerCurrentView=null;sharedOwnerView?.close();sharedOwnerView=null;sharedOwnerReader?.close();sharedOwnerReader=null;sharedLoading=null;for(const id of ['room','cameras'])panes.get(id).mounted=false}
async function sharedOwner(selected){
 if(!sharedOwnerView){if(!sharedLoading){const generation=sharedOwnerGeneration;const pending=(async()=>{const reader=await createOwnerRoomReader({newClient});if(generation!==sharedOwnerGeneration){reader.close();return null}sharedOwnerReader=reader;sharedOwnerView=createRoomCameraView({...reader,readDenied:()=>{reader.readDenied();closeSharedOwner()}});return sharedOwnerView})();sharedLoading=pending;void pending.finally(()=>{if(sharedLoading===pending)sharedLoading=null}).catch(()=>{})}await sharedLoading}
 if(view===selected&&sharedOwnerView){const root=panes.get(selected).root;if(sharedOwnerView.host.parentNode!==root)root.replaceChildren(sharedOwnerView.host);if(sharedOwnerCurrentView!==selected){sharedOwnerCurrentView=selected;sharedOwnerView.setView(selected)}sharedOwnerView.tick()}
}
async function refreshRoom(){if(!['room','cameras'].includes(view)||document.hidden||roomBusy)return;const token={};roomBusy=token;const selected=view;try{if(sharedOwnerReader&&Date.now()-sharedOwnerLastInventory>=5000){sharedOwnerLastInventory=Date.now();const reader=sharedOwnerReader,changed=await reader.inventoryChanged();if(roomBusy!==token||reader!==sharedOwnerReader)return;if(changed)closeSharedOwner()}if(roomBusy!==token)return;await sharedOwner(selected);if(roomBusy===token)notice(selected,'')}catch(e){if(roomBusy===token)showError(e,selected)}finally{if(roomBusy===token)roomBusy=false}}
async function room(){return request('room')}

const statsInput=(kind,extra={})=>({kind,start:new Date(Date.now()-days*86400000).toISOString(),end:new Date().toISOString(),timezone:'America/New_York',...extra})

function showError(e,id=view){notice(id,'Housebot data unavailable. '+(e.message==='provider-offline'?'The local Housebot publisher is offline.':'Try refreshing.'))}

async function load(selected=view,refresh=false){

 const pane=panes.get(selected);if(!pane||pane.busy||pane.mounted&&!refresh)return;
 const root=pane.root;pane.busy=true;notice(selected,['room','cameras'].includes(selected)?'':'Loading')
 if(pane.mounted&&['room','cameras'].includes(selected)){try{await sharedOwner(selected);notice(selected,'')}catch(e){showError(e,selected)}finally{pane.busy=false}return}
 if(pane.mounted){release(pane);root.replaceChildren()}
 const mediaViews=pane.media

 try{

  if(['room','cameras'].includes(selected)){await sharedOwner(selected)}

  else if(selected==='world'){const r=await room();root.append(panel('Occupancy',row('Confirmed people',r.occupancy?.confirmedPeople),row('Method',r.occupancy?.method)),panel('Current tracks',...(r.trackedPositions||[]).map(t=>row(t.trackId??t.source,when(t.observedAt))),node('p','Only observations available in the canonical world projection appear here.','muted')),panel('Reflection',node('p',r.brain?.lastReflection?.text??'No reflection available.'),node('small',when(r.brain?.lastReflection?.observedAt))))}

  else if(selected==='history'){const h=mountHistory(root,{request,newClient});mediaViews.push(h);await h.ready}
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
  else if(selected==='settings'){const tools=node('section',null,'owner-settings-tools');tools.append(node('h2','Diagnostics'));for(const [id,label,icon] of [['stats','Activity statistics','chart-polar'],['knowledge','Knowledge explorer','magnifying-glass'],['world','World','cube'],['hooks','Hooks','link'],['research','Research','magnifying-glass'],['ipad','iPad mode','desktop']]){const b=node('button',null,'settings-row'),svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),use=document.createElementNS(svg.namespaceURI,'use');use.setAttribute('href','/icons.svg#'+icon);svg.setAttribute('aria-hidden','true');svg.append(use);b.append(svg,node('span',label));b.onclick=()=>select(id);tools.append(b)}const capture=node('button','Room capture','settings-row');capture.onclick=()=>launchCapture?.();tools.append(capture);const sync=node('button','Camera sync','settings-row');sync.onclick=()=>$('openCameraSync').click();tools.append(sync);const guestClient=newClient();let guestQueue=Promise.resolve();const guestRequest=(op,input)=>{const pending=guestQueue.then(()=>guestClient.request(op,input));guestQueue=pending.catch(()=>{});return pending};const guests=mountGuestOwnerSettings(root,{request:guestRequest});mediaViews.push({close(){guestClient.close()}});const audio=mountIntercomAudioSettings(root,{request});root.append(tools);
 const deviceSection=node('section',null,'owner-settings-tools'),pair=node('button','Pair sensor','settings-row')
 pair.type='button';pair.id='pairSensor';pair.onclick=()=>void approvals.scan()
 pair.textContent='Scan pairing QR';const showPair=node('button','Show pairing QR','settings-row');showPair.type='button';showPair.onclick=()=>approvals.showQR();deviceSection.append(pair,showPair);root.prepend(deviceSection);
 const attached=node('div');deviceSection.append(attached)
 let reading=false,disposed=false,signature=''
 const refreshNames=async()=>{
  if(reading||disposed||document.hidden||view!=='settings')return
  reading=true
  try{
   const {hosts}=await request('sensor.names.inventory',{})
   if(disposed||!Array.isArray(hosts)||JSON.stringify(hosts)===signature)return
   signature=JSON.stringify(hosts)
   const next=document.createDocumentFragment()
   for(const h of hosts){
    const entry=node('details'),heading=node('summary',h.label)
    heading.style.cssText='padding:12px 0;cursor:pointer;overflow-wrap:anywhere;font-size:14px'
    entry.style.cssText='border-top:1px solid #323232;padding:0 2px 3px'
    entry.dataset.host=h.id
    entry.open=!![...attached.children].find(o=>o.dataset.host===h.id&&o.open)
    entry.append(heading)
    for(const item of h.endpoints){
     const kind=item.kind[0].toUpperCase()+item.kind.slice(1)
     const row=node('div',kind+' · '+(item.label||item.id.slice(-5)))
     row.style.cssText='font-size:13px;color:#ccc;margin:4px 0 10px 16px;overflow-wrap:anywhere'
     entry.append(row)
    }
    next.append(entry)
   }
   attached.replaceChildren(next)
  }catch{}finally{reading=false}
 }
 const namesTimer=setInterval(refreshNames,7000)
 mediaViews.push({close(){disposed=true;clearInterval(namesTimer)}})
 void refreshNames()
 mediaViews.push(audio,guests);await Promise.all([audio.ready,guests.ready])}
  else if(selected==='research'){const r=await room(),a=await request('agent.catalog');root.append(panel('Perception evidence',row('Availability',r.available?'Available':'Unavailable'),row('Calibration',r.calibration?.state),row('Reflections',r.brain?.cycleCount)),panel('Shared agent capabilities',...(a.tools||[]).map(t=>row(typeof t==='string'?t:t.name,t.description??'Shared tool')),node('p','Shared Turtle Hares tools.','muted')))}

  pane.mounted=true;notice(selected,['room','cameras'].includes(selected)?'':'Updated '+new Date().toLocaleTimeString());if(view===selected&&pane.scroll>0)requestAnimationFrame(()=>{if(view===selected)page.scrollTop=pane.scroll})

 }catch(e){showError(e,selected);release(pane);root.replaceChildren();pane.mounted=false}finally{pane.busy=false}

}

function select(viewName){
 if(!panes.has(viewName)||presented===viewName)return;
 if(presented){if(['room','cameras'].includes(presented)&&!['room','cameras'].includes(viewName))(sharedOwnerView?.pause(),sharedOwnerCurrentView=null);saveScroll(presented);const old=panes.get(presented);old.root.hidden=true;if(['history','room','cameras'].includes(presented))for(const m of old.media)m.hide?.();if(presented==='ipad'){release(old);old.root.replaceChildren();old.mounted=false}}
 view=presented=viewName;const current=panes.get(view);current.root.hidden=false;rememberView(view);$('shell').dataset.currentView=view;$('openCameraSync').hidden=true;$('roomCaptureLaunch').hidden=view!=='room';$('refresh').hidden=['room','cameras'].includes(view);if(view!=='settings'){syncOptics?.stop();syncClient?.close();syncClient=null}
 for(const b of document.querySelectorAll('[data-view]'))b.setAttribute('aria-current',b.dataset.view===view||b.dataset.view==='settings'&&['world','hooks','research','ipad','stats','knowledge'].includes(view)?'page':'false');$('title').textContent=titles[view][0];$('notice').textContent=current.notice;const selected=view;requestAnimationFrame(()=>{if(view!==selected)return;page.scrollTop=current.scroll;if(['room','cameras'].includes(selected))void sharedOwner(selected)});if(!current.mounted)void load(selected);else if(['room','cameras'].includes(view))void sharedOwner(selected);else if(view==='history')for(const m of current.media)m.show?.()
}
let residentIntercom=null;
async function startResidentIntercom(){
 const probe=newClient();try{
  const cfg=await probe.request('intercom.owner.config',{});if(!cfg.available||!cfg.output?.destinationId||!cfg.output?.referenceSourceId)return;
  const [{mountResidentIntercom},{createIntercomPlaybackGraph}]=await Promise.all([import('./intercom/intercom-resident-console.candidate.mjs'),import('./intercom/intercom-playback-graph.mjs')]);
  if(!globalThis.LivekitClient)await new Promise((ok,no)=>{const script=document.createElement('script');script.src='./vendor/livekit-client.umd.js';script.onload=ok;script.onerror=no;document.head.append(script)});
  await residentIntercom?.close();
  residentIntercom=await mountResidentIntercom({root:$('views'),newClient,sdk:globalThis.LivekitClient,createPlaybackGraph:createIntercomPlaybackGraph,destinationId:cfg.output.destinationId,referenceSourceId:cfg.output.referenceSourceId,controlOnly:cfg.output.controlOnly===true});
 }catch{}finally{probe.close()}
}
let booting=false,ownerRetryTimer=null,ownerRetryDelay=2500,ownerReconnect=false;
function clearOwnerRetry(){clearTimeout(ownerRetryTimer);ownerRetryTimer=null}
function scheduleOwnerRetry(){clearOwnerRetry();if(!ownerReconnect||document.hidden)return;ownerRetryTimer=setTimeout(()=>{ownerRetryTimer=null;if(ownerReconnect&&!document.hidden){client?.close();void boot(null,true)}},ownerRetryDelay);ownerRetryDelay=Math.min(10000,Math.round(ownerRetryDelay*1.4))}
function pairingGate(offline,message=''){const gate=$('gate'),title=gate.querySelector('h1'),instructions=gate.querySelector('p');gate.hidden=false;$('views').hidden=true;if(title)title.textContent=offline?'Housebot offline':'Pair Housebot';if(instructions)instructions.hidden=offline;$('scanPair').hidden=offline;$('state').textContent=offline?'Offline':'Not paired';$('state').dataset.status='offline';$('pairStatus').textContent=message;}
async function boot(scannedGrant=null,resumeOnly=false){if(booting)return;booting=true;clearOwnerRetry();let storedState='unknown';
 try{
 const grant=resumeOnly?null:scannedGrant??new URLSearchParams(location.hash.slice(1)).get('pair')
 let credentials=null
 const self=await get('device'),scopedSaved=await get('housebotDevice');const legacySaved=!!(self?.paired&&self.token&&self.desk),hasScoped=!!(scopedSaved?.privateKey&&scopedSaved.viewerId&&scopedSaved.credential&&scopedSaved.desk);storedState=legacySaved||hasScoped?'saved':'absent';
 if(self?.paired&&self.token&&self.desk){
  const keys=await channel(self,self.desk,'phone',self.code),ticket=async()=>{const r=await fetch('/v1/socket-ticket',{method:'POST',headers:{'content-type':'application/json','x-th-key':self.token},body:JSON.stringify({device:self.code}),cache:'no-store',credentials:'omit'});if(!r.ok)throw Error('Pairing unavailable');return r.json()}
  try{await ticket();credentials={keys,ticket}}catch{}
 }
 if(!credentials)credentials=await scopedConnection(grant)
 if(!credentials)throw Error('Scan Station pairing QR');storedState='saved'
 if(grant)history.replaceState(null,'',location.pathname)
 newClient=(primary=false)=>createClient({...credentials,url:location.origin.replace(/^http/,'ws')+'/realtime/v1?lane=housebot',onState:s=>{if(primary){$('state').textContent=s==='connected'?'Online':'Offline';$('state').dataset.status=s==='connected'?'online':'offline'}}})
 client=newClient(true);await client.connect()
 approvals??=installSensorApproval({request,decodeQR:qrDecoder})
 approvals.fromLink()
 let captureButton=$('roomCaptureLaunch')
 if(!captureButton){captureButton=node('button','Room capture');captureButton.id='roomCaptureLaunch';captureButton.hidden=true;captureButton.type='button';captureButton.style.cssText='font:600 13px -apple-system,BlinkMacSystemFont,Segoe UI,sans-serif;color:var(--accent);background:none;border:0;padding:0 8px;min-height:35px';$('state').before(captureButton)}
 const captureClient=newClient,captureKeys=credentials.keys
 launchCapture=async()=>{
   if(captureOpen)return
   captureOpen=true
   try{
     const {openRoomCapture}=await import('./room-capture.mjs')
     const identity=(await captureKeys.seal({op:'room.capture.local-scope'})).device
     await openRoomCapture({newClient:captureClient,identity})
   }catch{notice(view,'Room capture unavailable. Refresh Housebot and try again.')}
   finally{captureOpen=false}
 }
 captureButton.onclick=launchCapture
 syncOptics=cameraSync({keys:()=>credentials.keys,send:async box=>{syncClient??=newClient();const v=await syncClient.request('camera.sync',{box});if(v.result)syncOptics.receive(v.result)}})
 document.getElementById('opticalClock')?.addEventListener('close',()=>{const current=syncClient;syncClient=null;setTimeout(()=>current?.close(),800)})
 ownerReconnect=false;ownerRetryDelay=2500;clearOwnerRetry();$('gate').hidden=true;$('views').hidden=false;closeSharedOwner();presented=null;select(view)
 clearInterval(roomTick);roomTick=setInterval(refreshRoom,1200);void startResidentIntercom()
 }catch(e){client?.close();if(storedState==='saved'||storedState==='unknown'){ownerReconnect=true;pairingGate(true,storedState==='saved'?'Saved pairing retained. Reconnecting…':'Stored pairing unavailable. Retrying…');scheduleOwnerRetry()}else{ownerReconnect=false;clearOwnerRetry();pairingGate(false,scannedGrant||location.hash.includes('pair=')?e.message:'')}}finally{booting=false}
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
$('refresh').onclick=()=>load(view,true);$('retry').onclick=()=>{client?.close();boot(null,ownerReconnect)};boot();window.addEventListener('hashchange',()=>{if(location.hash.includes('pair=')){client?.close();boot()}});window.addEventListener('pagehide',e=>{saveScroll(presented);if(['history','room','cameras'].includes(view))for(const m of panes.get(view).media)m.hide?.();if(e.persisted)return;syncOptics?.stop();syncClient?.close();cleanupMedia();void residentIntercom?.close();client?.close()});// iOS can suspend sockets without dispatching a close event. Dispose the old
// room reader and reconnect the primary socket on every real foreground resume.
// The separate active intercom and room capture sessions are not replaced.
let foregroundGeneration=0,foregroundPending=null,foregroundTimer=null,wasBackgrounded=false;
function backgroundOwner(){wasBackgrounded=true;foregroundGeneration++;clearTimeout(foregroundTimer);foregroundTimer=null;foregroundPending=null;clearOwnerRetry();saveScroll(presented);roomBusy=false;closeSharedOwner();if(['history','room','cameras'].includes(view))for(const m of panes.get(view).media)m.hide?.()}
function foregroundOwner(force=false){
 if(document.hidden||booting)return;
 if(ownerReconnect){clearOwnerRetry();void boot(null,true);return}
 if($('views').hidden||!newClient)return;
 if(!force&&!wasBackgrounded)return;
 if(foregroundPending)return;
 wasBackgrounded=false;clearTimeout(foregroundTimer);foregroundTimer=null;
 const generation=++foregroundGeneration;roomBusy=false;closeSharedOwner();sharedOwnerLastInventory=0;
 client?.close();queue=Promise.resolve();const bound=newClient(true);client=bound;
 $('state').textContent='Connecting';$('state').dataset.status='offline';
 if(['history','room','cameras'].includes(view))for(const m of panes.get(view).media)m.show?.();
 if(['room','cameras'].includes(view))void refreshRoom();
 const pending=bound.connect().catch(()=>{if(generation===foregroundGeneration&&!document.hidden){foregroundTimer=setTimeout(()=>foregroundOwner(true),1500)}}).finally(()=>{if(foregroundPending===pending)foregroundPending=null});
 foregroundPending=pending;
}
document.addEventListener('visibilitychange',()=>{if(document.hidden)backgroundOwner();else foregroundOwner()});
window.addEventListener('pageshow',e=>{if(e.persisted){wasBackgrounded=true;foregroundOwner()}});
window.addEventListener('online',()=>{if(!document.hidden&&$('state').dataset.status!=='online')foregroundOwner(true)});






