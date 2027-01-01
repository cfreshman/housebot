import {get} from '/store.mjs'

import {channel} from '/keys.mjs'

import {createClient} from './housebot-rpc.mjs'
import {attachCameraStream,attachMeasuredRoom} from './housebot-media.mjs'
import {cameraSync} from './camera-sync.mjs'
import {scopedConnection} from './housebot-connect.mjs'

const $=id=>document.getElementById(id),node=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n}

let client,newClient,syncOptics,syncClient,mediaViews=[],view='room',roomTick=null,roomBusy=false,version=0,busy=false,projection=null,statsEvent='home.entered',days=7

const titles={room:['Room'],cameras:['Cameras'],world:['World'],stats:['Living Stats'],hooks:['Hooks'],research:['Research'],settings:['Settings']}

const panel=(title,...children)=>{const p=node('section',null,'panel');p.append(node('h2',title),...children);return p}

const row=(a,b)=>{const p=node('div',null,'row');p.append(node('span',String(a??'Unknown')),node('span',String(b??'Unknown'),'muted'));return p}

const metric=(label,value)=>panel(label,node('div',String(value??'Unknown'),'metric'))

const grid=(...children)=>{const n=node('div',null,'grid');n.append(...children);return n}

const when=t=>Number.isFinite(Date.parse(t))?new Date(t).toLocaleString():'No verified time'

const point=p=>Array.isArray(p)&&p.length>=3&&p.every(Number.isFinite)

