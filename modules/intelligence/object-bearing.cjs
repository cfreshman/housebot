'use strict';
// Display the actual optical witness for the image. Calibration math and
// authoritative pin acceptance remain in the retained-ray reader.
const digest=v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v);
function bearing(frame){
 const witness=frame.decisionRayWitness||frame.staticWorldProjection;
 const a=witness?.alignment;
 if(!a)return;
 const parent=frame.parentSha256||(!frame.region?frame.sha256:null);
 const matched=a.verifiedSameView===true&&a.sameViewEvidence?.status==='stable'&&
   digest(parent)&&a.frameSha256===parent&&a.source===frame.source&&
   !!frame.observedAt&&a.observedAt===frame.observedAt&&
   !!frame.lensEpoch&&a.lensEpoch===frame.lensEpoch&&
   !!a.registrationGeneration&&digest(a.registrationSha256)&&digest(witness.mapTransformSha256);
 if(!matched)return {status:'binding-unresolved',basis:'No matching stable registration witness on this exact recorded input.'};
 return {status:'optically-aligned-image',generation:a.registrationGeneration,registrationSha256:a.registrationSha256,
   mapTransformSha256:witness.mapTransformSha256,
   basis:'This frame matches the recorded camera. That supports a bearing. The placement tool checks map and depth evidence separately. A missing body pose cannot invalidate this bearing.'};
}
function present(frame){
 if(!frame||typeof frame!=='object')return frame;
 const out={...frame};
 if(Array.isArray(out.views))out.views=out.views.map(present);
 const data=bearing(frame);
 if(!data&&!frame.spatialGrounding&&!frame.region&&!frame.lensEpoch)return out;
 // Legacy receipt fields apply to a different pipeline. Preserve the
 // original values with the correct scope. Never fill them from the ray.
 if(Object.hasOwn(frame,'posePipelineGeometryEligible')||Object.hasOwn(frame,'worldGeometryEligible')){
    out.bodyPoseOnly={registrationGeneration:frame.registrationGeneration,eligible:frame.posePipelineGeometryEligible??frame.worldGeometryEligible,
      scope:'Body tracking only. Object geometry uses camera alignment.'};
    delete out.posePipelineGeometryEligible;delete out.worldGeometryEligible;delete out.registrationGeneration;
 }
 if(data){
   out.objectBearing=data;
   out.spatialGrounding={cameraRayEvidence:data.status,
      depth:'A single bearing has no measured range. A separate landmark, floor or surface estimate can still support a provisional point.'};
 }else if(frame.spatialGrounding?.objectDepthEstablished===false){
   out.spatialGrounding={cameraRayEvidence:frame.spatialGrounding.cameraRayEvidence,
      depth:'See the selection and per-view optical evidence. An image alone gives no depth.'};
 }
 return out;
}
function view(value){
 if(!value||typeof value!=='object')return value;
 if(Array.isArray(value.observations))return {...value,observations:value.observations.map(item=>item.frame?{...item,frame:present(item.frame)}:item)};
 return value.frame?{...value,frame:present(value.frame)}:value;
}
module.exports={view,present,bearing};
