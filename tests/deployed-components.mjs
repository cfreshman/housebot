// Exercise the shipping modules in isolation. The read-only test cases never
// contact a live user account and cannot request, place or answer a real call.
import {pathToFileURL} from 'node:url'
import assert from 'node:assert/strict'
import {resolve,join,sep} from 'node:path'
import {mkdir} from 'node:fs/promises'
const site=resolve(process.argv[2])
const {chromium}=await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE))
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,headless:true})
const out=process.env.TEST_CAPTURE
if(out)await mkdir(out,{recursive:true})
try{
 for(const phone of [true,false]){
  const p=await browser.newPage({viewport:phone?{width:393,height:793}:{width:1440,height:960},isMobile:phone,hasTouch:phone,deviceScaleFactor:phone?3:1})
  const cdp=await p.context().newCDPSession(p)
  if(phone)await cdp.send('Emulation.setSafeAreaInsetsOverride',{insets:{top:59,bottom:34,left:0,right:0}})
  await p.route('**/*',r=>{
   const u=new URL(r.request().url())
   if(u.origin!=='https://test.invalid')return r.abort()
   const rel=u.pathname==='/housebot/'?'public/housebot/index.html':'public'+u.pathname
   const f=resolve(site,rel)
   if(!f.startsWith(site+sep))return r.abort()
   if(rel==='public/housebot/app.mjs')return r.fulfill({body:'',contentType:'text/javascript'})
   return r.fulfill({path:f,contentType:f.endsWith('.mjs')?'text/javascript':undefined}).catch(()=>r.abort())
  })
  await p.goto('https://test.invalid/housebot/')
  const mark=phone?'phone':'desktop'
  const capture=async name=>{await p.waitForTimeout(330);if(out)await p.screenshot({path:join(out,mark+'-'+name+'.png'),scale:'css'})}
  const basic=await p.evaluate(async()=>{
    await document.fonts.ready
    const ui=await import('/housebot-layout.mjs')
    const {mountCalls}=await import('/housebot/calls-view.mjs')
    const {mountGuestOwnerSettings}=await import('/housebot/guest-owner-settings.mjs')
    const {mountIntercomAudioSettings}=await import('/housebot/intercom/intercom-owner-audio-settings.mjs')
    const get=id=>document.getElementById(id)
    const views=get('views'),prefs=get('pane-settings'),hist=get('pane-history')
    document.documentElement.dataset.hbStandalonePhone='true'
    views.hidden=false
    get('gate').hidden=true
    get('shell').dataset.currentView='settings'
    get('title').textContent='Settings'
    prefs.hidden=false
    const device=ui.group(prefs,'section','owner-settings-tools')
    const actions=ui.group(device,'div','device-actions')
    const pair=ui.group(actions,'button','settings-row');pair.id='pairSensor';pair.textContent='Pair device'
    ui.group(actions,'button','settings-row').textContent='iPad mode'
    const calls=[]
    const request=async op=>{
      calls.push(op)
      if(op==='guest.owner.presets')return [{id:'full-trust',capabilities:[]}]
      if(op==='intercom.owner.settings.get')return {preferences:{policy:'call-only',denoise:false}}
      if(op==='intercom.owner.host-video.get')return {mode:'face'}
      if(op==='intercom.owner.calls.list')return [{id:'fixture-call-one',caller:'fixture-call-one',durationMs:79400,kind:'video',connected:Date.UTC(2026,11,3),recording:false},{id:'fixture-call-two',durationMs:95000,connected:Date.UTC(2026,10,5),recording:true,sides:[{side:'room',samples:960}]}]
      if(op.includes('guest.owner.'))return []
      throw Error('Unexpected operation')
    }
    const guest=mountGuestOwnerSettings(prefs,{request}),audio=mountIntercomAudioSettings(prefs,{request})
    ui.arrangePreferences(prefs)
    await Promise.all([guest.ready,audio.ready])
    const segmented=prefs.querySelector('[aria-label="Host video"]')
    const size=segmented.getBoundingClientRect()
    window.testUI={get,views,prefs,hist,request,mountCalls,ui,calls}
    return {size:size.height,segmented:segmented.querySelectorAll('button').length,overflow:prefs.scrollWidth-prefs.clientWidth,
      widths:[...segmented.children].map(x=>x.scrollWidth-x.clientWidth),cards:prefs.querySelectorAll('.hb-preferences>.hb-card').length}
  })
  await capture('preferences')
  console.log('Settings',mark,basic)
  assert.ok(basic.widths.every(n=>n<=1));assert.equal(basic.cards,3);assert.equal(basic.segmented,3);assert.ok(basic.size<=46&&basic.overflow<=1)
  const rows=await p.evaluate(async()=>{
   const {get,prefs,hist,mountCalls,request,calls}=window.testUI
   prefs.hidden=true;hist.hidden=false;get('shell').dataset.currentView='history';get('title').textContent='Calls'
   const h=mountCalls(hist,{request});await h.ready
   const buttons=hist.querySelectorAll('.calls-row')
   const names=hist.innerText,layout=[...buttons].map(b=>[b.offsetHeight,b.offsetWidth,b.scrollWidth,getComputedStyle(b).backgroundColor])
   buttons[0].click()
   if(!hist.querySelector('audio').hidden||calls.includes('intercom.owner.calls.audio'))throw Error('Unrecorded call offered playback')
   hist.querySelector('.calls-detail button').click()
   const before=calls.length
   h.hide();h.show()
   return {count:buttons.length,layout,refresh:calls.length-before,noise:/fixture|Archive|Updated/.test(names),play:hist.querySelectorAll('.recording').length}
  })
  await capture('calls')
  console.log('Calls',mark,rows)
  assert.equal(rows.count,2);assert.equal(rows.play,1);assert.equal(rows.refresh,0);assert.equal(rows.noise,false)
  assert(rows.layout.every(r=>r[0]>=44&&r[0]<=75&&r[2]<=r[1]&&r[3]==='rgb(0, 0, 0)'))
  await p.close()
 }
}finally{await browser.close()}
