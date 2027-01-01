'use strict';
// Display protocol only. This never authorizes a projection. The retained
// image/witness check at the measurement remains the source of geometry.
const stamp=x=>typeof x==='string'?Date.parse(x):NaN;
const recent=(at,now)=>Number.isFinite(at)&&now-at>=-500&&now-at<=3500;
function report(doc,source,now,raw){
 if(doc?.schema!==1||doc.authority!=='independent-camera-registration')return;
 const c=doc.sources?.[source];
 if(!source||c?.source!==source||typeof c.validCameraGeometry!=='boolean')return;
 const at=stamp(c.observedAt);
 const complete=typeof c.lensEpoch==='string'&&!!c.lensEpoch&&Number.isFinite(stamp(c.registrationGeneration))&&
   /^[0-9a-f]{64}$/.test(c.registrationSha256)&&/^[0-9a-f]{64}$/.test(c.frameSha256);
 const fresh=recent(stamp(doc.updatedAt),now)&&recent(at,now);
 const available=fresh&&complete&&c.state==='registered'&&c.validCameraGeometry===true;
 const same=available&&raw?.source===source&&raw.observedAt===c.observedAt&&raw.sha256===c.frameSha256;
 return {reportedAt:doc.updatedAt,observedAt:c.observedAt,observationAgeMs:Number.isFinite(at)?now-at:null,
   reportedValidForCamera:c.validCameraGeometry,currentCameraRegistration:available,
   matchesRawFrameMetadata:!!same,
   ...(available?{registrationGeneration:c.registrationGeneration,lensEpoch:c.lensEpoch}:{}),
   basis:available?'Registered camera. A new capture must still match the registered view. Object position estimates do not depend on human body tracking.':
     'No current independent registration established by this status sample. Retained measured frames keep their own geometry.'};
}
function clarify(original,details){
 if(!details?.independentRegistration)return {...original,...details};
 const {registrationStatus,note,...rest}=original;
 const r=details.independentRegistration;
 return {...rest,...details,
   registrationStatus:r.currentCameraRegistration?'independent-camera-registered':'camera-registration-not-current',
   legacyWorldGuard:original.legacyWorldGuard||{registrationStatus,note},
   note:'Use independentRegistration for camera status. For objects use the exact frame registration in the measurement or a retained box. Body tracking has separate requirements. A bearing does not determine depth or visibility.'};
}
function summarizeSources(sources){
 const fields=[['rawFrame','basis'],['independentRegistration','basis'],['independentRegistration','comparisonScope']];
 const notes=[];
 const result=sources.map(source=>({...source}));
 for(const [section,field] of fields){
   const groups=new Map();
   for(const source of result){
     const value=source[section]?.[field];
     if(typeof value!=='string'||!value)continue;
     if(!groups.has(value))groups.set(value,[]);
     groups.get(value).push(source);
   }
   for(const [text,matching] of groups){
     if(matching.length<2)continue;
     notes.push({section,field,sources:matching.map(source=>source.name),text});
     for(const source of matching){
       const {[field]:repeated,...status}=source[section];
       source[section]=status;
     }
   }
 }
 return notes.length?{sources:result,sharedCameraNotes:notes}:{sources};
}
module.exports={report,clarify,summarizeSources};
