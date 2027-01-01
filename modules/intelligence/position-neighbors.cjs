'use strict';
// Compare in the same coordinate system. Landmark matches and identical
// estimates are not independent observations. No new pin or inferred identity.
const {DatabaseSync}=require('node:sqlite');
const valid=v=>Array.isArray(v)&&v.length===3&&v.every(Number.isFinite);
const digest=v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v);
const radius=v=>Number.isFinite(v)&&v>=0?v:undefined;
function nearby(db,map,allowed){
 const records=[];
 if(!digest(map?.mapTransformSha256)||!map.coordinateFrame||!map.units||!allowed.length)return records;
 const rows=db.prepare(`SELECT a.id revisionId,e.id entityId,e.label name,a.value_json data
      FROM assertion a JOIN entity e ON e.id=a.entity_id
      WHERE a.semantics='named-spatial-pin' AND e.kind IN ('physical-entity','spatial-pin')
        AND a.valid_from<=? AND a.recorded_at<=?
        AND json_extract(a.value_json,'$.mapTransformSha256')=?
        AND NOT EXISTS (SELECT 1 FROM claim_withdrawal w WHERE w.assertion_id=a.id)
        AND NOT EXISTS (SELECT 1 FROM claim_correction c WHERE c.prior_id=a.id)
        AND NOT EXISTS (SELECT 1 FROM relation r WHERE r.target_id=a.id AND r.kind='revises-spatial-pin')
      ORDER BY a.id`);
 const at=Date.now()/1000;
 for(const r of rows.iterate(at,at,map.mapTransformSha256)){
    const v=JSON.parse(r.data),g=v.geometry;
    if(v.coordinateFrame!==map.coordinateFrame||v.units!==map.units||!valid(g?.centerXYZ)||
       g.type==='projected-search-sphere'||g.scanContext?.firstFace==='back'||!g.views?.length)continue;
    const sources=[...new Set(g.views.map(x=>x.source))];
    if(!sources.every(s=>s&&allowed.includes(s)))continue;
    records.push({entityId:r.entityId,name:r.name,revisionId:r.revisionId,point:g.centerXYZ,
      observedAt:v.lastRegionObservedAt||v.lastSeenAt,storedRadius:radius(g.locationUncertainty?.mapRadius),sources});
 }
 return records;
}
function compare(estimate,records,scale){
 if(!valid(estimate?.centerXYZ))return;
 const args=estimate.pin?.args||estimate.pin?.candidateArguments;
 const target=args?.entityId,own=radius(estimate.radiusUnit==='map'?estimate.radius:args?.radiusUnit==='map'?args.radius:null);
 const hits=[];
 for(const record of records){
   if(record.entityId===target)continue;
   const gap=Math.hypot(...record.point.map((x,i)=>x-estimate.centerXYZ[i]));
   const withinEstimate=own!==undefined?gap<=own:undefined;
   const withinStored=record.storedRadius!==undefined?gap<=record.storedRadius:undefined;
   if(withinEstimate||withinStored||gap===0)hits.push({record,gap,withinEstimate,withinStored});
 }
 hits.sort((a,b)=>a.gap-b.gap);
 if(!hits.length)return;
 const describe=({record,gap,withinEstimate,withinStored})=>{
   const {point,...prior}=record;
   return {...prior,separationMap:gap,priorInsideEstimate:withinEstimate,estimateInsidePrior:withinStored,
      ...(Number.isFinite(scale)&&scale>0?{approximateSeparationMeters:gap*scale}:{})};
 };
 const [nearest,...others]=hits.map(describe);
 return {...nearest,centersInEitherRadius:hits.length,
    ...(others.length?{otherHistoricalPins:others}:{}),
    meaning:'Historical pins with a center inside either uncertainty radius, nearest first. These could be neighbors, aliases or shared depth errors. Compare the original evidence before assigning an identity or a relationship.'};
}
function attach(cfg,map,items,allowed=cfg.authorizedSources||[]){
 const active=items.filter(x=>valid(x?.centerXYZ));
 if(!active.length||!cfg.knowledgeDb)return;
 let db;
 try{
   db=new DatabaseSync(cfg.knowledgeDb,{readOnly:true});
   db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=100; BEGIN');
   const records=nearby(db,map,allowed);
   for(const target of active){
     const hit=compare(target,records,map.metersPerMapUnit);
     if(hit)target.neighboringPin=hit;
   }
 }catch{/* An optional comparison must not hide a valid measurement. */}
 finally{db?.close()}
}
function scope(items,allowed){
 const required=new Set();
 for(const item of items){
   const hint=item?.neighboringPin;
   if(!hint)continue;
   if(!hint.sources.every(s=>allowed.includes(s)))delete item.neighboringPin;
   else {
     for(const s of hint.sources)required.add(s);
     if(hint.otherHistoricalPins){
       const available=hint.otherHistoricalPins.filter(pin=>pin.sources.every(s=>allowed.includes(s)));
       hint.centersInEitherRadius=1+available.length;
       if(available.length)hint.otherHistoricalPins=available;
       else delete hint.otherHistoricalPins;
       for(const pin of available)for(const s of pin.sources)required.add(s);
     }
   }
 }
 return [...required];
}
module.exports={nearby,compare,attach,scope};
