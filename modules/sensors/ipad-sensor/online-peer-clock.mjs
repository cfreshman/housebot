import {offsetInterval} from './peer-marker-clock-proof.mjs';
const finite=x=>typeof x==='number'&&Number.isFinite(x);
function rateBounds(anchors,minSeparation){
 let lo=-Infinity,hi=Infinity,pairs=0;
 for(let i=0;i<anchors.length;i++)for(let j=i+1;j<anchors.length;j++){
  const a=anchors[i],b=anchors[j],dt=b.center-a.center;if(dt<minSeparation)continue;
  lo=Math.max(lo,(b.lo-a.hi)/dt);hi=Math.min(hi,(b.hi-a.lo)/dt);pairs++;
 }
 return pairs&&hi>=lo&&finite(lo)&&finite(hi)?{lo,hi,pairs}:null;
}
function project(anchors,rate,t){
 let lo=-Infinity,hi=Infinity;
 for(const a of anchors){
  const dt=t-a.center,one=rate.lo*dt,two=rate.hi*dt;
  lo=Math.max(lo,a.lo+Math.min(one,two));hi=Math.min(hi,a.hi+Math.max(one,two));
 }
 return finite(lo)&&finite(hi)&&hi>=lo?{lo,hi}:null;
}
export function onlinePeerClock(exchanges,markerSenderMs,{minAnchorSeparationMs,maxAgeMs}){
 if(![markerSenderMs,minAnchorSeparationMs,maxAgeMs].every(finite)||minAnchorSeparationMs<=0||maxAgeMs<=0)return null;
 const rows=exchanges.map(offsetInterval).filter(Boolean).sort((a,b)=>a.center-b.center);
 // Need independent history plus a genuinely held-out latest clock sample.
 if(rows.length<4)return null;
 const prior=rows.slice(0,-1),last=rows.at(-1);
 if(markerSenderMs<rows[0].center||Math.abs(markerSenderMs-last.center)>maxAgeMs)return null;
 const oldRate=rateBounds(prior,minAnchorSeparationMs);if(!oldRate)return null;
 const held=project(prior,oldRate,last.center);if(!held||held.hi<last.lo||held.lo>last.hi)return null;
 const rate=rateBounds(rows,minAnchorSeparationMs);if(!rate)return null;
 const q=project(rows,rate,markerSenderMs);if(!q)return null;
 return {...q,uncertaintyMs:(q.hi-q.lo)/2,rateLowPpm:rate.lo*1e6,rateHighPpm:rate.hi*1e6,heldout:true,anchors:rows.length,clockBasis:'empirical-monotonic-affine-heldout'};
}
