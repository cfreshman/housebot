'use strict';
// The alias is a compact lookup key, never a replacement ledger identity.
// Only named entities in this same catalog can resolve. No fuzzy writes.
const {DatabaseSync}=require('node:sqlite');
const id=/^(entity|pin):([a-f0-9]{64})$/;
const pattern=/^@[EP]-[a-f0-9]{8}-[a-f0-9]{4}$/i;
const maybe=s=>typeof s==='string'&&/^@[EP]-/i.test(s);
function alias(entityId){
 const m=typeof entityId==='string'&&id.exec(entityId);
 return m?'@'+(m[1]==='pin'?'P':'E')+'-'+m[2].slice(0,8)+'-'+m[2].slice(-4):undefined;
}
function directory(rows){
 const lookup=new Map(),exact=new Set(),labels=new Set();
 for(const row of rows){
  exact.add(row.id);labels.add(row.label.trim().toLowerCase());
  const handle=alias(row.id)?.toLowerCase();
  if(handle)lookup.set(handle,lookup.has(handle)?null:row.id);
 }
 const fail=()=>{throw Object.assign(Error('The entity reference did not resolve uniquely. Use the exact entityId or entityRef from get_knowledge inventory or entities. No new entity was created.'),{code:'ENTITY_REFERENCE_ERROR'})};
 function read(s){
    if(typeof s!=='string')return s;
    if(id.test(s)&&!exact.has(s))fail();
    if(!maybe(s))return s;
    const key=s.toLowerCase();
    if(!pattern.test(s)||labels.has(key)||!lookup.get(key))fail();
    return lookup.get(key);
 }
 function ref(value){
    const key=alias(value);
    return key&&lookup.get(key.toLowerCase())===value&&!labels.has(key.toLowerCase())?key:undefined;
 }
 return {read,ref};
}
function open(path){
 const db=new DatabaseSync(path,{readOnly:true});
 try{db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=400');return directory(db.prepare("SELECT id,label FROM entity WHERE kind IN ('physical-entity','nonphysical-entity','spatial-pin')").all())}
 finally{db.close()}
}
function resolve(tool,args,path){
 if(!path)return args;
 const keys=['entity','entityId','relationTarget'];
 if(tool==='query_spatial_pins')keys.push('name','from','to');
 if(tool==='get_knowledge'&&args.kind==='entity')keys.push('query');
 if(tool==='pin_spatial_thing'||tool==='best_position_object')keys.push('name');
 if(tool==='entity_priorities'&&Array.isArray(args.entries))keys.push('entries');
 let registry;
 const get=()=>registry??=open(path);
 function convert(value,k){
   if(k==='entries')return value.map(v=>({...v,entityId:get().read(v.entityId)}));
   if(typeof value!=='string')return value;
   if(!maybe(value)&&!(id.test(value)&&['propose_knowledge','pin_spatial_thing','best_position_object'].includes(tool)))return value;
   return get().read(value);
 }
 const out={...args};
 for(const k of keys){
    if(!Object.hasOwn(args,k))continue;
    if(k==='name'&&maybe(args[k])&&(tool==='pin_spatial_thing'||tool==='best_position_object')){
       if(args.entityId&&get().read(args.entityId)!==get().read(args.name))throw Object.assign(Error('Name and entity ID refer to different records.'),{code:'ENTITY_REFERENCE_ERROR'});
       out.entityId=get().read(args.name);delete out.name;
    }else out[k]=convert(args[k],k);
 }
 return out;
}
function present(tool,value,path){
 if(!path||!value||!['get_knowledge','entity_priorities','query_spatial_pins','propose_knowledge','pin_spatial_thing','define_entity'].includes(tool))return value;
 const has=v=>id.test(v?.entityId)||id.test(v?.pinId)||id.test(v?.entity_id)||id.test(v?.id);
 if(!has(value)&&!has(value.entity)&&!value.result?.some?.(has)&&!value.pins?.some?.(has))return value;
 const registry=open(path);
 function row(v){
    if(!has(v))return v;
    const current=[v.entityId,v.pinId,v.entity_id,v.id].find(q=>id.test(q));
    const entityRef=registry.ref(current);
    return entityRef?{entityRef,...v}:v;
 }
 let out=row(value);
 if(value.entity&&has(value.entity))out={...out,entity:row(value.entity)};
 for(const k of ['result','pins'])if(Array.isArray(value[k]))out={...out,[k]:value[k].map(row)};
 return out;
}
module.exports={alias,pattern,directory,open,resolve,present};
