import test from 'node:test'
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {mkdtempSync,mkdirSync,writeFileSync,unlinkSync,rmdirSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
const require=createRequire(import.meta.url)
const {reportedRawProgress,wakeContext}=require('../modules/intelligence/scheduled-housebot.cjs')
const {inputLedger}=require('../modules/intelligence/wake-inputs.cjs')
const at=(now,delta)=>new Date(now+delta).toISOString()
const sha='a'.repeat(64)
function fixture(now){return {schema:1,at:at(now,-100),retentionSeconds:30,sources:{
 'camera-a':{observedAt:at(now,-500),sha256:sha,worldGeometryEligible:false},
 'camera-b':{observedAt:at(now,-31000),sha256:sha,worldGeometryEligible:true},
 'private-camera':{observedAt:at(now,-10),sha256:sha,worldGeometryEligible:true},
 'invalid-camera':{observedAt:'unknown',sha256:'bad'}
},lastExactCalibratedSamples:{'camera-a':at(now,-1500),'private-camera':at(now,-20),'missing':at(now,-9000),'invalid-camera':at(now,-4000)}}}
test('existing broker metadata stays separate from delivered observations and source scope',()=>{
 const now=Date.parse('2026-01-01T00:00:00Z'),ledger=inputLedger()
 ledger.observe({views:[{source:'camera-a',observedAt:at(now,-8000),sha256:sha}]})
 ledger.observe({source:'camera-a',observedAt:at(now,-15000),sha256:sha}) // older retained read cannot move latest backwards
 const latest=ledger.latestImages();assert.equal(latest.get('camera-a'),at(now,-8000));assert.equal(latest.has('camera-b'),false)
 let reads=0;const report=reportedRawProgress('/fixture',['camera-a','camera-b','missing','invalid-camera'],latest,now,()=>{reads++;return JSON.stringify(fixture(now))})
 assert.equal(reads,1);assert.equal(report.status,'reported');assert.equal(report.reportAgeSeconds,.1);assert.equal(report.notReportedSourceCount,1);assert.deepEqual(report.sources.map(x=>x.source),['camera-a','camera-b','missing','invalid-camera']);assert.equal(JSON.stringify(report).includes('private-camera'),false)
 const [a,b,c,d]=report.sources;assert.equal(a.lastDeliveredObservedAt,at(now,-8000));assert.equal(a.newerThanLastDelivered,true);assert.equal(a.reportedWithinRetention,true);assert.equal(a.worldGeometryEligible,false);assert.equal(a.lastExactCalibratedObservedAt,at(now,-1500));assert.equal(a.lastExactCalibratedAgeSeconds,1.5);assert.equal(b.notYetDeliveredOnClient,true);assert.equal(b.newerThanLastDelivered,null);assert.equal(b.reportedWithinRetention,false);assert.equal(b.lastExactCalibratedObservedAt,undefined);assert.equal(c.status,'raw-not-reported');assert.equal(c.lastExactCalibratedAgeSeconds,9);assert.equal(d.status,'unknown');assert.equal(d.lastExactCalibratedAgeSeconds,4)
 assert.equal(reportedRawProgress('/fixture',[],latest,now,()=>{throw Error('must not read without scope')}),undefined)
 assert.equal(reportedRawProgress('/fixture',['camera-a'],latest,now,()=>{throw Error('missing')} ).status,'unavailable')
 const stale=fixture(now);stale.at=at(now,-40000);const report2=reportedRawProgress('/fixture',['camera-a'],latest,now,()=>JSON.stringify(stale));assert.equal(report2.status,'stale-report');assert.equal(report2.sources[0].reportedWithinRetention,false)
})
test('scheduled tool context counts real graph/history reads and uses one metadata receipt, not fresh media',()=>{
 const now=Date.now(),dir=mkdtempSync(join(tmpdir(),'housebot-wake-meta-')),ring=join(dir,'local-clip-ring'),p=join(ring,'status.json');mkdirSync(ring);writeFileSync(p,JSON.stringify(fixture(now)))
 try{
  const grant={state:dir,authorizedSources:['camera-a']}
  const media=wakeContext('fixture','ask_decision',{source:'camera-a'},{status:'ok',frame:{source:'camera-a',observedAt:at(now,-12000),sha256:sha}},grant)
  assert.equal(media.mediaCallsOnThisClient,1);assert.equal(media.rawSourceProgress,undefined)
  const graph=wakeContext('fixture','trigraph_state',{},{status:'ok'},grant),history=wakeContext('fixture','get_knowledge',{},{status:'ok'},grant),failed=wakeContext('fixture','trigraph_state',{},{status:'unavailable'},grant)
  assert.equal(graph.completedOnThisClient.trigraph_state,1);assert.equal(history.completedOnThisClient.get_knowledge,1);assert.equal(failed.failuresOnThisClient.trigraph_state,1);assert.equal(failed.completedOnThisClient.trigraph_state,1);assert.equal(history.mediaCallsOnThisClient,1);assert.equal(history.responseOrigin,'stored-history');assert.equal(history.inputWindows,undefined)
  assert.equal(history.rawSourceProgress.sources.length,1);assert.equal(history.rawSourceProgress.sources[0].source,'camera-a');assert.equal(history.rawSourceProgress.sources[0].lastDeliveredObservedAt,at(now,-12000));assert.equal(history.rawSourceProgress.sources[0].newerThanLastDelivered,true)
  assert.equal(wakeContext('fixture','sense_history',{kind:'coverage'},{status:'ok',newObservation:false},grant).completedOnThisClient.sense_history,1)
 }finally{unlinkSync(p);rmdirSync(ring);rmdirSync(dir)}
})
