// Disposable home. The test also runs from the minimum export with both harness directories absent.
import {initialize} from '../tools/bootstrap.mjs'
import {serve} from '../tools/service.mjs'
import {identity} from '../packages/wire/identity.mjs'
import {prepareDisplay} from '../packages/enrollment/display.mjs'
import {connect} from '../apps/housebot/client.mjs'
import {mkdtemp,rm,readFile,writeFile} from 'node:fs/promises'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {createServer} from 'node:net'
import assert from 'node:assert/strict'
const directory=await mkdtemp(join(tmpdir(),'housebot-clean-'))
let server
try {
 const socket=createServer()
 await new Promise(done=>socket.listen(0,'127.0.0.1',done))
 const port=socket.address().port
 await new Promise(done=>socket.close(done))
 const origin='http://127.0.0.1:'+port
 await initialize(directory,origin,port)
 await assert.rejects(initialize(directory,origin,port),{code:'EEXIST'})
 server=await serve({folder:directory})
 const send=async(path,body)=>{
   const r=await fetch(origin+'/api/'+path,{method:'POST',headers:{origin,'Content-Type':'application/json'},body:JSON.stringify(body)})
   if(!r.ok)throw Error('Not admitted')
   return r.json()
 }
 const owner=await identity(),qr=await server.ownerQR(),grant=new URL(qr.url).hash.slice(6)
 const ticket={type:'pair',grant,pk:owner.pk}
 const auth=await send('admit',ticket)
 await assert.rejects(send('admit',ticket))
 const app=connect((op,input)=>send('owner',{auth,op,input}),origin)
 const screen=await prepareDisplay(origin)
 let record
 const waiting=screen.connect(d=>send('admit',d),r=>record=r,async r=>send('device',{
  auth:{viewerId:r.viewerId,credential:r.credential},op:'register',
  input:{name:'Hall microphone',caps:Array.from({length:12},(_,i)=>({kind:'microphone',key:'microphone-'+i}))}}))
 const match=await app.inspect(screen.url)
 assert.equal(match.status,'waiting')
 assert.deepEqual(await app.list(),[])
 assert.equal((await app.approve(match)).status,'approved')
 const onboarded=await waiting
 assert.deepEqual(await app.list(),[onboarded])
 assert.equal(onboarded.capabilities.length,12)
 assert.equal(onboarded.capabilities[0].kind,'microphone')
 assert.equal(onboarded.capabilities[0].formatVerified,false)
 await assert.rejects(send('owner',{auth:{viewerId:record.viewerId,credential:record.credential},op:'devices.list'}))
 assert.equal((await fetch(origin+'/harness/')).status,404)
 await server.close()
 server=await serve({folder:directory})
 assert.deepEqual(await app.list(),[onboarded])
 const phone=await send('device',{auth:{viewerId:record.viewerId,credential:record.credential},op:'read'})
 assert.equal(phone.id,onboarded.id)
 assert.equal(phone.name,'Hall microphone')
 assert.equal(phone.roomHint,null)
 assert.equal(phone.geometry,null)
 const renamed=await app.edit(phone.id,{name:'New name'})
 assert.equal(renamed.geometry,null)
 assert.equal(renamed.roomHint,null)
 console.log('PASS fresh private home, owner bootstrap, QR, browser microphone, role check, no harness, durable restart')
} finally {
 if(server)await server.close()
 await rm(directory,{recursive:true,force:true})
}
