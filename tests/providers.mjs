// Read the installed projection only when the operator supplies explicit private locations.
// No captures, recordings, agent messages, live calls or screenshots in installed mode.
import {parseArgs} from 'node:util'
import {pathToFileURL} from 'node:url'
import {join} from 'node:path'
import {mkdtemp,readFile,writeFile,rm,mkdir} from 'node:fs/promises'
import {createServer} from 'node:net'
import {tmpdir} from 'node:os'
import assert from 'node:assert/strict'
import {initialize} from '../tools/bootstrap.mjs'
import {serve} from '../tools/service.mjs'
import {wireFixture} from './fixtures/owner-wire.mjs'
import {displayRoom} from '../services/providers/installed.mjs'

const {values:options}=parseArgs({options:{station:{type:'string'},intercom:{type:'string'},controller:{type:'string'},video:{type:'boolean'}}})
const installed=!!(options.station||options.intercom||options.controller)
if(installed&&options.video)throw Error('Video is a generated-only test')
if(installed&&!(options.station&&options.intercom&&options.controller))throw Error('Supply all three installed locations or use the generated fixture')
const {chromium}=await import(process.env.PLAYWRIGHT_MODULE?pathToFileURL(process.env.PLAYWRIGHT_MODULE):'playwright-core')
const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||undefined,args:['--disable-background-networking','--mute-audio']})
const folder=await mkdtemp(join(tmpdir(),'housebot-providers-'))
let server,wire
try{
 const listener=createServer()
 await new Promise(ok=>listener.listen(0,'127.0.0.1',ok))
 const port=listener.address().port, origin='http://127.0.0.1:'+port
 await new Promise(ok=>listener.close(ok))
 const config=await initialize(folder,origin,port)
 config.harness=true
 if(installed)config.providers={stationOrigin:options.station,intercomOrigin:options.intercom,controllerFile:options.controller}
 await writeFile(join(folder,'home.json'),JSON.stringify(config))
 if(!installed){
   const blank=await browser.newPage()
   const jpeg=await blank.evaluate(()=>{const c=document.createElement('canvas');c.width=160;c.height=90;const g=c.getContext('2d')
    for(let i=0;i<8;i++){g.fillStyle='hsl('+i*45+',65%,55%)';g.fillRect(i*20,0,20,90)}
    return c.toDataURL('image/jpeg').split(',')[1]})
   await blank.close()
   const staged=process.env.HOUSEBOT_STAGE
   const modules=staged?await (await import('./fixtures/assembled.mjs')).load(staged):{}
   wire=await wireFixture(jpeg,options.video,modules)
   const inventory=await wire.request({op:'owner.shared.inventory',input:{}})
   assert.equal(inventory.capabilities.length,1)
   const projection=await wire.request({op:'owner.shared.read',input:{op:'map.live.read',resource:'home-room',action:'map'}})
   assert.equal(projection.floor[0].length,6)
   const room=displayRoom(await wire.request({op:'room'}))
   assert(!JSON.stringify(room).includes('frameSketch'))
 }
 server=await serve({folder,adapters:wire?.adapters})
 const errors=[]
 const run=async(mobile,motion)=>{
  const c=await browser.newContext({viewport:mobile?{width:393,height:793}:{width:1440,height:960},deviceScaleFactor:mobile?3:1,isMobile:mobile,hasTouch:mobile,reducedMotion:motion})
  const p=await c.newPage()
  p.setDefaultTimeout(installed?60000:10000)
  await p.route('**/*',r=>new URL(r.request().url()).origin===origin?r.continue():r.abort())
  p.on('pageerror',e=>errors.push(e.name))
  const owner=await server.ownerQR()
  await p.goto(owner.url)
  async function check(name,selector){
    await p.locator(selector).first().waitFor()
    await p.waitForTimeout(500)
    const result=await p.evaluate(()=>({overflow:document.documentElement.scrollWidth>innerWidth,
      sample:document.querySelector('main').innerText.includes('Sample home'),
      motion:getComputedStyle(document.querySelector('.enter')).animationDuration}))
    assert.deepEqual(result,{overflow:false,sample:false,motion:'0.4s'})
    if(!installed&&process.env.SCREENSHOTS&&motion==='reduce'){
      await mkdir(process.env.SCREENSHOTS,{recursive:true})
      await p.screenshot({timeout:30000,path:join(process.env.SCREENSHOTS,(mobile?'mobile':'desktop')+'-provider-'+name+'.png')})
    }
    console.log('OK',name,await p.locator(selector).count(),mobile?'touch':'desktop',motion)
  }
  const tap=async op=>{
    const b=p.locator('[data-do="'+op+'"]').first()
    if(mobile)await b.tap();else await b.click()
  }
  await check('room','.measured svg polygon')
  if(!installed)assert.equal(await p.locator('.frustum').count(),1)
  else console.log('Station has projected samples:',await p.locator('.sparse').evaluate(e=>!!e.getAttribute('d')))
  await tap('measuredTurn')
  await p.locator('.measured svg polygon').waitFor()
  await tap('go:station')
  await check('station','.metric')
  if(installed){
    await tap('go:more')
    await tap('go:stats')
    await check('activity','#eventType')
    await tap('go:more')
  }
  await tap('go:sensors')
  await check('sensors','[data-do^="sensorDetail:"]')
  await tap('sensorDetail:0');await p.locator('dialog[open]').waitFor();await tap('close')
  await tap('go:cameras')
  await check('cameras','[data-do^="cameraPick:"]')
  if(!installed)await p.waitForFunction(()=>document.querySelector('#stream img')?.naturalWidth===160)
  else assert.equal(await p.locator('#stream img:not([hidden]),#stream video:not([hidden])').count(),0)
  if(options.video){
   await tap('cameraPick:1')
   await p.waitForFunction(()=>{const v=document.querySelector('#stream video');return v?.videoWidth===320&&v.currentTime>0})
   await check('video','#stream video:not([hidden])')
  }
  await tap('go:intercom')
  await check('intercom','.badge')
  if(!installed&&wire.calls[0].state==='requested'){
   await tap('callView:pending:0');await tap('decide:accept:0')
   await tap('callView:active:0');await tap('decide:end:0')
   await p.locator('.section').filter({hasText:'No active participants'}).waitFor()
   assert.equal(wire.calls[0].state,'ended')
  }
  await p.goto(origin+'/harness/')
  await check('agents','.person')
  if(!installed){
    assert.equal(await p.locator('.focus > h2').textContent(),'Mariner')
  }else{
    await tap('go:more')
    await tap('go:settings')
    await tap('go:health')
    await check('health','.metric')
  }
  await c.close()
 }
 if(installed)await run(true,'reduce')
 else for(const mobile of [true,false])for(const motion of ['reduce','no-preference'])await run(mobile,motion)
 assert.deepEqual(errors,[])
 if(wire){
  assert(wire.operations.includes('camera.snapshot'))
  assert.equal(wire.operations.filter(x=>x==='intercom.owner.decision').length,1)
  assert.equal(wire.operations.filter(x=>x==='intercom.owner.end').length,1)
   if(options.video){
    assert.equal(wire.operations.filter(x=>x==='camera.stream.open').length,4)
    assert.equal(wire.operations.filter(x=>x==='camera.stream.close').length,4)
   }
 }
 console.log('PASS',installed?'installed providers, metadata only':'original authenticated publisher and owner WebSocket lane with generated records')
}finally{
 await browser.close();await server?.close();await wire?.close()
 await rm(folder,{recursive:true,force:true})
}
