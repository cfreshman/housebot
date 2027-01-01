import assert from 'node:assert/strict';
import {browserCameraProducer} from '../../modules/client-home/sensor/sensor-producers.mjs';
async function harness(caps,{track={readyState:'live',enabled:true,muted:false},offerFails=0}={}){
 let timers=new Map(),seq=0,capCalls=0,opens=0,closed=0,sampled=0,sampledClose=0,phases=[],receipts=[],t=0;
 const schedule=(fn,delay)=>{const id=++seq;timers.set(id,{fn,delay});return id},cancel=id=>timers.delete(id);const flush=()=>new Promise(r=>setImmediate(r));
 const sourceId='browser-generated',stream={getVideoTracks:()=>[track]};
 const p=browserCameraProducer({video:{},stream,sourceId,signal:async m=>{if(m.type==='video-capabilities'){const c=caps[Math.min(capCalls++,caps.length-1)];return {...c,sourceId}}return{ok:true}},send:async()=>({ok:true}),makeSampled:()=>{sampled++;return{close(){sampledClose++}}},openPublisher:async({epoch})=>{opens++;if(opens<=offerFails)throw Error('temporary negotiation');return{peer:{connectionState:'connected'},close:async()=>{closed++},receipt:async()=>({live:true,sourceId,epoch,inboundVideo:{packetsReceived:1}})}},onReceipt:r=>receipts.push(r),onEncodedState:r=>phases.push(r),schedule,cancel,now:()=>t});
 await flush();return {p,track,async step(){const row=[...timers.entries()][0];assert(row,'expected timer');timers.delete(row[0]);t+=row[1].delay;row[1].fn();await flush();return row[1].delay},snapshot:()=>({capCalls,opens,closed,sampled,sampledClose,phases,receipts,timers:timers.size})};
}
const down={encodedEnrolled:true,mode:'sampled-only',webRtcVideo:false},up={encodedEnrolled:true,mode:'encoded-plus-jpeg',webRtcVideo:true,maxBitrate:800000,maxFramerate:30};
const a=await harness([down,down,down,down,down,up]);for(let i=0;i<5;i++){const d=await a.step();assert.equal(d,[5000,12000,25000,25000,25000][i]);assert.equal(a.snapshot().sampled,1)}assert.equal(a.snapshot().capCalls,6);assert.equal(a.snapshot().opens,1);assert.equal(a.snapshot().receipts.length,1);assert(a.snapshot().phases.includes('encoded-live'));await a.p.closeAndWait();assert.equal(a.snapshot().timers,0);assert.equal(a.snapshot().closed,1);assert.equal(a.snapshot().sampledClose,1);
const b=await harness([{encodedEnrolled:false,mode:'sampled-only',webRtcVideo:false}]);assert.equal(b.snapshot().timers,0);assert.equal(b.snapshot().opens,0);await b.p.closeAndWait();
const c=await harness([up],{offerFails:5});for(let i=0;i<5;i++)await c.step();assert.equal(c.snapshot().opens,6);assert.equal(c.snapshot().receipts.length,1);await c.p.closeAndWait();assert.equal(c.snapshot().timers,0);
const d=await harness([down,up]);d.track.enabled=false;await d.step();assert.equal(d.snapshot().capCalls,1);assert.equal(d.snapshot().opens,0);assert.equal(d.snapshot().timers,0);await d.p.closeAndWait();
const e=await harness([down,up]);await e.p.closeAndWait();assert.equal(e.snapshot().timers,0);assert.equal(e.snapshot().opens,0);
const muted=await harness([down,up]);muted.track.muted=true;await muted.step();assert.equal(muted.snapshot().opens,0);assert.equal(muted.snapshot().capCalls,1);muted.track.muted=false;await muted.step();assert.equal(muted.snapshot().opens,1);await muted.p.closeAndWait();
const f=await harness([{mode:'sampled-only',webRtcVideo:false}]);assert.equal(f.snapshot().timers,0);await f.p.closeAndWait();
console.log('PASS exact camera producer: five receiver-unready and five negotiation failures recover, one sampled producer, bounded retry delay, no offer when explicit disabled/old sampled-only, stop/disabled prevents retries, healthy encoded receipt and clean close');
