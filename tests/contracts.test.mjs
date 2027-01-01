import test from 'node:test'
import {terminalQR} from '../tools/service.mjs'
import {ownerViews,displayRoom} from '../services/providers/installed.mjs'
import {mapView} from '../packages/providers/room.mjs'
import {camerasOf} from '../packages/providers/room.mjs'
import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'
import assert from 'node:assert/strict'
import {audioChunkReceipt} from '../packages/wire/camera-clock-basis.mjs'
import {audioGraphHealth} from '../packages/media/intercom/intercom-playback-graph.mjs'
import {actionResult} from '../packages/control/action-result.mjs'
import graph from '../harness/tools/graph-first.cjs'
import evidence from '../harness/tools/evidence-json.cjs'
test('the actual terminal half-blocks decode to the full bootstrap link',()=>{
 const vendor={exports:{}}
 runInNewContext(readFileSync(new URL('../packages/enrollment/vendor/jsQR.js',import.meta.url),'utf8'),{module:vendor,exports:vendor.exports})
 const data='https://fixture.invalid/housebot/#pair='+'a'.repeat(43)
 const rows=terminalQR(data),scale=7,w=rows[0].length*scale,h=rows.length*2*scale
 const pixels=new Uint8ClampedArray(w*h*4).fill(255)
 for(let y=0;y<h;y++)for(let x=0;x<w;x++){
   const glyph=rows[Math.floor(y/(scale*2))][Math.floor(x/scale)]
   if(glyph===' '||glyph===(Math.floor(y/scale)%2?'▀':'▄'))pixels.fill(0,4*(y*w+x),4*(y*w+x)+3)
 }
 assert.equal(vendor.exports(pixels,w,h)?.data,data)
})
test('audio clock boundaries and independent playback health',()=>{
 const r=audioChunkReceipt({recordingId:'sample',firstSampleIndex:400,firstContextFrame:96000,sampleCount:480,sampleRate:48000})
 assert.equal(r.lastSampleIndexExclusive,880)
 assert.equal(r.contextStartSeconds,2)
 assert.match(audioGraphHealth({tracks:[{muted:true}],context:'running',now:800,lastGraphAt:700}),/tracks=1;muted=1.*graphage=100/)
})
test('independent effect evidence survives the adapter',()=>{
 const fields={actionId:'fixture',capability:'light',operation:'set',target:{id:'a'},phase:'completed',requestedAtMs:0,evidenceKind:'controller-readback'}
 assert.equal(actionResult(fields).physicalEffect.state,'unknown')
 assert.throws(()=>actionResult({...fields,physicalEffect:'observed'}))
})
test('Trigraph projects stored evidence, retaining location uncertainty and exact ticks',()=>{
 const ok={status:'ok',result:[]}
 const result=graph.project({inventory:{...ok,result:[{entityId:'a',name:'Lamp'}]},entities:ok,relations:ok,
  pins:{...ok,pins:[{id:'a',active:[{kind:'projected-search-sphere',mapCompatible:true,centerXYZ:[0,1,2]}]}]}})
 assert.equal(result.nodes[0].location.state,'undetermined')
 assert.equal(evidence.read('{"ns":1790000000000000001}').ns,'1790000000000000001')
})

