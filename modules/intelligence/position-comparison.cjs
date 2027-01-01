'use strict';
// Compare independent, registered exposures already returned in this client.
// This is a repeatability measurement. It does not establish depth accuracy,
// identity, uninterrupted visibility or motion, and it never changes a pin.
const {subject}=require('./box-recall.cjs');
const hash=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x);
const point=x=>Array.isArray(x)&&x.length===3&&x.every(Number.isFinite);
const norm=(a,b)=>Math.hypot(...a.map((u,i)=>u-b[i]));
function overlap(a,b){
 const area=r=>Math.max(0,r[2]-r[0])*Math.max(0,r[3]-r[1]);
 const common=area([Math.max(a[0],b[0]),Math.max(a[1],b[1]),Math.min(a[2],b[2]),Math.min(a[3],b[3])]);
 return common/(area(a)+area(b)-common);
}
function sample(view,estimate,map){
 const ray=view?.ray;
 if(!estimate?.provisional||estimate.coversFloor||!point(estimate.centerXYZ)||!ray||
    !['visible','standing','partial'].includes(view.recognition)||!hash(view.parentHash)||
    !hash(view.boxDecisionId)||!hash(ray.registrationSha256)||!hash(ray.referenceSha256)||!ray.lensEpoch||
    !hash(map?.mapTransformSha256)||view.geometryStatus!=='registered'||!view.askedAbout||
    !Number.isFinite(Date.parse(view.observedAt))||!view.source||
    !Array.isArray(view.parentSize)||view.parentSize.length!==2||
    !Array.isArray(view.parentPixelBounds)||view.parentPixelBounds.length!==4||!view.parentPixelBounds.every(Number.isFinite))return;
 const registration=[view.source,ray.registrationSha256,ray.referenceSha256,ray.lensEpoch,map.mapTransformSha256,...view.parentSize];
 return {signature:JSON.stringify(registration),source:view.source,required:[...new Set([view.source,...(view.choiceInputs||[])])],
    at:view.observedAt,id:view.boxDecisionId,parent:view.parentHash,target:view.askedAbout,rect:view.parentPixelBounds,
    center:estimate.centerXYZ,method:estimate.method,radius:estimate.radius,metersPerUnit:map.metersPerMapUnit,
    scaleStatus:map.scale?.status};
}
function compare(a,b,allowed){
 if(!a||!b||a.signature!==b.signature||a.parent===b.parent||a.id===b.id||Date.parse(a.at)===Date.parse(b.at))return;
 if(![...a.required,...b.required].every(s=>allowed.includes(s)))return;
 const sa=subject(a.target,allowed),sb=subject(b.target,allowed);
 const shared=[...sa].filter(x=>sb.has(x));if(!shared.length)return;
 const iou=overlap(a.rect,b.rect);
 if(!(iou>0))return;
 const gap=norm(a.center,b.center),metric=a.metersPerUnit&&a.metersPerUnit===b.metersPerUnit;
 return {affinity:2*shared.length/(sa.size+sb.size),iou,
    result:{source:a.source,priorTarget:a.target,priorObservedAt:a.at,otherObservedAt:b.at,
       methods:[a.method,b.method],predictedRectanglesIoU:iou,centerSeparationMap:gap,
       ...(metric?{approximateMeters:gap*a.metersPerUnit,scaleStatus:a.scaleStatus}:{}),
       ...(Number.isFinite(a.radius)&&Number.isFinite(b.radius)?{centersWithinBothEstimatedRadii:gap<=Math.min(a.radius,b.radius)}:{}),
       explanation:'Similar target wording and overlapping regions in two exposures from one registered camera. This compares estimates, not identity or stereo depth. Shared scan errors can affect both.',
       verify:{tool:'spatial_query',args:{operation:'compare_boxes',decisionEvidenceIds:[a.id,b.id]}}}};
}
function create(){
 const seen=new Map();
 function plan(pairs,allowed){
   const claims=[],scope=new Set();
   for(const [item,location]of pairs){
     if(!item||!location||!item.required.every(s=>allowed.includes(s)))continue;
     const possible=[...seen.values()].map(prior=>({prior,link:compare(prior,item,allowed)})).filter(x=>x.link);
     possible.sort((x,y)=>y.link.affinity-x.link.affinity||y.link.iou-x.link.iou||Date.parse(y.prior.at)-Date.parse(x.prior.at));
     if(possible.length){
       const hit=possible[0];
       location.earlierEstimate=hit.link.result;
       for(const s of hit.prior.required)scope.add(s);
     }
     claims.push(item);
   }
   return {sources:[...scope],delivered(){for(const x of claims)seen.set(x.id,x)}};
 }
 return {plan};
}
module.exports={sample,compare,create};