function roomPlot(r){

 const canvas=node('canvas');canvas.width=720;canvas.height=450;canvas.setAttribute('aria-label','Projected room geometry');const c=canvas.getContext('2d')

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

function cleanupMedia(){for(const v of mediaViews)v.close();mediaViews=[]}
function renderRoom(root,r){
 const summary=node('div',null,'room-summary');summary.id='roomSummary'
 const map=node('section',null,'room-map'),plot=node('div');plot.id='roomPlot';plot.append(roomPlot(r));map.append(plot)
 const controls=node('div',null,'controls'),b=node('button','3D room'),m=node('p','Measured reconstruction','muted'),box=node('div',null,'splat-room');box.hidden=true;b.onclick=()=>{b.disabled=true;box.hidden=false;mediaViews.push(attachMeasuredRoom(box,newClient(),x=>m.textContent=x))};controls.append(b);map.append(summary,controls,m,box);root.append(map)
 updateRoomUI(r)
}
function updateRoomUI(r){
 const summary=$('roomSummary'),plot=$('roomPlot');if(!summary||!plot)return
 summary.replaceChildren(node('span','People: '+(r.occupancy?.confirmedPeople??'Unknown')),node('span','Cameras: '+(r.cameras?.length??0)),node('span',r.calibration?.state??'Unregistered'))
 plot.replaceChildren(roomPlot(r))
}
async function refreshRoom(){
 if(view!=='room'||document.hidden||busy||roomBusy||!projection)return;roomBusy=true
 try{const live=await client.request('room.live');if(view!=='room')return;projection={...projection,...live};updateRoomUI(projection);$('notice').textContent=live.available?'Live · '+new Date(live.at??Date.now()).toLocaleTimeString():'Room observations unavailable'}
 catch{if(view==='room')$('notice').textContent='Update unavailable'}finally{roomBusy=false;if(view!=='room'&&!busy)load()}
}
async function room(){return projection=await client.request('room')}

const statsInput=(kind,extra={})=>({kind,start:new Date(Date.now()-days*86400000).toISOString(),end:new Date().toISOString(),timezone:'America/New_York',...extra})

function showError(e){$('notice').textContent='Housebot data unavailable. '+(e.message==='provider-offline'?'The local Housebot publisher is offline.':'Try refreshing.')}

async function load(){

 if(busy||roomBusy)return;cleanupMedia();busy=true;const run=++version,selected=view,root=$('content');root.replaceChildren();$('notice').textContent='Loading verified data…'

 try{

  if(selected==='room'){renderRoom(root,await room())}

  else if(selected==='cameras'){const r=await room();for(const c of r.cameras||[]){const box=panel(c.id,node('p',c.status+' · '+when(c.observedAt),'muted'));const image=node('img',null,'camera');image.alt='Current private camera snapshot';const receipt=node('p','','muted');const b=node('button','Get current frame');b.onclick=async()=>{b.disabled=true;try{const v=await client.request('camera.snapshot',{camera:c.id});image.src='data:image/jpeg;base64,'+v.jpeg;image.hidden=false;b.textContent='Refresh frame';receipt.textContent='Frame receipt · '+when(v.observedAt)}catch(e){showError(e)}finally{b.disabled=false}};image.hidden=true;if(r.mediaAvailable===true){const v=node('video',null,'camera');v.hidden=true;const live=node('button','Live video'),msg=node('p','','muted');live.onclick=()=>{live.disabled=true;v.hidden=false;mediaViews.push(attachCameraStream(v,newClient(),c.id,x=>msg.textContent=x))};box.append(v,live,msg)}box.append(image,b,receipt);root.append(box)}}

  else if(selected==='world'){const r=await room();root.append(panel('Occupancy',row('Confirmed people',r.occupancy?.confirmedPeople),row('Method',r.occupancy?.method)),panel('Current tracks',...(r.trackedPositions||[]).map(t=>row(t.trackId??t.source,when(t.observedAt))),node('p','Only observations available in the canonical world projection appear here.','muted')),panel('Reflection',node('p',r.brain?.lastReflection?.text??'No reflection available.'),node('small',when(r.brain?.lastReflection?.observedAt))))}

  else if(selected==='stats'){

    const taxonomy=(await client.request('stats',statsInput('taxonomy'))).taxonomy||[]

    const sel=node('select');for(const t of taxonomy){const o=node('option',t.label);o.value=t.type;sel.append(o)}sel.value=statsEvent;sel.onchange=()=>{statsEvent=sel.value;load()}

    const ranges=node('select');for(const n of [7,30,365]){const o=node('option',n===7?'Week':n===30?'Month':'Year');o.value=n;ranges.append(o)}ranges.value=days;ranges.onchange=()=>{days=+ranges.value;load()}

    const controls=node('div',null,'controls');controls.append(sel,ranges);root.append(controls)

    const res=await client.request('stats',statsInput('series',{event:statsEvent,bucket:days===365?'month':days===30?'week':'day'}));const bins=res.bins||[],total=bins.reduce((n,b)=>n+(b.confirmedCount||0),0),covered=bins.some(b=>b.coverageSampleCount>0);root.append(metric('Confirmed observations',covered?total:'Unmeasured'))

    const chart=node('div',null,'chart'),max=Math.max(1,...bins.map(b=>b.confirmedCount||0));for(const b of bins){const bin=node('div',null,'bin'),bar=node('div',null,'bar'+(b.coverageStatus==='unknown'?' unknown':''));bar.style.height=Math.max(3,(b.confirmedCount||0)/max*100)+'%';bin.title=(b.confirmedCount||0)+' confirmed; '+b.coverageStatus;bin.append(bar,node('span',b.label,'label'));chart.append(bin)}root.append(panel('Activity timeline',chart,node('p','No coverage is not evidence that nothing happened.','muted')))

    const events=await client.request('stats',statsInput('events',{event:statsEvent,limit:30}));root.append(panel('Observation record',...(events.events||events.records||[]).map(e=>row(e.status??e.eventType,when(e.observedAt??e.startAt))),node('small','Latest 30 recorded events')))

  }

  else if(selected==='hooks'){const h=await client.request('stats',statsInput('hooks'));root.append(panel('Subscriptions',...(h.subscriptions||[]).map(s=>row(s.eventType,s.enabled?'Enabled':'Disabled')),node('p','Current configured hooks; no event actions are sent by this view.','muted')),panel('Delivery',metric('Outbox records',h.outbox?.length),row('Dispatch mode',h.dispatchMode)))}

  else if(selected==='settings'){for(const [id,label] of [['world','World'],['hooks','Hooks'],['research','Research']]){const b=node('button',label,'settings-row');b.onclick=()=>select(id);root.append(b)}}
  else if(selected==='research'){const r=await room(),a=await client.request('agent.catalog');root.append(panel('Perception evidence',row('Availability',r.available?'Available':'Unavailable'),row('Calibration',r.calibration?.state),row('Reflections',r.brain?.cycleCount)),panel('Shared agent capabilities',...(a.tools||[]).map(t=>row(typeof t==='string'?t:t.name,t.description??'Shared tool')),node('p','Shared Turtle Hares tools.','muted')))}

  if(run===version)$('notice').textContent=selected==='room'?'Live':'Updated '+new Date().toLocaleTimeString()

 }catch(e){if(run===version)showError(e)}finally{busy=false;if(selected!==view)load()}

}

function select(viewName){
 view=viewName;$('openCameraSync').hidden=view!=='cameras';if(view!=='cameras'){syncOptics?.stop();syncClient?.close();syncClient=null}
 for(const b of document.querySelectorAll('[data-view]'))b.setAttribute('aria-current',b.dataset.view===view||b.dataset.view==='settings'&&['world','hooks','research'].includes(view)?'page':'false');$('title').textContent=titles[view][0];load()
}
let booting=false;async function boot(){if(booting)return;booting=true;
 try{
 const grant=new URLSearchParams(location.hash.slice(1)).get('pair')
 let credentials=null
 const self=await get('device')
 if(self?.paired&&self.token&&self.desk){
  const keys=await channel(self,self.desk,'phone',self.code),ticket=async()=>{const r=await fetch('/v1/socket-ticket',{method:'POST',headers:{'content-type':'application/json','x-th-key':self.token},body:JSON.stringify({device:self.code}),cache:'no-store',credentials:'omit'});if(!r.ok)throw Error('Pairing unavailable');return r.json()}
  try{await ticket();credentials={keys,ticket}}catch{}
 }
 if(!credentials)credentials=await scopedConnection(grant)
 if(!credentials)throw Error('Scan Station pairing QR')
 if(grant)history.replaceState(null,'',location.pathname)
 newClient=()=>createClient({...credentials,url:location.origin.replace(/^http/,'ws')+'/realtime/v1?lane=housebot',onState:s=>$('state').textContent=s==='connected'?'Online':'Offline'})
 client=newClient();await client.connect()
 syncOptics=cameraSync({keys:()=>credentials.keys,send:async box=>{syncClient??=newClient();const v=await syncClient.request('camera.sync',{box});if(v.result)syncOptics.receive(v.result)}})
 document.getElementById('opticalClock')?.addEventListener('close',()=>{const current=syncClient;syncClient=null;setTimeout(()=>current?.close(),800)})
 $('gate').hidden=true;$('views').hidden=false;select(view)
 clearInterval(roomTick);roomTick=setInterval(refreshRoom,1200)
 }catch(e){$('gate').hidden=false;$('views').hidden=true;$('state').textContent='Not paired';if(location.hash.includes('pair='))$('gate').querySelector('p').textContent=e.message+'. Request a new QR from Station Settings.'}finally{booting=false}
}
for(const b of document.querySelectorAll('[data-view]'))b.onclick=()=>select(b.dataset.view)

$('refresh').onclick=load;$('retry').onclick=()=>{client?.close();boot()};boot();window.addEventListener('hashchange',()=>{if(location.hash.includes('pair=')){client?.close();boot()}});window.addEventListener('pagehide',()=>{syncOptics?.stop();syncClient?.close();cleanupMedia();client?.close()});document.addEventListener('visibilitychange',()=>{if(document.hidden)cleanupMedia();else refreshRoom()})