import {discover} from '../packages/devices/browser/discovery.mjs'
test('browser capabilities include distinct endpoints without exposing browser IDs',async()=>{
 const caps=await discover({enumerateDevices:async()=>Array.from({length:11},()=>({kind:'audioinput',deviceId:'private'}))},true)
 assert.equal(new Set(caps.map(c=>c.key)).size,12)
 assert(!JSON.stringify(caps).includes('private'))
})
test('a disconnected owner cannot read providers and no control or media is implicit',async()=>{
 let open=true,calls=0
 const v=ownerViews({owner:async()=>{calls++;open=false;return {available:true}}})
 await assert.rejects(v.read({view:'room'},{active:()=>open}),/disconnected/)
 await assert.rejects(v.read({view:'room'},{active:()=>open}),/unavailable/)
 assert.equal(calls,1)
 await assert.rejects(v.read({view:'control'},{active:()=>true}),/unavailable/)
 await assert.rejects(v.read({view:'media'},{active:()=>true}),/unavailable/)
})
test('system health passes operational counts without jobs, instructions or application state',async()=>{
 const value={state:'attention',at:10,coordinator:{state:'online',model:'test',private:'omit'},
  worker:{registered:3},phone:{state:'paired',outbox:0},receivers:[{state:'online',computer:'test',notes:'omit'}],
  queue:{running:0,queued:1,failed:2,jobs:['omit']},next:[{action:'omit'}]}
 const views=ownerViews({health:async()=>value})
 const result=await views.read({view:'health'},{active:()=>true})
 assert.deepEqual(result.queue,{running:0,queued:1,failed:2})
 assert(!JSON.stringify(result).includes('omit'))
 await assert.rejects(views.read({view:'health'},{active:()=>false}))
})
test('activity reads use the Station reporting contract and keep coverage distinct from zero',async()=>{
 const calls=[]
 const views=ownerViews({stats:true,owner:async({op,input})=>{
  assert.equal(op,'stats');calls.push(input)
  if(input.kind==='series')return {timezone:'Etc/UTC',bins:[
    {label:'A',confirmedCount:0,coverageSampleCount:0,coverageStatus:'unknown'},
    {label:'B',confirmedCount:0,coverageSampleCount:3,coverageStatus:'partial'}]}
  return {events:[{status:'confirmed',observedAt:'2026-01-02T00:00:00Z',notes:'private'}],totalMatchingReports:1}
 }})
 const read=input=>views.read({view:'stats',input},{active:()=>true})
 const result=await read({kind:'series',bucket:'week',event:'fixture',irrelevant:'drop'})
 assert.equal(result.bins[0].coverageSampleCount,0)
 assert.equal(result.bins[1].coverageSampleCount,3)
 assert.equal(result.timezone,'Etc/UTC')
 assert(!Object.hasOwn(calls[0],'irrelevant'))
 assert(!JSON.stringify(await read({kind:'events'})).includes('private'))
 await assert.rejects(read({kind:'hook-save'}))
 assert.equal(calls.length,2)
})
test('room projection omits unsurveyed camera positions and private frame metadata',()=>{
 const source={available:true,room:{floor:{outlines:[[[0,0,0],[1,0,0],[0,0,1]]]}},
  cameras:[{id:'moving',geometryStatus:{state:'unlocalized'},position:[4,1,3],feed:{frameSketch:'private'}}]}
 const projected=displayRoom(source)
 assert(!JSON.stringify(projected).includes('private'))
 assert(!mapView(projected).includes('<circle'))
})
test('offline frusta retain source status and do not count as current positions',()=>{
 const camera={id:'one',status:'live',geometryStatus:{state:'valid'},position:[2,1,1],
   frustum:{origin:[2,1,1],rays:[[1,.4,0],[1,.4,.5],[1,-.4,.5],[1,-.4,0]],corners:[0,1,2,3]}}
 const base={available:true,room:{floor:{outlines:[[[0,0,0],[4,0,0],[0,0,3]]]}},mapCameras:[camera]}
 const live=mapView(displayRoom({...base,cameras:[camera]}))
 assert.match(live,/class="cameraCone"/)
 assert.match(live,/1 registered camera position/)
 for(const flags of [{offline:true},{retained:true},{status:'offline'},{status:'stale'}]){
   const view=displayRoom({...base,cameras:[{...camera,...flags}]})
   assert.equal(camerasOf(view)[0].lastKnown,true)
   const svg=mapView(view)
   assert.match(svg,/class="cameraCone lastKnown"/)
   assert.match(svg,/0 registered camera positions · 1 last known/)
   assert.match(svg,/class="frustum"/)
 }
})

test('nearby retained and live camera labels separate while the measured positions stay fixed',()=>{
 const camera={position:[2,1,1],geometryStatus:{state:'valid'},
  frustum:{origin:[2,1,1],rays:[[1,.4,0],[1,.4,.5],[1,-.4,.5],[1,-.4,0]],corners:[0,1,2,3]}}
 const cameras=[{...camera,id:'east',status:'live'},{...camera,id:'laptop',status:'offline'}]
 const view=displayRoom({available:true,cameras,mapCameras:cameras,room:{floor:{outlines:[[[0,0,0],[4,0,0],[0,0,3]]]}}})
 for(const turn of [0,1,2,3]){
  const svg=mapView(view,turn)
  const labels=[...svg.matchAll(/<text x="[^"]+" y="([^"]+)"/g)].map(m=>Number(m[1]))
  const centers=[...svg.matchAll(/<circle cx="[^"]+" cy="[^"]+"/g)].map(m=>m[0])
  assert.equal(labels.length,2)
  assert.ok(Math.abs(labels[0]-labels[1])>=24)
  assert.equal(centers.length,2)
  assert.equal(centers[0],centers[1])
  assert.doesNotMatch(mapView(view,turn,false),/<text /)
 }
})
