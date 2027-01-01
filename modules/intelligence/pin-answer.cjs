'use strict';
// One current spatial answer, backed by the complete response on the same
// scoped page channel. Do not turn the center of a search into an object.
function summarize(row){
 const v=row.value,g=v.geometry;
 const compatible=row.mapCompatible===true;
 const search=g.type==='projected-search-sphere';
 const reverse=g.type==='historical-scan-surface-point'&&g.scanContext?.firstFace==='back';
 const meaning=search?'Search area only. The object was never localized by this region.':
   reverse?'Back of a historical surface. Target depth unresolved.':
   g.type==='conditional-floor-contact'?'Assumes a whole upright object with its base visible on the floor.':
   g.type==='measured-map-anchor'?'Historical map anchor. Check the current identity separately.':
   'Conditional position. Verify what was observed and whether the depth belongs to the target.';
 const center=g.centerXYZ;
 const radius=g.radius;
 const point=compatible&&Array.isArray(center)&&center.length===3&&center.every(Number.isFinite)?center:undefined;
 const current={revisionId:row.id,status:row.status,mapCompatible:compatible,conditionCheck:row.conditionCheck,
   positionKind:g.type,meaning,centerXYZ:point,radius:point?radius:undefined,
   radiusKind:search?'search-region':row.radiusKind,radiusInUnits:row.radiusInUnits,
   locationUncertainty:g.locationUncertainty,objectIdentityVerified:v.objectIdentityVerified===true,
   currentPresence:row.currentWorldPresence||'unknown',observedAt:v.lastRegionObservedAt||v.lastSeenAt,
   coordinateFrame:v.coordinateFrame,mapTransformSha256:v.mapTransformSha256,
   decisionEvidenceIds:v.decisionEvidenceIds,evidenceIds:(row.evidence||[]).map(e=>e.id),
   basis:g.uncertainty||row.placementSupport?.basis,issue:row.mapCompatibilityReason};
 if(point){
   current.checkArea={
     tool:'ask_decision',
     ...(Number.isFinite(radius)&&radius>0?{worldRegion:{point,radius}}:{point,needs:'Choose a positive search radius in map units around the point.'}),
     use:'Use worldRegion in place of source. Add your own visibility or appearance questions. Camera selection will check calibration and project the search center into available images. A center can be obstructed. To distinguish one named object from another, supply identifying features or an original reference. A name alone gives the judge no visual reference.'};
 }
 return current;
}
function project(value,args,pages,sources){
 if(args.operation!=='resolve'||args.detail==='full'||!pages?.keep||
   !['resolved','ambiguous'].includes(value?.status)||!Array.isArray(value.history)||!value.active?.length)return value;
 const active=value.active.map(summarize);
 const result={status:value.status,detail:'brief',name:value.name,pinId:value.pinId,active,scale:value.scale,
    revisionCount:value.history.length,note:value.note};
 const encoded=JSON.stringify(value);
 if(Buffer.byteLength(JSON.stringify(result))+240>=Buffer.byteLength(encoded))return value;
 result.fullRead=pages.keep('query_spatial_pins',encoded,sources);
 result.expand='Use get_knowledge with fullRead for all original revisions, evidence and scan geometry.';
 return result;
}
module.exports={project,summarize};
