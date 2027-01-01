/** Set-membership affine clock confidence from existing four-timestamp
 * exchanges: offset and rate are distinct bounds. No new pings, clock
 * mutation, extrapolated media timestamps, or playback changes.
 *
 * Each midpoint y at hub x obeys true local(x) in y±RTT/2 under the
 * nonnegative one-way-delay model. The affine model is only qualified
 * when all retained interval constraints and a separate holdout agree.
 */
const finite=Number.isFinite;
export function affineIntervals(observations,nowHub,{maxDriftPpm=500,minimumSpanMs=15000,minimumPoints=8}={}){
 const drift=maxDriftPpm/1e6;
 if(!finite(nowHub)||!finite(drift)||drift<0||drift>=.01)return {state:'invalid-prior'};
 const rows=observations.filter(o=>[o.hub,o.local,o.delay,o.receivedHub].every(finite)&&o.delay>=0&&o.receivedHub>=o.hub&&o.receivedHub<=nowHub).map(o=>({x:o.hub-nowHub,l:o.local-o.delay/2*(1+drift),u:o.local+o.delay/2*(1+drift),hub:o.hub})).sort((a,b)=>a.x-b.x);
 if(rows.length<minimumPoints||rows.at(-1).x-rows[0].x<minimumSpanMs)return {state:'insufficient-span',points:rows.length,spanMs:rows.length?rows.at(-1).x-rows[0].x:0};
 let lo=1-drift,hi=1+drift;
 for(let i=0;i<rows.length;i++)for(let j=i+1;j<rows.length;j++){
  const a=rows[i],b=rows[j],dt=b.x-a.x;
  if(dt===0){if(Math.max(a.l,b.l)>Math.min(a.u,b.u))return {state:'contradictory'};continue;}
  lo=Math.max(lo,(b.l-a.u)/dt);hi=Math.min(hi,(b.u-a.l)/dt);
  if(lo>hi)return {state:'contradictory'};
 }
 // Conservative outer bound for local(nowHub), valid for ALL feasible slopes.
 // No independence assumption or unjustified statistical precision from
 // correlated network RTT observations.
 let lower=-Infinity,upper=Infinity;
 for(const a of rows){const dl=Math.min(-lo*a.x,-hi*a.x),du=Math.max(-lo*a.x,-hi*a.x);lower=Math.max(lower,a.l+dl);upper=Math.min(upper,a.u+du);}
 if(!finite(lower)||!finite(upper)||lower>upper)return {state:'contradictory'};
 return {state:'bounded',hub:nowHub,localLow:lower,localHigh:upper,slopeLo:lo,slopeHi:hi,slope:(lo+hi)/2,rateWidthPpm:(hi-lo)*1e6,phaseUncertaintyMs:(upper-lower)/2,points:rows.length,spanMs:rows.at(-1).x-rows[0].x};
}
export function independentFit(observations,nowHub,opts={}){
 const a=[...observations].sort((x,y)=>x.hub-y.hub);
 if(a.length<12)return {state:'insufficient-holdout'};
 const cut=Math.floor(a.length*.75),train=a.slice(0,cut),held=a.slice(cut);
 const prior=affineIntervals(train,nowHub,opts);if(prior.state!=='bounded')return {...prior,stage:'training'};
 const drift=(opts.maxDriftPpm??500)/1e6;
 for(const o of held){const dx=o.hub-nowHub,l=prior.localLow+Math.min(prior.slopeLo*dx,prior.slopeHi*dx),u=prior.localHigh+Math.max(prior.slopeLo*dx,prior.slopeHi*dx),r=o.delay/2*(1+drift);
  if(o.local+r<l||o.local-r>u)return {state:'heldout-contradiction',heldout:held.length};
 }
 const all=affineIntervals(a,nowHub,opts);
 return {...all,heldout:held.length,trainRateWidthPpm:prior.rateWidthPpm,model:'affine interval, chronological independent holdout'};
}
/** Bounded passive long-window history. Lowest-delay sample per time bucket
 * reduces computation but never shrinks the feasible region, and all latest
 * raw observations remain in the final constraints. Connection identity
 * (clock object) must be replaced rather than carry calibration across peers.
 */
export class AffineClockHistory {
 constructor({maxAgeMs=90000,bucketMs=1000}={}){this.maxAgeMs=maxAgeMs;this.bucketMs=bucketMs;this.buckets=new Map();this.lastReceived=-Infinity;}
 offer(observations,nowHub,opts={}){
  if(!Array.isArray(observations)||!finite(nowHub))return {state:'unavailable'};
  for(const o of observations){
   if(![o.hub,o.local,o.delay,o.receivedHub].every(finite)||o.delay<0||o.receivedHub>nowHub||nowHub-o.receivedHub>this.maxAgeMs||o.receivedHub<=this.lastReceived)continue;
   const k=Math.floor(o.hub/this.bucketMs),v=this.buckets.get(k);
   if(!v||o.delay<v.delay)this.buckets.set(k,{...o});
   this.lastReceived=o.receivedHub;
  }
  for(const [k,o]of this.buckets)if(nowHub-o.receivedHub>this.maxAgeMs)this.buckets.delete(k);
  const seen=new Map();for(const o of [...this.buckets.values(),...observations])if(nowHub-o.receivedHub>=0&&nowHub-o.receivedHub<=this.maxAgeMs)seen.set(o.receivedHub,o);
  return independentFit([...seen.values()],nowHub,opts);
 }
}
