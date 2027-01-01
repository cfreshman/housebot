import {btn,esc,row,field,modal,submit,badge,toast} from './components.mjs'
import {drawCode} from '../enrollment/display.mjs'
import {cameraCode,decodeFrame} from '../enrollment/scanner.mjs'

export const kind=d=>d.capabilities.map(c=>c.kind).join(' · ')||d.scope
export const symbol=d=>({microphone:'mic',camera:'camera',board:'devices',display:'devices',speaker:'speaker'}[d.capabilities[0]?.kind]||'devices')
export function deviceRows(devices) {
 return devices.map(d=>row('device:'+d.id,symbol(d),d.name,[d.location,kind(d)].filter(Boolean).join(' · '))).join('')||
 `<div class="blank"><h2>Pair your first device</h2><p>Open setup on a device with a screen. Scan the code it shows from either app.</p>${btn('pair','Pair device','scan','primary')}</div>`
}
export function editDevice(d,{client,refresh}) {
 modal('Device details',`<div class="spread">${badge('Paired')}<small>${esc(kind(d))}</small></div>
 ${field('name','Device name',d.name,true)}${field('roomHint','Room hint (optional)',d.roomHint??d.location)}
 <small>Room hints are labels. Position comes from verified sensor measurements.</small>
 ${d.capabilities.map(c=>`<p class="small">${esc(c.kind)} · ${esc(c.status||c.transport||'linked')}${c.reportedSampleRate?' · '+esc(c.reportedSampleRate)+' Hz reported':''}</p>`).join('')}
 ${submit('Save changes')}`,async values=>{await client.edit(d.id,values);await refresh();toast('Device saved')})
}

export async function pair({client,refresh,preview,raw,origin}) {
 const {body,dialog,signal}=modal('Pair a device','')
 const report=msg=>{if(!signal.aborted)body.innerHTML=`<p>${esc(msg)}</p>${btn('pair','Try again','scan')}`}
 const fail=()=>report('This code is unavailable. Refresh the code on the device and scan again.')
 async function inspect(url) {
   if(signal.aborted)return
   body.innerHTML='<p>Checking this device…</p>'
   const check=await client.inspect(url,signal)
   if(signal.aborted)return
   if(check.status!=='waiting')return fail()
   const timer=setTimeout(fail,Math.max(0,check.expiresAt-Date.now()))
   signal.addEventListener('abort',()=>clearTimeout(timer),{once:true})
   body.innerHTML=`<div class="label">Match the code on the screen</div><div class="tag">${esc(check.id.slice(0,6))}</div>
    <p>Allow this device to join as <strong>${esc(check.label)}</strong>?</p>
    <div class="actions">${btn('close','Cancel')}${btn('approve','Approve','check','primary')}</div>`
   body.querySelector('[data-do=approve]').onclick=async e=>{
     e.stopPropagation();e.currentTarget.disabled=true
     try{
       const result=await client.approve(check,signal)
       clearTimeout(timer)
       if(result.status!=='approved')return fail()
       if(signal.aborted)return
       body.innerHTML='<p>Approved. Waiting for device setup…</p>'
       const complete=preview?await preview.finish(check.id):null
       if(signal.aborted)return
       await refresh()
       body.innerHTML=`${badge(complete?'Paired':'Approved')}<h3>${esc(complete?.name||check.label)}</h3>
       <p>${complete?'Both apps will show this device.': 'Complete setup on the device.'}</p>${btn('close','Done','check','primary')}`
     }catch{report('Could not confirm setup. Check the device list before retrying.')}
   }
 }
 async function sample(type) {
   body.innerHTML='<p>Preparing a sample device…</p>'
   const screen=await preview.start(type)
   if(signal.aborted)return
   const colors=getComputedStyle(document.body)
   body.innerHTML=`<div class="label">Sample device screen</div><canvas class="qr"></canvas>
    <div class="mono" style="text-align:center">${esc(screen.url.split('=').pop().slice(0,6))}</div>
    <p class="small">The device shows this code. In the preview, read its pixels on this screen.</p>
    ${btn('read','Read QR','scan','primary')}`
   const c=body.querySelector('canvas')
   drawCode(c,screen.url,colors.getPropertyValue('--background'),colors.getPropertyValue('--paper'))
   body.querySelector('[data-do=read]').onclick=()=>inspect(decodeFrame(c)).catch(fail)
 }
 if(raw)return inspect(raw)
 if(preview){
  body.innerHTML=`<p>Choose a sample device to try pairing. The QR contains only its pending request ID.</p><div>
   ${row('sample:mic','mic','Microphone','Screen with no camera')}
   ${row('sample:camera','camera','Camera','Browser sensor')}
   ${preview.harness?row('sample:host','devices','Harness host','Board access'):''}</div>`
  body.querySelectorAll('.row').forEach(b=>b.onclick=()=>sample(b.dataset.do.split(':')[1]).catch(fail))
 }else{
  body.innerHTML='<p>Point your camera at the device code.</p><video autoplay muted playsinline></video>'
  const close=()=>dialog.close()
  document.addEventListener('visibilitychange',()=>{if(document.hidden)close()},{signal})
  try{const code=await cameraCode(body.querySelector('video'),signal,origin);if(code)await inspect(code)}
  catch{report('Camera unavailable. Check camera permission and try again.')}
 }
}
