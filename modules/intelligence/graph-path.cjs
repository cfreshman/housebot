'use strict';
// Native graph path query over the existing canonical scoped snapshot. No new
// graph, endpoint, action, or inferred physical route.
const {spawn}=require('node:child_process');
const {join,resolve:resolvePath}=require('node:path');
const {existsSync}=require('node:fs');
const {createHash}=require('node:crypto');
const exact=(s)=>String(s??'').trim().toLowerCase();
function schema(z){const name=z.string().trim().min(1);return z.object({from:name,to:name,predicate:name.optional(),via:z.array(name).optional(),legPredicates:z.array(name.nullable()).optional()}).strict()}
function find(snapshot,value){
 const byId=snapshot.nodes.filter(n=>n.id===value);if(byId.length===1)return byId;
 return snapshot.nodes.filter(n=>exact(n.name)===exact(value));
}
function run(python,input,signal,constrained=false){return new Promise((resolve,reject)=>{
 const source=join(__dirname,'graph_plan.py');
 const script=constrained?(existsSync(source)?source:resolvePath(__dirname,'../../housebot/research/standard-task-planner/graph_plan.py')):join(__dirname,'graph_path.py');
 const p=spawn(python,['-B',script],{stdio:['pipe','pipe','ignore'],windowsHide:true,signal});let out='';
 p.stdout.setEncoding('utf8');p.stdout.on('data',x=>out+=x);p.on('error',reject);p.stdin.on('error',reject);
 p.on('close',code=>{if(code!==0)return reject(Error('Native relationship path provider unavailable'));try{resolve(JSON.parse(out))}catch{reject(Error('Native relationship path result unavailable'))}});
 p.stdin.end(JSON.stringify(input));
})}
async function query(snapshot,path,cfg,signal){
 if(snapshot.status!=='ok')return snapshot;
 if(!path)return {status:'missing-path-endpoints',note:'Supply exact existing node names or IDs in path.from and path.to.'};
 const start=find(snapshot,path.from),end=find(snapshot,path.to);
 if(start.length!==1||end.length!==1)return {status:'unresolved-path-endpoints',from:start.map(({id,name,type})=>({id,name,type})),to:end.map(({id,name,type})=>({id,name,type})),note:'Use an exact uniquely recorded node name or ID.'};
 const via=(path.via??[]).map(v=>find(snapshot,v));
 if(via.some(v=>v.length!==1))return {status:'unresolved-path-waypoints',waypoints:via.map(v=>v.map(({id,name,type})=>({id,name,type}))),note:'Use exact uniquely recorded waypoint names or IDs.'};
 const legPredicates=path.legPredicates??Array(via.length+1).fill(null);if(legPredicates.length!==via.length+1)return {status:'invalid-leg-predicates',note:'Supply one predicate (or null) per leg from start through waypoints to end.'};
 const constrained=via.length>0||path.legPredicates!==undefined;
 const nodes=new Map(snapshot.nodes.map(n=>[n.id,n]));
 const edges=snapshot.edges.filter(e=>nodes.has(e.from)&&nodes.has(e.to)&&e.status!=='withdrawn'&&(!path.predicate||e.predicate===path.predicate));
 const search={nodes:[...nodes.keys()],edges:edges.map(({from,to,predicate})=>({from,to,predicate})),from:start[0].id,to:end[0].id,...(constrained?{via:via.map(v=>v[0].id),legPredicates}:{})};
 let result;
 try{result=await run(constrained?(cfg.planningPython||process.env.HOUSEBOT_PLANNING_PYTHON||cfg.python):cfg.python,search,signal,constrained)}catch(e){if(!constrained||signal?.aborted)throw e;return {status:'native-constrained-planner-unavailable',note:'Install the released Fast Downward/Unified Planning provider and configure planningPython. No unconstrained result was substituted.'};}
 if(!result||typeof result.status!=='string'||typeof result.algorithm!=='string')throw Error('Native relationship path result has invalid shape');
 const snapshotSha256=createHash('sha256').update(JSON.stringify(snapshot)).digest('hex');
 const receipt={status:result.status,algorithm:result.algorithm,version:result.version,from:{id:start[0].id,name:start[0].name},to:{id:end[0].id,name:end[0].name},predicate:path.predicate??null,snapshotSha256,inventoryRevision:snapshot.inventoryRevision,mapFrame:snapshot.mapFrame,graphNodeCount:nodes.size,graphEdgeCount:edges.length,note:'Directed chain of current stored relationship records, including their exact status and provenance. Not a physical route, a transitive fact, or evidence of current presence. No actions executed.'};
 if(constrained){Object.assign(receipt,{via:via.map(v=>({id:v[0].id,name:v[0].name})),legPredicates,fullValidation:result.fullValidation,plannerStatus:result.plannerStatus,validatorVersion:result.validatorVersion,translatorVersion:result.translatorVersion,solveMs:result.solveMs,virtualReadCursor:true,note:'Advisory directed chain of current stored relationship records through ordered waypoints and predicates. Native symbolic validation concerns the read cursor only; it does not establish physical routes, transitive facts, current presence or actions.'});}
 if(result.status!=='ok')return receipt;
 if(result.nodes[0]!==start[0].id||result.nodes.at(-1)!==end[0].id||result.hops.length!==result.nodes.length-1)throw Error('Native relationship path result incompatible with snapshot');
 if(constrained){const targets=[...via.map(v=>v[0].id),end[0].id];let previous=0;if(result.fullValidation!=='ValidationResultStatus.VALID'||!Array.isArray(result.legBoundaries)||result.legBoundaries.length!==targets.length)throw Error('Native constrained plan not validated');result.legBoundaries.forEach((b,i)=>{if(!Number.isInteger(b)||b<previous||b>result.hops.length||result.nodes[b]!==targets[i])throw Error('Native waypoint receipt differs');previous=b});if(previous!==result.hops.length)throw Error('Native plan trailing steps');receipt.legBoundaries=result.legBoundaries;}
 receipt.nodes=result.nodes.map(id=>{const n=nodes.get(id);return {id:n.id,name:n.name,type:n.type}});
 receipt.hops=result.hops.map((indexes,i)=>({from:result.nodes[i],to:result.nodes[i+1],records:indexes.map(j=>{
   const edge=edges[j];const leg=constrained?result.legBoundaries.findIndex(b=>i<b):-1;const predicate=leg<0?null:legPredicates[leg];if(!edge||edge.from!==result.nodes[i]||edge.to!==result.nodes[i+1]||(predicate!==null&&edge.predicate!==predicate))throw Error('Native relationship path edge mismatch');return edge;
 })}));
 return receipt;
}
module.exports={schema,query};
