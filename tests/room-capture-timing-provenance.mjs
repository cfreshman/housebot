import assert from 'node:assert/strict'
import {scanTimingCapabilities,observeGrantedMotion} from '../tools/ui-releases/scanner-timing/room-capture-timing-provenance.mjs'
class Grant extends EventTarget {
  constructor(state){super();this.state=state}
  revoke(){this.state='denied';this.dispatchEvent(new Event('change'))}
}
const tick=()=>new Promise(resolve=>setTimeout(resolve,0))
function fixture(a,b){
  const grants={accelerometer:new Grant(a),gyroscope:new Grant(b)},all=[],logs=[],requests=[]
  class Sensor extends EventTarget{
    constructor(){super();this.starts=0;this.stops=0;all.push(this)}
    start(){this.starts++}
    stop(){this.stops++}
    sample(t,x,y,z){Object.assign(this,{timestamp:t,x,y,z});this.dispatchEvent(new Event('reading'))}
  }
  return {grants,all,logs,requests,realm:{Accelerometer:Sensor,Gyroscope:Sensor,VideoFrame:class{},navigator:{permissions:{query:async({name})=>{requests.push(name);return grants[name]}}}}}
}
{
  const f=fixture('prompt','denied');let active=true
  const stop=observeGrantedMotion({realm:f.realm,active:()=>active,log:(...v)=>f.logs.push(v)})
  await tick();assert.equal(f.all.length,0);assert.equal(f.requests.length,2);assert.equal(f.logs.length,2)
  stop()
}
{
  const f=fixture('granted','granted'),abort=new AbortController();let active=true
  const stop=observeGrantedMotion({realm:f.realm,signal:abort.signal,active:()=>active,log:(...v)=>f.logs.push(v)})
  await tick();assert.equal(f.all.length,2);assert(f.all.every(x=>x.starts===1))
  f.all[0].sample(13,1,2,3);f.all[1].sample(14,4,5,6);f.all[0].sample(null,1,2,3)
  let rows=f.logs.filter(x=>x[0]==='sensor-reading').map(x=>x[1]);assert.equal(rows.length,2)
  assert.deepEqual(rows.map(x=>[x.kind,x.sampleTimeMs,x.units]),[['accelerometer',13,'m/s^2'],['gyroscope',14,'rad/s']])
  assert(rows.every(x=>!x.hardwareAcquisitionVerified))
  f.grants.accelerometer.revoke();assert.equal(f.all[0].stops,1);f.all[0].sample(15,1,2,3)
  abort.abort();assert.equal(f.all[1].stops,1);f.all[1].sample(16,1,2,3)
  assert.equal(f.logs.filter(x=>x[0]==='sensor-reading').length,2);stop()
}
{
  const f=fixture('granted','granted');const stop=observeGrantedMotion({realm:f.realm,active:()=>true,log:(...v)=>f.logs.push(v)})
  stop();await tick();assert.equal(f.all.length,0)
}
const c=scanTimingCapabilities(fixture('granted','granted').realm)
assert.equal(c.genericSensor.accelerometer,true);assert.equal(c.video.videoEncoder,false)
assert.equal(c.video.trackProcessorInWorker,null);assert.equal(c.exactRecordedFrameIdentity,false);assert.equal(c.physicalExposureVerified,false)
console.log('PASS optional provenance: no construction at prompt/denied; exact reading timestamps; revocation/abort/late grant; no fake frame qualification')
