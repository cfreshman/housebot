// Load the deployed media controller and its original inert display mode. This
// tests geometry and controls only and never opens a stream or guest subscription.
import assert from 'node:assert/strict'
import {resolve,join,sep} from 'node:path'
import {pathToFileURL} from 'node:url'
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE))
const site=resolve(process.argv[2]),origin=process.env.APP_ORIGIN
const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH})
try{
 for(const phone of [true,false]){
  const p=await browser.newPage({viewport:phone?{width:393,height:793}:{width:1440,height:960},deviceScaleFactor:phone?3:1,isMobile:phone,hasTouch:phone})
  if(phone)await(await p.context().newCDPSession(p)).send('Emulation.setSafeAreaInsetsOverride',{insets:{top:59,bottom:34,left:0,right:0}})
  const errors=[]
  p.on('pageerror',err=>errors.push(err.name))
  await p.route('**/*',async route=>{
    const url=new URL(route.request().url())
    if(url.origin!==origin||route.request().method()!=='GET')return route.abort()
    if(url.pathname==='/housebot/app.mjs')return route.fulfill({body:'',contentType:'text/javascript'})
    if(url.pathname==='/icons.svg'||url.pathname.startsWith('/housebot/guest/')||url.pathname.startsWith('/housebot/vendor/'))return route.continue()
    const f=resolve(site,'public','.'+(url.pathname==='/housebot/'?'/housebot/index.html':url.pathname))
    if(!f.startsWith(site+sep))return route.abort()
    return route.fulfill({path:f,contentType:f.endsWith('.mjs')?'text/javascript':undefined}).catch(()=>route.abort())
  })
  await p.goto(origin+'/housebot/')
  await p.evaluate(async()=>{
   document.documentElement.dataset.hbStandalonePhone='true'
   const {createRoomCameraView}=await import('/housebot/shared-room-camera.mjs')
   const {group}=await import('/housebot-layout.mjs')
   const get=id=>document.getElementById(id)
   get('views').hidden=false;get('gate').hidden=true
   get('shell').dataset.currentView='room'
   const container=group(get('content'),'section','hb-live-stage')
   const disabled=()=>{throw Error('No provider operation in CSS test')}
   const grant={fixture:true,capabilities:[{op:'map.live.read',resource:'room'},...['a','b','c'].map(resource=>({op:'camera.live.read',resource}))]}
   const view=createRoomCameraView({grant,epoch:1,realRead:disabled,roomClient:disabled,cameraClient:disabled})
   container.append(view.host);view.setView('room')
   window.qa={view,get}
  })
  await p.waitForFunction(()=>getComputedStyle(window.qa.view.host).visibility==='visible')
  for(const tab of ['room','cameras','room']){
   const dims=await p.evaluate(async id=>{
    const {view,get}=window.qa
    get('shell').dataset.currentView=id
    view.setView(id)
    const find=q=>view.host.shadowRoot.querySelector(q)
    await new Promise(done=>requestAnimationFrame(done))
    const info=q=>{const val=find(q),r=val.getBoundingClientRect(),s=getComputedStyle(val);return [Math.round(r.width),Math.round(r.height),s.borderRadius,s.overflow]}
    const play=find('.camera-play-overlay');play.hidden=false
    const sizes={map:info('.splat-room'),card:info('.camera-row-shell'),tile:info('.camera'),overlay:info('.camera-play-overlay'),action:info('.camera-play-pill'),width:document.documentElement.scrollWidth-innerWidth}
    play.hidden=true
    return sizes
   },tab)
   console.log(phone?'phone':'desktop',tab,JSON.stringify(dims))
   assert.equal(dims.width,0)
   if(tab==='room')assert.ok(dims.map[1]>220)
   for(const k of ['card','overlay','tile']){
    assert.equal(dims[k][2],'6px')
    assert.equal(dims[k][3],'hidden')
    assert.ok(dims[k][0]>100&&dims[k][1]>70)
   }
   assert.ok(dims.action[1]>=44&&dims.action[0]<=dims.overlay[0])
  }
  assert.deepEqual(errors,[])
  await p.close()
 }
}finally{await browser.close()}
