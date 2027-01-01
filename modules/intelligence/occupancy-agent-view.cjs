/* Agent-facing view only. Underlying sensor and archival ledgers are unchanged. */
const note='Household occupancy estimates are unavailable; no current total or absence is established. Actual visible tracks and accepted passage evidence are separate.';
const omitted=new Set(['estimatedRoomCount','estimatedRoomPersonCount','expectedCount','expectedCountStatus','previousExpectedCount','observedInsideCount','provisionalInsideHypotheses','insideIndependenceProofs','lastObservedPromotion','lastEstimateRevision','initialSeed','countBefore','countAfter','fromCount','toCount','countBasis','alreadyCountedByInsideObservation','homeOccupancy','occupancyBelief']);
const stringKeyPattern=/"(estimatedRoomCount|estimatedRoomPersonCount|expectedCount|previousExpectedCount|observedInsideCount|countBefore|countAfter|fromCount|toCount)"\s*:\s*(?:-?\d+(?:\.\d+)?|null)/g;
function strip(value){
 if(Array.isArray(value))return value.map(strip);
 if(value&&typeof value==='object')return Object.fromEntries(Object.entries(value).filter(([key])=>!omitted.has(key)).map(([key,v])=>[key,strip(v)]));
 if(typeof value==='string')return value.replace(stringKeyPattern,'"$1":"unavailable"');
 return value;
}
function sensing(name,value){
 if(!value||typeof value!=='object')return value;
 const result=strip(value);
 if(name==='sense_world'&&value.homeOccupancy?.available!==false&&value.homeOccupancy){
   const h=value.homeOccupancy;
   const p={};
   for(const key of ['entryCount','exitCount','lastConfirmedCrossing'])if(h[key]!==undefined)p[key]=strip(h[key]);
   if(Object.keys(p).length)result.acceptedHomePassageEvidence={...p,note:'Ledger-accepted entry/exit evidence, not a household occupancy estimate.'};
 }
 if(['get_scene','sense_snapshot','sense_capabilities','sense_world','sense_poses'].includes(name))result.householdOccupancy={status:'unavailable',note};
 return result;
}
function knowledge(value){
 if(!value||typeof value!=='object')return value;
 const result=strip(value);
 if(value.kind==='activities'||value.householdOccupancy)result.householdOccupancy={status:'unavailable',note};
 return result;
}
module.exports={sensing,knowledge,note,strip};
