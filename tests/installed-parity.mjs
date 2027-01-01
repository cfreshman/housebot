// Reuse one authorized Station response for both readers so time cannot
// change the evidence between them. No raw media, home state or credentials are saved.
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {mkdtemp,rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {parseArgs} from 'node:util'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {displayRoom} from '../services/providers/installed.mjs'
import {mapView} from '../packages/providers/room.mjs'
const {values:args}=parseArgs({options:{stage:{type:'string'},reference:{type:'string'},station:{type:'string'}}})
const hash=o=>createHash('sha256').update(JSON.stringify(o)).digest('hex')
const origin=new URL(args.station)
if(origin.protocol!=='http:'||origin.hostname!=='127.0.0.1')throw Error('Use the existing local Station origin.')
const r=await fetch(new URL('/api/housebot',origin),{signal:AbortSignal.timeout(12000),cache:'no-store',redirect:'error'})
if(!r.ok)throw Error('Existing Station read unavailable')
const raw=await r.text()
const snapshot=JSON.parse(raw)
const fixture=await mkdtemp(join(tmpdir(),'housebot-readonly-'))
try{
 const readers=[]
 for(const dir of [resolve(args.reference),join(resolve(args.stage),'housebot')]){
   const root=join(dir,'research','housebot-app-stage')
   const {createLocalHousebotProvider}=await import(pathToFileURL(join(root,'housebot-provider.mjs')))
   const provide=createLocalHousebotProvider({state:fixture,origin:origin.origin,fetchImpl:async url=>{
    assert.equal(url,origin.origin+'/api/housebot')
    return new Response(raw,{headers:{'content-type':'application/json'}})
   }})
   const room=await provide({op:'room'}),live=await provide({op:'room.live'})
   assert.equal(room.at,snapshot.at)
   const view=displayRoom(room)
   readers.push({room:hash(room),live:hash(live),view:hash(view),map:hash(mapView(view))})
 }
 for(const k of Object.keys(readers[0]))if(readers[0][k]!==readers[1][k])throw Error('Different projection: '+k)
 console.log(JSON.stringify({matched:Object.keys(readers[0]),available:snapshot.available===true,points:snapshot.room?.points?.length,inputs:snapshot.cameras?.length,hostCount:snapshot.sensorHosts?.length,mediaRequested:false}))
}finally{await rm(fixture,{recursive:true,force:true})}
