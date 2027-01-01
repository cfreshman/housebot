export class PlaybackClock {
 constructor({history=64,maxDriftPpm=500,maxUncertaintyMs=5}={}){Object.assign(this,{history,maxDriftPpm,maxUncertaintyMs,observations:[]});}
 observe(t0,t1,t2,t3){
   if(![t0,t1,t2,t3].every(Number.isFinite)||t3<t0||t2<t1)return false;
   const delay=t3-t0-(t2-t1);if(delay<0||delay>2000)return false;
   this.lastObservationHub=t3;this.observations.push({hub:(t0+t3)/2,local:(t1+t2)/2,delay,receivedHub:t3,t0,t1,t2,t3});this.observations=this.observations.slice(-this.history);return true;
 }
 estimate(nowHub=this.lastObservationHub){
   const aged=fit=>{const ageMs=Math.max(0,(nowHub??fit.observedThroughHub)-fit.observedThroughHub);const uncertaintyMs=fit.baseUncertaintyMs+ageMs*this.maxDriftPpm/1e6;return {...fit,uncertaintyMs,ageMs,holdover:ageMs>1000,synced:uncertaintyMs<=this.maxUncertaintyMs};};
   const fallback=()=>this.lastGoodFit?aged(this.lastGoodFit):null;
   const o=this.observations;if(o.length<4)return fallback();
   const min=Math.min(...o.map(v=>v.delay));let clean=o.filter(v=>v.delay<=min+Math.max(1,min*.25));if(clean.length<4)clean=[...o].sort((a,b)=>a.delay-b.delay).slice(0,4);
   const hub=clean.reduce((a,b)=>a+b.hub,0)/clean.length;
   const local=clean.reduce((a,b)=>a+b.local,0)/clean.length;
   const v=clean.reduce((a,b)=>a+(b.hub-hub)**2,0);
   const unconstrainedSlope=v>1000000?clean.reduce((a,b)=>a+(b.hub-hub)*(b.local-local),0)/v:1;
   const driftLimit=this.maxDriftPpm/1e6;const slope=Math.max(1-driftLimit,Math.min(1+driftLimit,unconstrainedSlope));
   const residual=Math.max(...clean.map(b=>Math.abs((b.local-local)-slope*(b.hub-hub))));
   const uncertaintyMs=Math.max(...clean.map(v=>v.delay))/2+residual;
   const observedThroughHub=Math.max(...clean.map(v=>v.receivedHub));const fit={hub,local,slope,driftPpm:(slope-1)*1e6,baseUncertaintyMs:uncertaintyMs,observedThroughHub};
   if(uncertaintyMs<=this.maxUncertaintyMs&&(!this.lastGoodFit||observedThroughHub>=this.lastGoodFit.observedThroughHub))this.lastGoodFit=fit;
   return uncertaintyMs<=this.maxUncertaintyMs?aged(fit):fallback()??aged(fit);
 }
 hubToLocal(ms){let e=this.estimate();return e?.synced?e.local+(ms-e.hub)*e.slope:null}
 localToHub(ms){let e=this.estimate();return e?.synced?e.hub+(ms-e.local)/e.slope:null}
}
export function scheduleDeviceOutput({groupTimeMs,clock,outputLatencyMs}){
 if(!Number.isFinite(groupTimeMs)||!Number.isFinite(outputLatencyMs)||outputLatencyMs<0)return null;
 const localTime=clock.hubToLocal(groupTimeMs);return localTime===null?null:localTime-outputLatencyMs;
}
export function sampleRateRatio(inputMeasuredHz,outputMeasuredHz){
 if(!Number.isFinite(inputMeasuredHz)||!Number.isFinite(outputMeasuredHz)||inputMeasuredHz<=0||outputMeasuredHz<=0)throw Error('invalid device sample rate');
 return outputMeasuredHz/inputMeasuredHz;
}
