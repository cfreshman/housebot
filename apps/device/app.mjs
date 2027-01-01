import {prepareDisplay,drawCode} from '../../packages/enrollment/display.mjs'
import {post,record} from '../../packages/enrollment/http.mjs'
import {esc,btn,field,submit,badge} from '../../packages/ui/components.mjs'
const main=document.querySelector('main')
const store='housebotIpadSensorDeviceV2'
const storage=value=>record(value,store)
import {discover as capabilities} from '../../packages/devices/browser/discovery.mjs'
async function connected(record) {
 const devices=await capabilities()
 const get=(op,input)=>post('/api/device',{op,input,auth:record})
 const current=await get('read',{})
 if(current.configured){
  const info=await post('/api/info',{})
  main.innerHTML=`<div class="setup stack">${badge('Paired')}<h1>${esc(current.name)}</h1>${current.roomHint?'<p>'+esc(current.roomHint)+'</p>':''}
    <p>${esc(current.capabilities.map(x=>x.kind).join(' · '))}</p>
    <div id="publish"><p>Registered. No media is being captured.</p></div></div>`
  if(info.browserMedia){
    const {publishControls}=await import('./publish.mjs')
    await publishControls(main.querySelector('#publish'),await storage(),current.capabilities)
  }
  return
 }
 main.innerHTML=`<form class="stack setup"><h1>Set up this device</h1>${field('name','Device name','',true)}${field('roomHint','Room hint (optional)')}
 <h3>Available in this browser</h3>${devices.map(({kind,key})=>`<label class="line"><input type="checkbox" name="${key}" checked>${esc(key.endsWith("-main")?kind:key)}</label>`).join('')}
 <p>Only capabilities reported by this browser are shown. Saving does not start capture.</p>${submit('Finish setup')}<p role="alert"></p></form>`
 main.querySelector('form').onsubmit=async e=>{
  e.preventDefault()
  const values=Object.fromEntries(new FormData(e.target))
  try{
    const caps=devices.filter(d=>values[d.key])
    if(!caps.length)throw Error('Choose at least one capability')
    await get('register',{name:values.name,...(values.roomHint?.trim()?{roomHint:values.roomHint.trim()}:{}),caps})
    await connected(record)
  }catch(e){main.querySelector('[role=alert]').textContent=e.message}
 }
}
async function run(){
 const saved=await storage()
 if(saved)return connected({viewerId:saved.viewerId,credential:saved.credential})
 const info=await post('/api/info',{})
 if(info.preview){main.textContent='Use Pair device inside the preview to choose a sample screen.';return}
 const screen=await prepareDisplay(location.origin)
 main.innerHTML=`<div class="stack setup"><h1>Pair this device</h1><p>In housebot or housebot harness, choose Pair device and scan this code.</p><canvas class="qr"></canvas>
 <div class="tag">${esc(screen.url.split('=').pop().slice(0,6))}</div><p role="status">Waiting for approval</p></div>`
 const colors=getComputedStyle(document.body)
 drawCode(document.querySelector('canvas'),screen.url,colors.getPropertyValue('--background'),colors.getPropertyValue('--paper'))
 while(Date.now()<screen.expiresAt){
  const result=await screen.connect(payload=>post('/api/admit',payload),storage,async rec=>{await connected({viewerId:rec.viewerId,credential:rec.credential});return true})
  if(result)return
  await new Promise(done=>setTimeout(done,150))
 }
 main.innerHTML='<div class="blank"><h2>Code expired</h2><a class="button" href="./">Refresh code</a></div>'
}
run().catch(e=>main.textContent=e.message)
