'use strict';
const {createHash}=require('node:crypto');
const {existsSync}=require('node:fs');
const {resolve,dirname}=require('node:path');
const {execFile}=require('node:child_process');
const exposure=require('./cue-memory.cjs');
const keyFor=t=>exposure.token(createHash('sha256').update(JSON.stringify(['historical-region',t.entityId,t.lastRecordedAt,t.importanceRevision])).digest('hex'),1);
function options(path,previous){
 const file=resolve(dirname(path),'../cognition/inventory.cjs');
 return require(file).snapshot(path).result.filter(e=>e.placement==='unplaced'&&!previous.has(keyFor(e)))
    .map(e=>({entityId:e.entityId,importance:e.importance,key:keyFor(e)}));
}
function lookup(cfg,scope,priorities,signal){
 if(!priorities.length||!scope.length)return;
 const script=resolve(dirname(cfg.knowledgeDb),'../question-loop-stage/priority_evidence.py');
 if(!existsSync(script))return;
 return new Promise((ok,fail)=>{
   const proc=execFile(cfg.python,['-B',script],{signal,windowsHide:true,
      env:{...require('./sensory-tools.cjs').environment({...cfg,authorizedSources:scope}),OPENBLAS_NUM_THREADS:'1',MKL_NUM_THREADS:'1',OMP_NUM_THREADS:'1'}},
      (error,out)=>{
        if(error)return fail(error);
        try{
          const v=JSON.parse(out);
          if(!v)return ok();
          if(!v.sources.every(s=>scope.includes(s)))return fail(Error('not authorized'));
          const chosen=priorities.find(x=>x.entityId===v.check.args.entityId);
          if(!chosen)return fail(Error('not a catalog selection'));
          ok({item:v,key:chosen.key});
        }catch(err){fail(err)}
      });
   proc.stdin.on('error',fail);
   proc.stdin.end(JSON.stringify({scope,priorities:priorities.map(({entityId,importance})=>({entityId,importance}))}));
 });
}
function create(cfg,agent){
 let pending=false,announced=false;
 const directory=resolve(dirname(cfg.knowledgeDb),'../question-loop-stage/wake-outcomes');
 return async function suggestion(tool,args,sources,signal){
    if(announced||pending||!sources.length||tool!=='get_knowledge')return;
    if(!['entity','entities','questions','inventory','assertion'].includes(args.kind)||args.asof||args.knownAt||args.since||args.until||args.offset)return;
    pending=true;
    try{
      let previous;
      try{previous=exposure.prior(directory,agent)}catch{previous=new Set()}
      const x=await lookup(cfg,sources,options(cfg.knowledgeDb,previous),signal);
      if(!x){announced=true;return}
      return {...x,delivered(){announced=true;pending=false},withheld(){pending=false}};
    }catch(e){pending=false;throw e}
 };
}
module.exports={keyFor,options,lookup,create};
