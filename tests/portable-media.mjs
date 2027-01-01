// An isolated home and browser media devices backed exclusively by operator-supplied
// test files. Neither camera nor microphone access reaches a physical endpoint.
import assert from 'node:assert/strict'
import {join,resolve} from 'node:path'
import {mkdtemp,readFile,readdir,mkdir,stat} from 'node:fs/promises'
import {createServer} from 'node:net'
import {tmpdir} from 'node:os'
import {pathToFileURL} from 'node:url'
import {initialize} from '../tools/bootstrap.mjs'
import {serve} from '../tools/service.mjs'

const {chromium}=await import(process.env.PLAYWRIGHT_MODULE?pathToFileURL(process.env.PLAYWRIGHT_MODULE):'playwright-core')
const env=process.env
const {MEDIA_PYTHON,SCAN_Y4M,CAMERA_Y4M,PROOF_DIR}=env
if(!MEDIA_PYTHON||!SCAN_Y4M||!CAMERA_Y4M||!PROOF_DIR)throw Error('Supply the media Python, scan and held-out test inputs and a disposable proof directory.')
for(const f of [SCAN_Y4M,CAMERA_Y4M])assert((await stat(f)).isFile()&&f.endsWith('.y4m'))
await mkdir(PROOF_DIR,{recursive:true})
const base=await mkdtemp(join(PROOF_DIR,'run-')),folder=join(base,'home')
console.log('Private test directory',base)
const socket=createServer()
await new Promise(done=>socket.listen(0,'127.0.0.1',done))
const port=socket.address().port
await new Promise(done=>socket.close(done))
const origin='http://127.0.0.1:'+port
await initialize(folder,origin,port,MEDIA_PYTHON)
const home=await serve({folder})
const browsers=[],errors=[]
const wait=ms=>new Promise(ok=>setTimeout(ok,ms))
async function endpoint(file,mobile){
 const b=await chromium.launch({headless:true,executablePath:env.CHROMIUM_PATH||undefined,
  args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--use-file-for-fake-video-capture='+resolve(file),
     '--disable-background-networking','--mute-audio','--disable-gpu']})
 browsers.push(b)
 const p=await b.newPage({viewport:mobile?{width:393,height:793}:{width:1366,height:840},deviceScaleFactor:mobile?3:1,
  isMobile:mobile,hasTouch:mobile,reducedMotion:'reduce'})
 p.on('pageerror',e=>{errors.push(e.message);console.error(e.message)})
 p.on('response',response=>{if(response.status()>=400)console.log('HTTP',response.status(),new URL(response.url()).pathname)})
 p.setDefaultTimeout(20000)
 return p
}
const owner=await endpoint(SCAN_Y4M,true)
const sensor=await endpoint(CAMERA_Y4M,false)
const tap=async op=>owner.locator('[data-do="'+op+'"]').first().tap()
const snap=async (p,name)=>{await p.waitForTimeout(550);await p.screenshot({path:join(base,name+'.png'),scale:'css'})}
try{
 const ticket=await home.ownerQR()
 await owner.goto(ticket.url)
 await owner.getByText('Open room capture',{exact:true}).waitFor()
 await snap(owner,'first-use')
 await tap('roomScan')
 await owner.getByText('Start capture',{exact:true}).waitFor()
 await snap(owner,'scan')
 await owner.locator('#action').tap()
 await owner.getByText('Stop and save',{exact:true}).waitFor()
 console.log('Original phone capture running')
 await wait(Number(env.SCAN_TIME_MS||16200))
 await owner.locator('#action').tap()
 await owner.getByText('Saved on your home server',{exact:true}).waitFor({timeout:90000})
 await snap(owner,'saved')
 await owner.locator('#close').tap()
 const id=(await readdir(join(folder,'scans'))).find(x=>x.length===36)
 const scan=join(folder,'scans',id)
 const session=JSON.parse(await readFile(join(scan,'session.json')))
 assert.equal(session.phase,'saved');assert(session.bytes>0)
 console.log('Complete scan bytes',session.bytes,'packets',session.next)
 let phase='',result
 const until=Date.now()+Number(env.MAP_TEST_TIMEOUT_MS||1200000)
 do{
  try{result=JSON.parse(await readFile(join(scan,'reconstruction/process.json')))}catch(e){if(e.code!=='ENOENT')throw e}
  if(result&&phase!==result.phase){phase=result.phase;console.log('Map phase',phase,'views',result.views)}
  if(['candidate','failed','insufficient-views','no-reconstruction'].includes(phase))break
  await wait(2000)
 }while(Date.now()<until)
 if(!env.ALLOW_INSUFFICIENT)assert.equal(phase,'candidate')
 else assert.notEqual(phase,'failed')
 if(result.model)console.log('Model',result.model.registered,result.model.points,result.model.errorPx)
 await owner.reload()
 if(result.model)await owner.locator('#cloud').waitFor()
 await snap(owner,'map')
 await sensor.goto(origin+'/device/')
 await sensor.locator('canvas.qr').waitFor()
 const raw=await sensor.evaluate(async()=>{
   const {decodeFrame}=await import('/packages/enrollment/scanner.mjs')
   return decodeFrame(document.querySelector('canvas'))
 })
 assert(raw.startsWith(origin+'/housebot/#device='))
 await owner.goto(origin+'/housebot/#devices')
 await owner.reload()
 await owner.goto('about:blank')
 await owner.goto(raw)
 await owner.locator('[data-do=approve]').tap()
 await sensor.locator('[name=name]').fill('Test endpoint')
 assert.equal(await sensor.locator('[name=roomHint]').inputValue(),'')
 await sensor.locator('[type=submit]').click()
 await owner.locator('dialog[open] [data-do="close"]').last().tap()
 await sensor.getByText('Start camera',{exact:true}).first().click()
 await sensor.locator('#publish section').filter({hasText:'camera-main'}).getByText(/Received/).waitFor()
 console.log('Encrypted camera receipt')
 await sensor.getByText('Start microphone',{exact:true}).first().click()
 await sensor.locator('#publish section').filter({hasText:'microphone-main'}).getByText(/Received/).waitFor()
 console.log('Encrypted microphone receipt')
 await owner.goto(origin+'/housebot/#inputs')
 await owner.locator('[id^="preview-"]').first().waitFor()
 await owner.waitForFunction(()=>document.querySelector('[id^="preview-"]')?.naturalWidth>0)
 await owner.getByText(/RMS/).first().waitFor()
 await snap(owner,'receipts')
 await tap('go:cameras')
 await owner.waitForFunction(()=>document.querySelector('#stream img')?.naturalWidth>0)
 await snap(owner,'camera')
 await sensor.getByText('Stop microphone',{exact:true}).first().click()
 await sensor.getByText('Stop camera',{exact:true}).first().click()
 await owner.reload()
 await owner.getByText('No media session open',{exact:true}).waitFor()
 assert.deepEqual(errors,[])
 console.log('PASS capture, processing, registration without location, camera, microphone, preview and stop')
}catch(e){
 console.log('Failure context',await owner.locator('body').innerText().catch(()=>''),await sensor.locator('body').innerText().catch(()=>''))
 const status=await owner.locator('#head').textContent({timeout:300}).catch(()=>null)
 if(status)console.log('Capture',status,await owner.locator('#desc').textContent())
 throw e
}finally{
 for(const b of browsers)await b.close()
 await home.close()
}
