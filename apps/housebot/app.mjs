import {boot} from '../../packages/ui/app.mjs'
import {connect,name} from './client.mjs'
import {btn,ib,row,tabs,field,select,modal,submit,toast,esc,badge,spectrum,icon} from '../../packages/ui/components.mjs'
import {deviceRows} from '../../packages/ui/devices.mjs'
import {plan} from './room.mjs'
import {providerView,providerAction} from './provider-views.mjs'
import {setupView,startCapture,inputView} from './onboarding.mjs'
const nav=[['room','Room','room'],['cameras','Cameras','camera'],['intercom','Intercom','mic'],['devices','Devices','devices'],['more','More','more']]
const more=[['stats','Activity','stats','Events and coverage'],['knowledge','Knowledge','knowledge','Objects, locations and evidence'],['settings','Settings','settings','Home, permissions and connections']]
const state={turn:0,layer:'All',span:'Day',calling:false,muted:false,sound:true,preview:true,zone:'Studio',source:'Desk microphone',output:'Browser',zoom:1}
const top=(title,eyebrow,html,tools)=>({title,eyebrow,html,tools})
const group=(title,html,tool='')=>`<section class="section"><div class="spread"><h2>${title}</h2>${tool}</div>${html}</section>`
function cameraView(){
 return `<div class="cameraView"><svg viewBox="0 0 600 375" aria-label="Sample camera framing" fill="none" stroke="var(--structure)" stroke-width="1.3">
 <g transform="translate(300 188) scale(${state.zoom}) translate(-300 -188)">
 <path d="M0 0 129 57H494L600 0M129 57V253L0 375M494 57V253L600 375M129 253H494M58 24V320M540 34V308M0 195H129M495 190H600" opacity=".6"/>
 <path d="M151 85H298V202H151zM224 85V202M151 143H298M365 253V84H461V253M380 163h5M186 253l-84 122m146-122-32 122m88-122 20 122m70-122 60 122M0 333H600M0 277H600" opacity=".5"/>
 <path fill="var(--surface)" d="M38 303v-78l111-28 99 9v42l-83 76zM38 225l129 12v87M167 237l81-31M55 229v-26l88-21 104 11v14M163 207v28M39 264l125 14 84-44M269 318v-34l43-32h121v32l-21 34zM269 284h143l21-32M412 284v34M478 283V172l92 30v125z"/>
 <path d="M278 240h-14v88h16m142-88h17v88h-17" stroke="var(--object)" stroke-width="3"/>
 <text x="269" y="229" fill="var(--object)" font-size="14" stroke="none">table</text></g>
 </svg><span class="stamp">Illustration</span></div>`
}
async function render(ctx){
 const {key,preview,devices,info}=ctx
 const when=preview?'Sample home':info.name
 if(!preview){
   if(key==='scan'||key==='room'&&!ctx.info.installedRoom)return setupView(ctx)
   if(key==='inputs'&&ctx.info.browserMedia)return inputView(ctx)
   const view=await providerView(ctx)
   if(view)return view
 }
 if(key==='settings')return top('Settings',when,
  group('Home',row('go:devices','devices','Paired devices',devices.length+' linked')+row('pair','scan','Pair a device','Scan the code on its screen')+row('privacy','settings','Device access','Permissions and media'))+
  group('This browser',row('go:intercom','speaker','Audio routing','Microphone and playback')+row('screen','devices','Use as a sensor','Display a pairing code')))
 if(!preview)return top(nav.concat(more).find(v=>v[0]===key)?.[1]||'Home',when,
   `<div class="dual"><div class="stack">${group('Your devices',deviceRows(devices))}</div>
   ${group('Home services',`<p>Enrollment is ready. This installation has no live ${esc(key)} provider connected.</p>`+row('screen','devices','Set up another browser','Show a device QR on this screen'))}</div>`,
   btn('pair','Pair device','scan','primary'))
 if(key==='cameras')return top('Cameras','Sample home',`<div class="dual"><div class="stack">${cameraView()}
  <div class="spread"><h2>Wide view</h2>${btn('zoom',state.zoom===1?'Zoom in':'Reset view','camera')}</div>
  <p class="small">Illustrative frame · no camera is running</p></div>
  ${group('Sources',row('go:devices','camera','Wide camera','Workshop · 1280 × 720')+row('sync','clock','Camera sync','Inspect clock basis')+row('pair','scan','Pair another camera'))}</div>`)
 if(key==='intercom')return top('Intercom','Sample call',`<div class="dual"><div class="call">
   ${badge(state.calling?'Simulated call':'Standby',state.calling?'':'dim')}<h2>${esc(state.zone)}</h2>
   ${state.calling&&!state.muted?spectrum(42):'<p>Microphone and speakers stay off in preview.</p>'}
   <div class="actions">${state.calling?btn('mute',state.muted?'Unmute':'Mute','mic')+btn('sound',state.sound?'Speaker on':'Speaker off','speaker'):''}
   ${btn('call',state.calling?'End':'Start preview','phone',state.calling?'danger':'primary')}</div></div>
   ${group('Call settings',row('audio','mic',state.source,'Input')+row('audio','speaker',state.output,'Output')+row('audio','location',state.zone,'Destination'))}</div>`)
 if(key==='stats'){
   const counts={Day:[4,1,2,2,3,2,6,9,5,8,11,6,9,4,5,10,6,12,9,6,3,2,1,3],Week:[28,65,45,19,27,48,31],Month:[47,63,35,34,69,88,78,59,25,54,20,45,48,66,82,40,21,49,61,57,41,28,35,26,58,48,23,36,19,33]}[state.span]
   return top('Activity','Sample history',`<div class="dual"><div class="stack">${tabs(['Day','Week','Month'],state.span,'range')}
   <h2>${counts.reduce((a,b)=>a+b)} observations</h2><div class="chart">${counts.map(x=>`<i title="${x}" style="height:${x/Math.max(...counts)*100}%"></i>`).join('')}</div><p>Events per ${state.span==='Day'?'hour':'day'} · generated series</p></div>
    ${group('Recent events',row('go:knowledge','location','Table updated','14:38 · Workshop')+row('go:cameras','camera','View registered','14:31 · Wide camera'))}</div>`)
 }
 if(key==='knowledge')return top('Knowledge','Sample evidence',group('Objects',row('evidence','location','Table','Workshop · approximate position',badge('Estimate','info'))+row('unknown','knowledge','Headphones','Last seen nearby',badge('Unknown','dim'))))
 return top('Room',when,`<div class="dual"><div class="mapWrap">
   <div class="spread"><div class="actions">${btn('layers',state.layer==='All'?'All layers':'Geometry','layers')}</div>${ib('turn','Rotate map','rotate')}</div>
   ${plan(state.turn,state.layer)}<div class="legend">${[['optic','Camera'],['info','Microphone'],['object','Object']].map(([c,s])=>`<span class="line"><i class="dot ${c}"></i>${s}</span>`).join('')}</div>
   </div><div class="stack">
   ${group('Devices',deviceRows(devices.slice(0,4)),btn('go:devices','All ('+devices.length+')'))}
   ${group('Room activity',row('go:knowledge','location','Table located','Workshop · sample observation')+row('go:stats','stats','Observation history','Day, week and month'))}
   </div></div>`,btn('pair','Pair device','scan','primary'))
}
async function action(op,args,ctx){
 const [arg]=args
 if(op==='roomScan'&&!ctx.preview)return startCapture(ctx)
 if(op==='turnCloud'){ctx.cloudTurn=((ctx.cloudTurn||0)+1)%4;return ctx.drawCloud?.()}
 if(!ctx.preview&&!['screen','privacy'].includes(op))return providerAction(op,args,ctx)
 switch(op){
 case 'turn':state.turn=(state.turn+1)%4;break
 case 'layers':state.layer=state.layer==='All'?'Geometry':'All';break
 case 'zoom':state.zoom=state.zoom===1?1.6:1;break
 case 'range':state.span=arg;break
 case 'call':state.calling=!state.calling;state.muted=false;break
 case 'mute':state.muted=!state.muted;break
 case 'sound':state.sound=!state.sound;break
 case 'audio':return modal('Audio routing',select('source','Input',['Desk microphone','Browser'],state.source)+select('output','Playback',['Browser','Room speaker'],state.output)+select('zone','Destination',['Studio','Workshop'],state.zone)+submit('Apply to preview'),v=>{Object.assign(state,v);return ctx.refresh()})
 case 'screen':return location.assign('/device/')
 case 'sync':return modal('Camera sync','<p>Source timestamps are relative. Without a calibrated capture clock, physical synchronization is unknown.</p>'+btn('close','Done'))
 case 'privacy':return modal('Device access','<p>Pairing gives a device its own role. Browser permissions remain separate. This build registers capabilities without starting audio or video.</p>'+btn('close','Done'))
 case 'evidence':return modal('Table','<p>One approximate position in the sample map. The last observation alone cannot confirm current presence.</p>'+btn('go:room','View map','room'))
 case 'unknown':return modal('Headphones','<p>The last view is out of date. No current location is available.</p>'+btn('close','Done'))
 default:return
 }
 await ctx.refresh()
}
function menu({info,preview}){
 if(preview)return more
 return [...(info.scan?[['scan','Room scan','room','Capture the room and process a map']]:[]),
   ...(info.browserMedia?[['inputs','Input health','mic','Browser receipts and measurements']]:[]),
   ...(info.installedRoom?[['station','Station','stats','Geometry and camera health']]:[]),
   ...(info.providers?.stats?[['stats','Activity','clock','Observations and coverage']]:[]),
   ...(info.providers?.room||info.providers?.inventory?[['sensors','Sensors','devices','Hosts, inputs and outputs']]:[]),
   ...more.filter(([key])=>key==='settings')]
}
boot({nav,more:menu,connect,name,render,action}).catch(e=>{document.querySelector('main').textContent=e.message})
