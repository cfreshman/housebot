import {esc,row,badge,btn,ib,icon,modal,toast} from '../../packages/ui/components.mjs'
import {camerasOf,mapView,geometry} from '../../packages/providers/room.mjs'
import {attachSampledCamera,attachCameraStream} from '../../packages/media/housebot-media.mjs'
import {activity} from './activity.mjs'

const refresh=()=>ib('reload','Refresh status','rotate')
const page=(title,html,eyebrow='Home provider')=>({title,eyebrow,html,tools:refresh()})
const line=(label,value)=>`<div class="spread metric"><span>${esc(label)}</span><strong>${esc(value??'Unknown')}</strong></div>`
const stamp=value=>{
 const d=new Date(value)
 return value!=null&&Number.isFinite(d.getTime())?d.toLocaleTimeString():'Time unavailable'
}
const section=(heading,html)=>`<section class="section"><div class="spread"><h2>${esc(heading)}</h2></div>${html}</section>`
const state={turn:0,pins:true,camera:null}
const noProvider=()=>'<p class="small">No provider is connected for this view.</p>'
const cameraName=c=>[c.status||'Status unavailable',c.geometry.text].join(' · ')
function chooser(cs,selected){
 return cs.map((c,i)=>row('cameraPick:'+i,'camera',c.label,cameraName(c),
  c.id===selected?icon('check'):icon('arrow'),c.lastKnown?'retained':c.status==='live'||c.live?.ready?'live':'unknown')).join('')||'<p>No registered camera records.</p>'
}
function sensors(ctx,hosts){
 ctx.hosts=hosts
 const endpoints=hosts.flatMap(h=>h.endpoints)
 return page('Sensors',`<div class="dual"><section class="section"><h2>Source devices</h2>
  ${hosts.map((h,i)=>row('sensorDetail:'+i,'devices',h.label||h.id,h.endpoints.map(e=>e.kind).join(' · ')||'No endpoints yet')).join('')||'<p>No registered sensors.</p>'}</section>
  ${section('Inventory',line('Devices',hosts.length)+line('Endpoints',endpoints.length)+
    [...new Set(endpoints.map(e=>e.kind))].map(k=>line(k,endpoints.filter(e=>e.kind===k).length)).join('')+
    '<p class="small">Registration shows what was attached. Check the feed separately for current coverage.</p>')}</div>`,'Station · registered endpoints')
}
function calls(ctx,data){
 ctx.calls=data
 const list=(rows,phase)=>rows.map((c,i)=>row('callView:'+phase+':'+i,c.kind==='video'?'camera':'phone',
  c.callerName||c.publicLinkLabel||'Caller',c.kind+' · '+phase)).join('')
 return page('Intercom',`<div class="dual"><div class="stack">
 <section class="section"><div class="spread"><h2>Room host</h2>${badge(data.ready?'Ready':'Unavailable',data.ready?'':'alert')}</div>
 <p class="small">Last checked at ${esc(stamp(Date.now()))}</p></section>
 ${section('Incoming',list(data.pending,'pending')||'<p>No incoming calls.</p>')}
 ${section('Active',data.active===null?'<p>Group status unavailable.</p>':list(data.active,'active')||'<p>No active participants.</p>')}</div>
 ${section('Host capabilities',data.controls?Object.entries(data.controls).map(([k,v])=>line(({group:'Group calls',kick:'Remove participant',mute:'Moderation',end:'End call',declineReason:'Decline reason',requestAgainWithVideo:'Request video'})[k]||k,v?'Supported':'Unavailable')).join(''):noProvider())}
 </div>`,ctx.info.providers.controls?'Call controls':'Read-only status')
}
function cameraPane(ctx,r){
 const cameras=camerasOf(r)
 ctx.cameras=cameras
 const c=cameras.find(c=>c.id===state.camera)??cameras[0]
 if(!c)return page('Cameras','<p>No camera records returned.</p>')
 state.camera=c.id
 const feed=c.feed??{}, media=ctx.info.providers.media&&c.live?.ready
 const title=c.label
 const html=`<div class="dual"><div class="stack">
   ${section(title,`<div id="stream"><p class="small">${media?'Opening authorized stream…':'No media session open'}</p><video playsinline muted hidden></video><img hidden alt="Current camera frame"></div>
    ${line('Source',c.status)}${line('Observed',stamp(feed.observedAt??c.observedAt))}
    ${line('Resolution',feed.width&&feed.height?feed.width+' × '+feed.height:null)}
    ${line('Transport',feed.transport||c.live?.mode)}${line('Watchdog',c.videoHealth?.watchdogState)}
    ${line('Inference',Number.isFinite(c.inferenceMs)?c.inferenceMs+' ms':null)}
    ${line('Registration',c.registrationStatus)}<p class="small">${esc(c.geometry.text)}</p>`)}
   ${btn('go:room','View room','room')}
  </div>${section('Cameras',chooser(cameras,state.camera))}</div>`
 const view=page('Cameras',html,'Observed · '+stamp(r.at))
 if(media)view.mount=root=>{
  const status=s=>{root.querySelector('#stream p').textContent=s}
  const client={request:(op,input)=>ctx.read('media',{op,input}),close(){}}
  const video=root.querySelector('video'),image=root.querySelector('#stream img')
  const live=c.live.mode==='video'
  video.hidden=!live
  const handle=live?attachCameraStream(video,client,c.id,status):
    attachSampledCamera(image,client,c.id,status,{rate:c.live.rate})
  return ()=>handle.close()
 }
 return view
}

