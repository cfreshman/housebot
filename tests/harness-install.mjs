// Fresh installation, no optional modules, external accounts, imported profiles or native controllers.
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

const directory=await mkdtemp(join(tmpdir(),'housebot-harness-install-'))
const uuid=()=>crypto.randomUUID()
let server
try{
 const socket=createServer()
 await new Promise(done=>socket.listen(0,'127.0.0.1',done))
 const port=socket.address().port
 await new Promise(done=>socket.close(done))
 const origin='http://127.0.0.1:'+port
 const config=await initialize(directory,origin,port)
 const configFile=join(directory,'home.json'),registry=join(directory,'grants.json')
 const restart=async enabled=>{
  if(server)await server.close()
  await writeFile(configFile,JSON.stringify({...config,harness:enabled}))
  server=await serve({folder:directory})
 }
 await restart(false)
 const send=async(path,data)=>{
  const response=await fetch(origin+'/api/'+path,{method:'POST',headers:{origin,'Content-Type':'application/json'},body:JSON.stringify(data)})
  if(!response.ok)throw Error('Not authorized')
  return response.json()
 }
 const invite=await server.ownerQR(),person=await identity()
 const auth=await send('admit',{type:'pair',pk:person.pk,grant:new URL(invite.url).hash.slice(6)})
 const work=async(operation,args={},who=auth)=>{
  const {result,error}=await send('owner',{auth:who,op:'harness.workspace',input:{operation,args}})
  if(error)throw Error(error)
  return result
 }
 await assert.rejects(work('board'))
 const home=connect((op,input)=>send('owner',{auth,op,input}),origin)
 const screen=await prepareDisplay(origin)
 let sensor
 const waiting=screen.connect(d=>send('admit',d),r=>sensor={viewerId:r.viewerId,credential:r.credential},()=>send('device',{
   auth:sensor,op:'register',input:{name:'Reference mic',location:'Studio',caps:[{kind:'microphone',key:'microphone-main'}]}}))
 const approval=await home.inspect(screen.url)
 assert.equal((await home.approve(approval)).status,'approved')
 const microphone=await waiting
 const before=await readFile(registry)
 await restart(true)
 assert.deepEqual(await home.list(),[microphone])
 await assert.rejects(work('board',{},sensor))
 await assert.rejects(work('settings',{},null))
 await assert.rejects(work('message',{thread:'agent',id:uuid(),body:'Sample',send:true}))
 await work('message',{thread:'local',id:uuid(),body:'Check the projection'})
 const project=await work('project_create',{title:'Checks',requestKey:uuid()})
 const id=uuid()
 await work('board.save',{id,kind:'card',version:0,title:'Recheck clocks',priority:75})
 const note={id:uuid(),table:'table',title:'One',kind:'note',body:'Generated material',x:0,y:0,z:1,width:200,height:125,revision:1}
 await work('table.save',{item:note,base:0,key:uuid()})
 const settings=await work('settings')
 await work('settings.save',{...settings,displayName:'Workspace owner',defaultView:'projects'})
 await restart(false)
 assert.deepEqual(await home.list(),[microphone])
 await assert.rejects(work('board'))
 await restart(true)
 assert.equal((await work('settings')).displayName,'Workspace owner')
 assert.equal((await work('chat')).entries.length,1)
 assert.equal((await work('board')).cards[0].id,id)
 assert.equal((await work('table')).items[0].id,note.id)
 assert.equal((await work('project_list')).items[0].project,project.project)
 assert.deepEqual(before,await readFile(registry))
 console.log('PASS standalone harness enabled, disabled and enabled again. Same grants and device. Local work preserved, external delivery absent.')
}finally{await server?.close();await rm(directory,{recursive:true,force:true})}
