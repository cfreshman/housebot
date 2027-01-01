import {AffineClockHistory} from './affine-clock-proof.stage.mjs';
const affineHistories=new WeakMap();
/** Diagnostic-only conservative current affine-clock bound from recent
 * four-timestamp exchanges, no relaxation of existing scheduler. */
export function freshClockEnvelope(fit,observations,nowHub,{maxDriftPpm=500,freshMs=1500}={}){
 if(!fit||!Number.isFinite(nowHub)||!Number.isFinite(fit.slope)||fit.slope<=0||
 !Number.isFinite(fit.baseUncertaintyMs)||fit.baseUncertaintyMs<0)return null;
 const ppm=maxDriftPpm/1e6;
 if(!Number.isFinite(ppm)||ppm<0||ppm>=.01)return null;
 const driftFromFit=ppm+Math.abs(fit.slope-1);
 const age=Math.max(0,nowHub-fit.observedThroughHub);
 const prev=fit.local+(nowHub-fit.hub)*fit.slope;
 const priorBound=fit.baseUncertaintyMs+age*driftFromFit;
 let low=prev-priorBound,high=prev+priorBound,n=0,freshest=0;
 for(const o of observations){
  if(![o.hub,o.local,o.delay,o.receivedHub].every(Number.isFinite)||
     o.delay<0||o.receivedHub>nowHub||nowHub-o.receivedHub>freshMs||o.hub>nowHub)continue;
  // Midpoint offset may be wrong by all one-way asymmetry; include full
  // half round-trip and bounded frequency error since the observation.
  const center=o.local+(nowHub-o.hub)*fit.slope;
  const bound=o.delay/2*(1+ppm)+(nowHub-o.hub)*driftFromFit;
  low=Math.max(low,center-bound);high=Math.min(high,center+bound);
  n++;freshest=Math.max(freshest,o.receivedHub);
 }
 if(n<4||low>high)return null;
 return {hub:nowHub,local:(low+high)/2,slope:fit.slope,uncertaintyMs:(high-low)/2,
       priorUncertaintyMs:priorBound,observations:n,freshestAgeMs:nowHub-freshest,
       source:'conservative recent four-timestamp intersection'};
}


/** Read existing observations and last known fit only; no clock.observe,
 * clock.estimate, pings, socket writes, media, or state mutation. */
export function speakerClockShadowStatus(peers,nowHub){
 const result={};
 for(const [id,p] of peers){
  try{
   const c=p.clock,fit=c.lastGoodFit,o=c.observations;
   let affineClockProof={state:'not-ready'};
   const rawFourTimestamps=Array.isArray(o)?o.slice(-16).filter(v=>[v.t0,v.t1,v.t2,v.t3].every(Number.isFinite)).map(v=>[v.t0,v.t1,v.t2,v.t3]):[];
   if(c&&Array.isArray(o)&&Number.isFinite(c.maxDriftPpm)){
    let ledger=affineHistories.get(c);if(!ledger){ledger=new AffineClockHistory();affineHistories.set(c,ledger);}
    affineClockProof=ledger.offer(o,nowHub,{maxDriftPpm:c.maxDriftPpm});
   }
   if(!fit||!Array.isArray(o)||!Number.isFinite(c.maxDriftPpm)){result[id]={state:'not-ready',affineClockProof,rawFourTimestamps};continue}
   const recent=o.filter(x=>Number.isFinite(x.receivedHub)&&0<=nowHub-x.receivedHub&&nowHub-x.receivedHub<=1500);
   const r=freshClockEnvelope(fit,recent,nowHub,{maxDriftPpm:c.maxDriftPpm});
   const oldUncertaintyMs=fit.baseUncertaintyMs+Math.max(0,nowHub-fit.observedThroughHub)*c.maxDriftPpm/1e6;
   result[id]=r?{state:'bounded',observations:r.observations,oldUncertaintyMs,
      candidateUncertaintyMs:r.uncertaintyMs,conservativePriorMs:r.priorUncertaintyMs,
      phaseDeltaMs:r.local-(fit.local+(nowHub-fit.hub)*fit.slope),
      freshestAgeMs:r.freshestAgeMs,qualifiesUnder6Ms:r.uncertaintyMs<6,affineClockProof,rawFourTimestamps,exactHubMs:r.hub,exactLocalMs:r.local}
    :{state:recent.length<4?'insufficient-recent-observations':'contradictory-or-invalid',observations:recent.length,oldUncertaintyMs,affineClockProof,rawFourTimestamps};
  }catch{result[id]={state:'unavailable'}}
 }
 return result;
}
