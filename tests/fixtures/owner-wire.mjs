// Generated sole owner and ephemeral relay. No private deployment credentials.
import {createServer} from 'node:http'
import {pathToFileURL} from 'node:url'
import {mkdtemp,rm} from 'node:fs/promises'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
import {housebotLane} from '../../services/providers/housebot-lane.mjs'
import {startHousebotPublisher} from '../../services/providers/owner-publisher.mjs'
import {createPairAuthority} from '../../services/enrollment/housebot-pairing.mjs'
import {createOwnerSharedReadProvider} from '../../services/providers/owner-shared-reader.mjs'
import {mapProjection} from '../../services/providers/map-projection.mjs'
import {ownerClient} from '../../packages/providers/owner-client.mjs'
import {identity,channel,random} from '../../packages/wire/identity.mjs'
import {createStationIntercomBridge} from '../../packages/providers/intercom.mjs'
import {createHash} from 'node:crypto'
import {spawn} from 'node:child_process'
import {createCameraStreamProvider} from '../../services/providers/camera-stream.mjs'

export async function wireFixture(jpeg,video=false,modules={}){
 return await mountedFixture(jpeg,video,{
   housebotLane,startHousebotPublisher,createPairAuthority,createOwnerSharedReadProvider,
   mapProjection,createStationIntercomBridge,createCameraStreamProvider,...modules
 })
}
async function mountedFixture(jpeg,video,{housebotLane,startHousebotPublisher,createPairAuthority,
 createOwnerSharedReadProvider,mapProjection,createStationIntercomBridge,createCameraStreamProvider}){
 const {WebSocketServer}=await import(process.env.WS_MODULE?pathToFileURL(process.env.WS_MODULE):'ws')
 const dir=await mkdtemp(join(tmpdir(),'housebot-wire-'))
 const home=crypto.randomUUID(),desk=await identity(),app=await identity()
 const authority=createPairAuthority({owner:()=>home,file:join(dir,'generated.json'),origin:'https://generated.invalid'})
 const invitation=await authority.issue('create',random(32))
 const grant=await authority.admit({type:'pair',pk:app.pk,grant:new URL(invitation.url).hash.slice(6)},desk.pk)
 const ticket=random(32)
 let open=true,admitted=false
 const role={role:'pc',device:home,token:random(32),expires:Date.now()+600000}
 const lane=housebotLane({WebSocketServerImpl:WebSocketServer,allowedOrigins:new Set(),
  authorize:async t=>{if(admitted||t!==ticket)return null;admitted=true;return role},
  paired:async (token,id)=>open&&token===role.token&&id===home?role:null,currentOwner:async()=>open?home:null})
 const server=createServer()
 server.on('upgrade',(req,socket,head)=>{if(!lane.upgrade(req,socket,head))socket.destroy()})
 await new Promise(done=>server.listen(0,'127.0.0.1',done))
 const url='ws://127.0.0.1:'+server.address().port+'/realtime/v1?lane=housebot'
 const calls=[{id:'sample-call',state:'requested',callerName:'Sample visitor',kind:'audio'}]
 const operations=[]
 const stream=video?createCameraStreamProvider({
   ffmpeg:'ffmpeg',enabled:true,nativeIds:['video-fixture'],
   externalStream:async id=>id==='video-fixture'?{rtspPort:0,path:id}:null,
   launch:(exe,_args,options)=>spawn(exe,['-nostdin','-hide_banner','-loglevel','error',
    '-re','-f','lavfi','-i','testsrc2=size=320x180:rate=24','-t','8','-an',
    '-c:v','libx264','-profile:v','baseline','-threads','1','-preset','ultrafast','-tune','zerolatency',
    '-g','12','-movflags','+frag_keyframe+empty_moov+default_base_moof','-frag_duration','250000',
    '-f','mp4','pipe:1'],options)
 }):null
 const hosts=[{id:'one',label:'Studio station',endpoints:[{id:'microphone',kind:'microphone',label:'Desk microphone',status:'registered'}]}]
 const room={available:true,at:Date.now(),room:{floor:{outlines:[[[0,0,0],[7,0,0],[7,0,4],[4,0,4],[4,0,6],[0,0,6]]]},
   walls:[{a:[0,0,0],b:[7,0,0],height:2.4},{a:[7,0,0],b:[7,0,4],height:2.4},{a:[0,0,0],b:[0,0,6],height:2.4}],coordinateFrame:'fixture-1'},
   cameras:[{id:'camera-west',displayName:'West view',status:'live',position:[1,1,1],frustum:{origin:[1,1,1],rays:[[1,.4,-.3],[1,.4,.3],[1,-.4,.3],[1,-.4,-.3]],corners:[0,1,2,3]},registrationStatus:'registered',
    geometryStatus:{state:'valid',validForWorldGeometry:true},feed:{height:90,width:160,transport:'generated',frameSketch:'omit'}}],
   liveCameras:[{id:'camera-west',mode:'preview',ready:true,rate:1,label:'West view'}],sensorHosts:hosts,
   worldGeometry:{totalSources:1,eligibleSources:['camera-west'],positionMode:'single',positionSources:['camera-west'],scaleMode:'unscaled-map'}}
 if(stream){
  room.cameras.push({id:'video-fixture',displayName:'Generated video',status:'live',
    feed:{width:320,height:180,transport:'fMP4 · generated'},registrationStatus:'unlocalized'})
  room.liveCameras.push({id:'video-fixture',mode:'video',ready:true,label:'Generated video'})
 }
 const shared=createOwnerSharedReadProvider({ownerCode:home,activeOwner:()=>open?home:null,authority,
    rawRoom:async()=>room,mapProjection,assets:{manifest(){},chunk(){}},requestOwnerRead:async()=>{},
    listCapabilities:async()=>({capabilities:[{op:'camera.live.read',resource:'camera-west',label:'West view'}]})})
 async function provide(req,ctx){
  const g=await authority.lookup(ctx.viewerId)
  if(!open||!ctx.active()||g?.scope!=='housebot-app'||g.owner!==home)throw Error('Owner required')
  const {op,input}=req
  operations.push(op)
  if(shared.handles(op))return shared.request(req,ctx)
  switch(op){
   case 'room':{
    room.at=Date.now()
    for(const c of room.cameras)c.observedAt=new Date(room.at).toISOString()
    return room
   }
   case 'camera.stream.open':return stream.open(input.camera)
   case 'camera.stream.pull':return stream.pull(input.id)
   case 'camera.stream.close':return stream.close(input.id)
   case 'sensor.names.inventory':return {hosts}
   case 'intercom.owner.list':return calls
   case 'intercom.owner.host.status':return {ready:true,phase:'ready',groupControls:{group:true,end:true}}
   case 'intercom.owner.decision':{
    const c=calls.find(c=>c.id===input.callId&&c.state==='requested')
    if(!c)throw Error('Unrecognized request')
    c.state=input.decision==='accept'?'accepted':'rejected'
    return {state:c.state}
   }
   case 'intercom.owner.end':{
    const c=calls.find(c=>c.id===input.callId&&c.state==='accepted')
    if(!c)throw Error('No accepted call')
    c.state='ended';return {state:c.state}
   }
   case 'camera.snapshot':{
    if(input.camera!=='camera-west')throw Error('Unknown source')
    return {frameVersion:'frame-1',observedAt:new Date().toISOString(),jpeg,
     sha256:createHash('sha256').update(Buffer.from(jpeg,'base64')).digest('hex')}
   }
   default:throw Error('Unknown fixture operation')
  }
 }
 let ready
 const connected=new Promise(ok=>ready=ok)
 const publisher=await startHousebotPublisher({url,ticket:async()=>({ticket}),provide,
  admit:input=>authority.admit(input,desk.pk),viewerKeys:async id=>{
    const g=await authority.lookup(id)
    return g?.scope==='housebot-app'?channel(desk,g.pk,'pc',id):null
  },onState:s=>{if(s==='connected')ready()}})
 await connected
 const client=await ownerClient({url,record:{...app,...grant}})
 const intercom=createStationIntercomBridge({provide:req=>client.request(req),active:()=>open})
 return {operations,calls,request:client.request,adapters:{owner:client.request,ownerIntercom:true,inventory:true,media:client.request,control:intercom,
  roster:async()=>({kind:'agentList',members:[{key:'sample',name:'Mariner',status:'Ready',role:'Worker',host:'Local computer',available:true}]})},
  async close(){
   open=false;stream?.closeAll();client.close();publisher.close();lane.close();server.close()
   await shared.shutdown();await rm(dir,{recursive:true,force:true})
  }}
}