export async function providerView(ctx){
 const {key,info,read}=ctx,p=info.providers
 if(!p)return null
 if(key==='stats'&&p.stats)return activity(ctx)
 if(key==='intercom'&&p.intercom)return calls(ctx,await read('intercom'))
 if(key==='sensors'&&(p.room||p.inventory))return sensors(ctx,await read('sensors'))
 if(!['room','station','cameras'].includes(key)||!p.room)return null
 const r=await read('room'),cs=camerasOf(r)
 ctx.cameras=cs
 if(key==='cameras')return cameraPane(ctx,r)
 if(key==='station'){
  return page('Station',`<div class="dual"><div class="stack">
    ${section('Room geometry',line('Source',r.available?'Available':'Unavailable')+line('Projection',stamp(r.at))+
    line('Frame',r.room.coordinateFrame)+line('Map points',r.room.points.length)+line('Scale',r.worldGeometry.scaleMode)+line('Position mode',r.worldGeometry.positionMode)+line('Registered sources',r.worldGeometry.eligibleSources?.length))}
    ${row('go:sensors','devices','Sensor inventory',r.sensorHosts.length+(r.sensorHosts.length===1?' host':' hosts'))+row('go:intercom','phone','Intercom','Inspect host status')}
    </div>${section('Camera health',chooser(cs))}</div>`,'Read-only projection')
 }
 return page('Room',`<div class="dual">
 <div class="mapWrap"><div class="spread">${btn('measuredPins',state.pins?'Hide camera pins':'Show camera pins','layers')}
 ${ib('measuredTurn','Rotate measured map','rotate')}</div>${mapView(r,state.turn,state.pins)}</div>
 <div class="stack">${section('World geometry','<p>'+esc(geometry(r))+'</p>'+row('go:station','stats','Station','Geometry and sensor health'))}
 ${section('Sources',chooser(cs))}${row('go:sensors','devices','Sensor inventory',r.sensorHosts.length+(r.sensorHosts.length===1?' device':' devices'))}</div></div>`,
 'Observed · '+stamp(r.at))
}
export async function providerAction(op,args,ctx){
 const [i,idx]=args
 switch(op){
 case 'cameraPick':state.camera=ctx.cameras[i].id;return ctx.go('cameras')
 case 'measuredTurn':state.turn=(state.turn+1)%4;return ctx.refresh()
 case 'measuredPins':state.pins=!state.pins;return ctx.refresh()
 case 'sensorDetail':{
  const host=ctx.hosts[i]
  return modal(host.label||host.id,`${host.endpoints.map(e=>line(e.label||e.kind,e.status||'Registered')).join('')}${btn('close','Done')}`)
 }
 case 'callView':{
  const c=ctx.calls[i]?.[idx]
  if(!c)return
  let tools=''
  if(ctx.info.providers.controls){
   if(i==='pending')tools=(ctx.calls.ready?btn('decide:accept:'+idx,'Accept','phone','primary'):'')+btn('decide:reject:'+idx,'Decline','close')
   if(i==='active'&&ctx.calls.controls?.end)tools=btn('decide:end:'+idx,'End call','phone','danger')
  }
  return modal(c.callerName||'Call',line('Type',c.kind)+line('State',i)+`<div class="actions">${tools||btn('close','Done')}</div>`)
 }
 case 'decide':{
  if(!ctx.info.providers.controls)return
  const c=(i==='end'?ctx.calls.active:ctx.calls.pending)?.[idx]
  if(!c)return
  const result=await ctx.read('control',i==='end'?{action:'end',id:c.id}:{action:'decision',id:c.id,decision:i})
  document.querySelector('dialog').close();toast(result.state);return ctx.refresh()
 }
 }
}
