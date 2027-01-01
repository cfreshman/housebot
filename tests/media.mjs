// Exercise original adapters in a browser without any underlying physical source.
import {pathToFileURL,fileURLToPath} from 'node:url'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
const {chromium}=await import(process.env.PLAYWRIGHT_MODULE?pathToFileURL(process.env.PLAYWRIGHT_MODULE):'playwright-core')
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined,headless:true})
try {
 const p=await browser.newPage()
 const files=new Map(['/housebot-media.mjs','/intercom/intercom-stem.worklet.js'].map(k=>[k,fileURLToPath(new URL('../packages/media'+k,import.meta.url))]))
 await p.route('**/*',r=>{
  const u=new URL(r.request().url())
  if(u.origin!=='https://media.invalid')return r.abort()
  if(files.has(u.pathname))return r.fulfill({path:files.get(u.pathname),contentType:'text/javascript'})
  if(u.pathname==='/')return r.fulfill({contentType:'text/html',body:'<img hidden>'})
  return r.abort()
 })
 await p.goto('https://media.invalid/')
 const source=await readFile(files.get('/intercom/intercom-stem.worklet.js'),'utf8')
 const result=await p.evaluate(async worklet=>{
  const {attachSampledCamera}=await import('/housebot-media.mjs')
  const c=document.createElement('canvas');c.width=160;c.height=90
  c.getContext('2d').fillRect(12,10,50,20)
  const jpeg=c.toDataURL('image/jpeg').split(',')[1]
  const bytes=Uint8Array.from(atob(jpeg),s=>s.charCodeAt(0))
  const sha256=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),x=>x.toString(16).padStart(2,'0')).join('')
  let closed=false,calls=0
  const device={request:async(op,x)=>{
    if(op!=='camera.snapshot'||x.camera!=='camera-sample')throw Error('Unexpected request')
    return {jpeg,sha256,observedAt:Date.now(),frameVersion:++calls}
   },close:()=>closed=true}
  const img=document.querySelector('img')
  const adapter=await new Promise(ok=>{const feed=attachSampledCamera(img,device,'camera-sample',v=>{if(v.startsWith('Live'))ok(feed)})})
  await img.decode()
  const size=[img.naturalWidth,img.naturalHeight]
  adapter.close()
  const audio=new OfflineAudioContext(2,3072,48000)
  const url=URL.createObjectURL(new Blob([worklet],{type:'text/javascript'}))
  await audio.audioWorklet.addModule(url)
  URL.revokeObjectURL(url)
  const tap=new AudioWorkletNode(audio,'hb-intercom-stem',{outputChannelCount:[2]})
  const samples=audio.createBuffer(2,3072,48000)
  samples.getChannelData(0)[200]=.25
  samples.getChannelData(1)[2097]=-.5
  const input=audio.createBufferSource()
  input.buffer=samples
  const rows=[]
  const complete=new Promise(resolve=>tap.port.onmessage=e=>{rows.push(e.data);if(rows.length===3)resolve()})
  input.connect(tap).connect(audio.destination);input.start()
  await audio.startRendering()
  await Promise.race([complete,new Promise((_,no)=>setTimeout(()=>no(Error('Missing worklet receipt')),2500))])
  return {size,closed:closed&&img.hidden,blocks:rows.map(x=>[x.sequence,x.startFrame,x.frames,x.channels,x.rate]),
   values:[new Float32Array(rows[0].pcm)[400],new Float32Array(rows[2].pcm)[99]]}
 },source)
 assert.deepEqual(result.size,[160,90]);assert(result.closed)
 assert.deepEqual(result.blocks,[0,1,2].map(i=>[i,i*1024,1024,2,48000]))
 assert.deepEqual(result.values,[.25,-.5])
 console.log('PASS original browser snapshot decode/close and 3072 stereo worklet frames at 48 kHz')
}finally{await browser.close()}
