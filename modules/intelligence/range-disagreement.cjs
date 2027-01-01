'use strict';
// Describe disagreement in a single registered bearing. A support envelope
// measures the spread of historical samples, never the likelihood of identity.
const point=x=>Array.isArray(x)&&x.length===3&&x.every(Number.isFinite);
const distance=(a,b)=>Math.hypot(...a.map((x,i)=>x-b[i]));
const interval=x=>Array.isArray(x)&&x.length===2&&x.every(Number.isFinite)&&x[0]>=0&&x[1]>=x[0];
function breakdown(top,report,uncertainty){
 if(top?.ids?.length!==1||!point(top.point)||!Number.isFinite(uncertainty.radius))return;
 const selected=report.views.filter(v=>(v.geometryType==='mask2d'?v.geometryId:v.boxDecisionId)===top.ids[0]);
 if(selected.length!==1)return;
 const v=selected[0],origin=v.ray?.originXYZ;
 if(!point(origin)||v.geometryStatus!=='registered')return;
 const range=distance(top.point,origin),scale=report.map?.metersPerMapUnit;
 const metric=Number.isFinite(scale)&&scale>0;
 const unit=metric?'approximate meters':'map units';
 const display=n=>Number((n*(metric?scale:1)).toPrecision(4));
 const inputs=[];
 for(const m of v.alternatives||[]){
   if(!point(m.centerXYZ)||m.method==='floor-contact'&&v.recognition!=='standing'||
      m.method==='scan-surface'&&m.firstFace!=='front')continue;
   const rangeToCenter=distance(origin,m.centerXYZ);
   const observed=[m.rangeExtent,m.middleHalf].filter(interval);
   const extent=observed.length?observed.flat():[rangeToCenter];
   const largest=Math.max(distance(m.centerXYZ,top.point),...extent.map(n=>Math.abs(range-n)));
   inputs.push({m,largest,record:{method:m.method,range:display(rangeToCenter),
     largestDeparture:display(largest),samples:m.sampleCount,tracks:m.tracks,
     ...(interval(m.rangeExtent)?{fullRange:m.rangeExtent.map(display)}:{}),
     ...(interval(m.middleHalf)?{middleHalf:m.middleHalf.map(display)}:{})}});
 }
 if(inputs.length<2)return;
 const base=inputs.find(x=>x.m.method===top.method&&distance(x.m.centerXYZ,top.point)<1e-8);
 const broad=inputs.reduce((a,b)=>b.largest>a.largest?b:a);
 if(!base||base===broad||broad.largest<=base.largest||!Number.isFinite(uncertainty.depthSpread)||
    Math.abs(uncertainty.depthSpread-broad.largest)>1e-6)return;
 const output={unit,chosen:top.method,largestDepartureFrom:broad.m.method,
   depthSpread:display(uncertainty.depthSpread),allMethodRadius:display(uncertainty.radius),
   measurements:inputs.map(x=>x.record),
   meaning:'Distances from the same camera to candidate centers. The largest departure sets the depth spread. The default radius includes that conflict. Counts concern historical features, not independent sightings.'};
 const angle=v.ray.centerSensitivityPerUnit;
 if(top.method==='scan-landmarks'&&interval(base.m.rangeExtent)&&base.m.sampleCount>=2&&
    Number.isFinite(angle)&&angle>=0&&base.m.rangeExtent[0]<=range&&range<=base.m.rangeExtent[1]){
   // Triangle inequality. Keep all observed landmark depths and the same
   // per-unit central alignment sensitivity used in the combined estimate.
   const angular=base.m.rangeExtent[1]*angle;
   const spread=base.largest+angular;
   if(spread>0&&spread<uncertainty.radius){
     output.landmarkOnly={spread:display(spread),angularComponent:display(angular),
       condition:'Only if these historic landmarks describe the object and the conflicting depth describes something else. Includes the full landmark range and central alignment sensitivity. Registration does not prove that assumption. This is not a confidence interval.'};
   }
 }
 return output;
}
module.exports={breakdown};
