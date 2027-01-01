'use strict';
// Use the same revision, recalibration and camera checks as a full pin read.
// Give the spatial part its own provenance, not the date of the latest fact.
function exactName(path,query){
 if(typeof query!=='string'||!query.trim())return;
 // Interpret a whole registry label as a second address for a lookup. Leave
 // the lexical and relational result set intact, including competing names.
 const matchKey=text=>text.normalize('NFKC').trim().toLowerCase().replace(/\s+/gu,' ');
 let db;
 try{
  const {DatabaseSync}=require('node:sqlite');
  db=new DatabaseSync(path,{readOnly:true});
  db.exec('PRAGMA busy_timeout=1500; PRAGMA query_only=ON;');
  const key=matchKey(query);
  const names=db.prepare("SELECT id,label FROM entity WHERE kind IN ('physical-entity','nonphysical-entity','spatial-pin')").all();
  const matched=names.filter(n=>matchKey(n.label)===key);
  return matched.length===1?matched[0].id:undefined;
 }finally{db?.close()}
}
async function withPlacement(view,args,cfg,z,signal){
 let id=args.entityId;
 if(!id&&!args.category&&!args.source&&!args.evidenceId&&!args.offset){
  try{id=exactName(cfg.knowledgeDb,args.query)}
  catch{return {...view,placementLookupStatus:'unavailable'}}
 }
 if(!id||!cfg.spatialPinScript||view?.status!=='ok'||!Array.isArray(view.result)||
    args.category&&args.category!=='fact'||args.source||args.evidenceId||
    args.offset||!/^(entity|pin):[0-9a-f]{64}$/.test(id))return view;
 const read={operation:'resolve',name:id,asof:view.asof,knownAt:view.knownAt};
 try{
  const {queryPins}=require('./spatial-pin-tool.cjs');
  const result=await queryPins(z,read,cfg,{signal});
  if(result.status==='not-pinned')return view;
  if(result.status!=='resolved'||result.active?.length!==1)return {...view,
    recordedPlacement:{status:result.status,read}};
  const r=result.active[0],g=r.value.geometry;
  const sources=[...new Set((g.views||[]).map(v=>v.source))];
  if(r.entity_id!==id||sources.some(s=>!s||!cfg.authorizedSources.includes(s)))return view;
  const recordedPlacement={status:r.status,entityId:id,lookup:args.entityId?'entity ID':'exact registry name',revisionId:r.id,
    name:r.label,geometryType:g.type,sources,coordinateFrame:r.value.coordinateFrame,units:r.value.units,
    mapTransformSha256:r.value.mapTransformSha256,mapCompatible:r.mapCompatible===true,
    ...(r.mapCompatible===true?{centerXYZ:g.centerXYZ,radius:g.radius}:{coordinatesWithheld:true}),uncertainty:g.uncertainty,
    observedAt:r.value.lastRegionObservedAt,recordedAt:new Date(r.recorded_at*1000).toISOString(),
    evidenceIds:r.evidence.map(e=>e.id),currentPresence:'unknown',
    ...(r.placementSupport?.historicalSurface?{surface:r.placementSupport.historicalSurface}:{}),
    ...(r.mapCompatible?{}:{warning:'Historical coordinates do not match the current map.'}),read};
  return {recordedPlacement,...view};
 }catch(error){
  if(signal?.aborted)throw error;
  return {...view,recordedPlacement:{status:'unavailable',read}};
 }
}
module.exports={withPlacement};
