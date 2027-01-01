// Test the exact HTTP, grant, encrypted framing and decoded sample paths using a selected test JPEG.
// Optional SCAN_SAMPLE points only to a previously generated disposable reconstruction.
import assert from 'node:assert/strict'
import {initialize} from '../tools/bootstrap.mjs'
import {serve} from '../tools/service.mjs'
import {identity,channel,encode,decode} from '../packages/wire/identity.mjs'
import {prepareDisplay} from '../packages/enrollment/display.mjs'
import {openFrame,sealFrame} from '../packages/devices/browser/sensor-protocol.mjs'
import {connect} from '../apps/housebot/client.mjs'
import {createServer} from 'node:net'
import {createHash} from 'node:crypto'
import {mkdtemp,mkdir,readFile,rm,cp} from 'node:fs/promises'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {execFileSync} from 'node:child_process'

const {MEDIA_PYTHON,TEST_JPEG,SCAN_SAMPLE}=process.env
if(!MEDIA_PYTHON||!TEST_JPEG)throw Error('Select a media Python environment and an authorized JPEG test file.')
const root=await mkdtemp(join(tmpdir(),'housebot-ingress-'))
const sha=buf=>createHash('sha256').update(buf).digest('hex')
const file=await readFile(TEST_JPEG)
const [width,height]=JSON.parse(execFileSync(MEDIA_PYTHON,['-B','-c','from PIL import Image;import sys,json;print(json.dumps(Image.open(sys.argv[1]).size))',TEST_JPEG],{windowsHide:true}))
const socket=createServer()
await new Promise(ok=>socket.listen(0,'127.0.0.1',ok))
const port=socket.address().port
await new Promise(ok=>socket.close(ok))
const origin='http://127.0.0.1:'+port
let service
try{
 await initialize(root,origin,port,MEDIA_PYTHON)
 if(SCAN_SAMPLE){
   const doc=JSON.parse(await readFile(join(SCAN_SAMPLE,'session.json')))
   assert.equal(doc.phase,'saved')
   assert.match(doc.id,/^[a-f0-9-]{36}$/)
   const dest=join(root,'scans',doc.id)
   await mkdir(dest,{recursive:true})
   for(const item of ['session.json','reconstruction/process.json','reconstruction/points.ndjson',
      'reconstruction/sfm/exports','reconstruction/sfm/database.db'])await cp(join(SCAN_SAMPLE,item),join(dest,item),{recursive:true})
 }
 service=await serve({folder:root})
 async function call(path,data){
   const response=await fetch(origin+'/api/'+path,{method:'POST',headers:{origin,'content-type':'application/json'},body:JSON.stringify(data)})
   if(!response.ok)throw Error('Refused')
   return response.json()
 }
 const primary=await identity(),invitation=await service.ownerQR()
 const auth=await call('admit',{type:'pair',grant:new URL(invitation.url).hash.slice(6),pk:primary.pk})
 const owner=(op,input={})=>call('owner',{auth,op,input}),app=connect(owner,origin)
 const display=await prepareDisplay(origin)
 let device,keys,stream
 const sensor=(op,input)=>call('device',{auth:device,op,input})
 const waiting=display.connect(data=>call('admit',data),async record=>{
   device={credential:record.credential,viewerId:record.viewerId}
   keys=await channel(record,record.desk,'phone',record.viewerId)
 },()=>sensor('register',{name:'Held-out camera',caps:[{kind:'camera',key:'camera-main'},{kind:'microphone',key:'microphone-main'}]}))
 const pending=await app.inspect(display.url)
 assert.equal((await app.approve(pending)).status,'approved')
 const registered=await waiting
 assert.equal(registered.geometry,null)
 const [cam,mic]=registered.capabilities
 const epoch=crypto.randomUUID()
 const submit=async(meta,body)=>{
  const id=crypto.randomUUID()
  const frame=encode(await sealFrame(keys,id,'request',meta,body))
  const answer=await sensor('media.sample',{frame})
  const result=await openFrame(keys,decode(answer.frame),'response','pc')
  assert.equal(result.id,id)
  return result.meta
 }
 const m={type:'sample',sourceId:cam.sourceId,epoch,sequence:0,format:'jpeg',width,height,observedAtMs:Date.now(),monotonicMs:300}
 const receipt=await submit(m,file)
 assert.equal(receipt.sha256,sha(file))
 assert.equal(receipt.measurement.width,width)
 assert.equal((await submit(m,file)).packetId,receipt.packetId)
 await assert.rejects(submit({...m,width:width+1},file))
 const audio=new Float32Array(4800);audio[120]=.25
 const a=await submit({...m,format:'f32le',sourceId:mic.sourceId,sampleTime:0,sampleRate:48000,channels:1,sampleCount:4800},Buffer.from(audio.buffer))
 assert.equal(a.measurement.peak,.25)
 const snap=await owner('provider.read',{view:'media',input:{op:'camera.snapshot',input:{camera:cam.sourceId}}})
 assert.equal(sha(Buffer.from(snap.jpeg,'base64')),receipt.sha256)
 console.log('PASS encrypted JPEG, exact digest, duplicate receipt, rejected metadata mismatch and native 4800-frame PCM sample')
 await assert.rejects(call('owner',{auth:device,op:'browser.inventory',input:{}}))
 if(SCAN_SAMPLE){
   const until=Date.now()+90000
   let assessed
   while(Date.now()<until){
     await new Promise(ok=>setTimeout(ok,500))
     const [host]=await owner('browser.inventory')
     assessed=host.endpoints[0].fit
     if(assessed)break
   }
   assert(assessed?.accepted)
   assert.equal(assessed.imageHash,receipt.sha256)
   assert.equal(assessed.metricVerified,false)
   await submit({...m,sequence:1,monotonicMs:350},file)
   const [live]=await owner('browser.inventory')
   assert.deepEqual(live.endpoints[0].position,assessed.position)
   console.log('PASS visual match in existing model',assessed.testInliers,assessed.testCount,assessed.allTestMedianPx)
 }
 await sensor('media.stop',{sourceId:cam.sourceId})
 await assert.rejects(submit({...m,sequence:2},file))
 await assert.rejects(owner('browser.snapshot',{camera:cam.sourceId}))
 assert.equal((await owner('browser.inventory'))[0].endpoints[0].position,null)
 console.log('PASS sensor cannot read owner inventory, stop removes cached image and pose')
}finally{
 await service?.close()
 await rm(root,{recursive:true,force:true,maxRetries:6,retryDelay:250})
}
