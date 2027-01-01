import {btn,ib,row,esc,badge,toast} from '../../packages/ui/components.mjs'
import {openRoomCapture} from './room-capture.mjs'
import {projector} from '../../packages/providers/station-geometry.mjs'
import {attachSampledCamera} from '../../packages/media/housebot-media.mjs'

const phases={
 receiving:'Transfer in progress',interrupted:'Interrupted scan',saved:'Transfer saved',queued:'Queued for processing',
 'needs-runtime':'Waiting for mapping software',indexing:'Selecting views',features:'Extracting features',matching:'Matching views',
 mapping:'Building the map',candidate:'Initial map available','insufficient-views':'Too few distinct views',
 'no-reconstruction':'No connected map found',failed:'Processing failed'
}
const stats=(s)=>[phases[s.phase]||s.phase,s.views!=null?s.views+' selected views':null,
 s.model?s.model.registered+' registered views':null,s.model?s.model.points.toLocaleString()+' points':null].filter(Boolean).join(' · ')
const waiting=new Set(['queued','indexing','features','matching','mapping'])
const when=s=>new Date(s.finished||s.created).toLocaleString()
function viewPoints(canvas,points,located,turn=0){
 if(!points.length)return
 const width=canvas.width=1280,height=canvas.height=700
 const ctx=canvas.getContext('2d'),style=getComputedStyle(canvas)
 const fn=projector([],points,located,.58+turn*Math.PI/2,.64)
 ctx.clearRect(0,0,width,height)
 for(const point of points){
  const [x,y]=fn(point)
  ctx.fillStyle='rgb('+point.slice(3).join(',')+')'
  ctx.fillRect(Math.round(x*2),Math.round(y*2),3,3)
 }
 for(const pin of located){
  const [x,y]=fn(pin.position)
  ctx.fillStyle=style.getPropertyValue('--camera-base')
  ctx.beginPath();ctx.arc(x*2,y*2,14,0,Math.PI*2);ctx.fill()
  ctx.fillStyle=style.getPropertyValue('--text');ctx.font='26px "Noto Sans Mono"'
  ctx.fillText(pin.label,x*2+18,y*2)
 }
}
export async function setupView(ctx){
 const scans=await ctx.rpc('scan.list',{})
 const hosts=ctx.info.browserMedia?await ctx.rpc('browser.inventory',{}):[]
 const current=scans[0],map=scans.find(x=>x.model&&x.phase==='candidate')
 const sources=hosts.flatMap(h=>h.endpoints)
 const located=sources.filter(s=>s.position&&s.fit?.current&&s.fit?.accepted&&s.fit?.frameId===map?.model?.frameId)
 const capable=ctx.info.browserMedia
 const recent=current?`<section class="section stack"><h2>Latest scan</h2><small>${esc(when(current))}</small>
   <p role="status">${esc(stats(current))}</p>
   ${waiting.has(current.phase)?'<p class="small">Processing runs on the home server. You can leave this screen.</p>':''}
   ${['no-reconstruction','insufficient-views'].includes(current.phase)?'<p>Try a slower pass with overlapping views. Move around the room so objects are seen from different positions.</p>':''}
   ${current.phase==='failed'?'<p>Check the mapping log in the private scan directory before retrying.</p>':''}</section>`:''
 const heading=ctx.key==='scan'?'Room scan':'Room'
 const scan=`<section class="section stack"><h2>${current?'Scan another area':'1. Scan the room with your phone'}</h2>
 <p>Move slowly around the room. Keep nearby surfaces in view as you change position and return to where you started.</p>
 <p class="small">The original recording and timing data are saved on your private home server. Microphone recording is optional.</p>
 ${capable?'':'<p class="small">Mapping software is not configured. The recording can be saved now and processed after installation.</p>'}
 ${btn('roomScan','Open room capture','camera','primary')}</section>`
 const mapView=map?`<section class="stack section"><div class="spread"><h2>Sparse reconstruction</h2>${ib('turnCloud','Rotate point cloud','rotate')}</div>
   <canvas id="cloud" style="width:100%;aspect-ratio:128/70" aria-label="Unscaled sparse COLMAP reconstruction"></canvas>
   <p class="small">${esc(stats(map))} · ${map.model.errorPx.toFixed(2)} px mean reprojection error. The map has no verified metric scale or floor alignment.</p></section>`:''
 const setup=`<div class="dual"><div class="stack">${mapView||scan}${recent}
   ${!current?'<section class="section stack"><h2>2. Process the initial map</h2><p>The home server matches overlapping views. A saved scan has to reconstruct successfully before cameras can be placed.</p></section>':''}
   ${map?scan:''}</div><section class="stack section"><h2>${current?'Fixed cameras and microphones':'3. Pair fixed devices'}</h2>
   <p>Open <strong>/device/</strong> on the other screen. After pairing, start each input there. Camera placement uses measured image matches. No room measurements are required.</p>
   ${btn('pair',map?'Pair a device':'Pair without waiting','scan')}
   ${sources.map(s=>row(s.kind==='camera'?'go:cameras':'go:inputs',s.kind==='camera'?'camera':s.kind==='microphone'?'mic':'devices',
      s.label,s.status+' · '+(s.position?'Visual match in unscaled map':'Position unknown'))).join('')}
   ${capable?row('go:inputs','stats','Input health','Receipts and current measurements'):''}
   ${scans.length>1?'<h2>Earlier scans</h2>'+scans.slice(1).map(s=>'<small>'+esc(when(s))+' · '+esc(stats(s))+'</small>').join(''):''}
 </section></div>`
 return {title:heading,eyebrow:map?'Unscaled map':ctx.info.name,tools:ib('reload','Refresh scan status','rotate'),html:setup,
  mount(root){
    let closed=false
    const canvas=root.querySelector('#cloud')
    if(canvas)ctx.rpc('scan.points',{id:map.id}).then(r=>{
      if(closed||r.frameId!==map.model.frameId)return
      ctx.drawCloud=()=>viewPoints(canvas,r.points,located,ctx.cloudTurn||0)
      ctx.drawCloud()
    }).catch(()=>{if(!closed)toast('Point cloud unavailable')})
    let timer
    if(waiting.has(current?.phase))timer=setTimeout(()=>{if(!closed&&!document.hidden&&!document.querySelector('dialog[open]'))void ctx.refresh()},4000)
    return ()=>{closed=true;clearTimeout(timer);ctx.drawCloud=null}
  }}
}
export async function startCapture(ctx){
 const identity=ctx.info.viewerId
 if(!identity)throw Error('Pair an owner first')
 const newClient=()=>({request:ctx.rpc,close(){}})
 await openRoomCapture({newClient,identity})
 await ctx.refresh()
}
export async function inputView(ctx){
 const hosts=await ctx.rpc('browser.inventory',{}),sources=hosts.flatMap(h=>h.endpoints)
 const pictures=sources.filter(s=>s.kind==='camera'&&s.status==='live')
 const list=sources.map(s=>{
   const m=s.measurement
   return `<section class="section stack"><div class="spread"><h2>${esc(s.label)}</h2>${badge(s.status,s.status==='live'?'positive':s.status==='stale'?'alert':'dim')}</div>
   ${m?`<small>${esc(new Date(s.observedAt).toLocaleString())}</small>
    <p>${s.kind==='camera'?m.width+' × '+m.height+' · detail '+m.detail.toFixed(1):m.sampleRate+' Hz · '+m.channels+' channel(s) · RMS '+m.rms.toFixed(4)}</p>
    <small>Evidence · ${esc(s.observationId)}</small>`:'<p>No measured input yet.</p>'}
   ${s.kind==='camera'?`<small>${s.position?'Held-out visual match · unscaled coordinates':'Current position unknown'}
    ${s.fit?' · last fit '+(s.fit.accepted?'accepted':'unresolved')+' · '+(s.fit.testInliers??0)+' held-out inliers':''}</small>`:''}
   </section>`
 }).join('')
 return {title:'Input health',eyebrow:'Browser sources',tools:ib('reload','Refresh inputs','rotate'),
  html:`<div class="dual"><div class="stack">${list||'<p>No browser inputs registered.</p>'}</div><div class="stack">
   ${pictures.map((s,i)=>`<section class="stack"><h2>${esc(s.label)}</h2><img id="preview-${i}" style="max-width:100%" alt="Sampled camera frame"><small></small></section>`).join('')}
   ${btn('pair','Pair a device','scan')}</div></div>`,
  mount(root){
   const handles=pictures.map((s,i)=>{
    const img=root.querySelector('#preview-'+i)
    return attachSampledCamera(img,{request:(_,params)=>ctx.rpc('browser.snapshot',params),close(){}},s.id,t=>img.nextElementSibling.textContent=t)
   })
   return ()=>handles.forEach(x=>x.close())
  }}
}
