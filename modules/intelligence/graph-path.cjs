'use strict';
// Native graph path query over the existing canonical scoped snapshot. No new
// graph, endpoint, action, or inferred physical route.
const {spawn}=require('node:child_process');
const {join}=require('node:path');
const {createHash}=require('node:crypto');
const exact=(s)=>String(s??'').trim().toLowerCase();
function schema(z){return z.object({from:z.string().trim().min(1),to:z.string().trim().min(1),predicate:z.string().trim().min(1).optional()}).strict()}
function find(snapshot,value){
 const byId=snapshot.nodes.filter(n=>n.id===value);if(byId.length===1)return byId;
 return snapshot.nodes.filter(n=>exact(n.name)===exact(value));
}
function run(python,input,signal){return new Promise((resolve,reject)=>{
 const p=spawn(python,['-B',join(__dirname,'graph_path.py')],{stdio:['pipe','pipe','ignore'],windowsHide:true,signal});let out='';
 p.stdout.setEncoding('utf8');p.stdout.on('data',x=>out+=x);p.on('error',reject);p.stdin.on('error',reject);
 p.on('close',code=>{if(code!==0)return reject(Error('Native relationship path provider unavailable'));try{resolve(JSON.parse(out))}catch{reject(Error('Native relationship path result unavailable'))}});
 p.stdin.end(JSON.stringify(input));
})}
async function query(snapshot,path,cfg,signal){
 if(snapshot.status!=='ok')return snapshot;
 if(!path)return {status:'missing-path-endpoints',note:'Supply exact existing node names or IDs in path.from and path.to.'};
 const start=find(snapshot,path.from),end=find(snapshot,path.to);
 if(start.length!==1||end.length!==1)return {status:'unresolved-path-endpoints',from:start.map(({id,name,type})=>({id,name,type})),to:end.map(({id,name,type})=>({id,name,type})),note:'Use an exact uniquely recorded node name or ID.'};
 const nodes=new Map(snapshot.nodes.map(n=>[n.id,n]));
 const edges=snapshot.edges.filter(e=>nodes.has(e.from)&&nodes.has(e.to)&&e.status!=='withdrawn'&&(!path.predicate||e.predicate===path.predicate));
 const search={nodes:[...nodes.keys()],edges:edges.map(({from,to})=>({from,to})),from:start[0].id,to:end[0].id};
 const result=await run(cfg.python,search,signal);
 const snapshotSha256=createHash('sha256').update(JSON.stringify(snapshot)).digest('hex');
 const receipt={status:result.status,algorithm:result.algorithm,version:result.version,from:{id:start[0].id,name:start[0].name},to:{id:end[0].id,name:end[0].name},predicate:path.predicate??null,snapshotSha256,inventoryRevision:snapshot.inventoryRevision,mapFrame:snapshot.mapFrame,graphNodeCount:nodes.size,graphEdgeCount:edges.length,note:'Directed chain of current stored relationship records, including their exact status and provenance. Not a physical route, a transitive fact, or evidence of current presence. No actions executed.'};
 if(result.status!=='ok')return receipt;
 if(result.nodes[0]!==start[0].id||result.nodes.at(-1)!==end[0].id||result.hops.length!==result.nodes.length-1)throw Error('Native relationship path result incompatible with snapshot');
 receipt.nodes=result.nodes.map(id=>{const n=nodes.get(id);return {id:n.id,name:n.name,type:n.type}});
 receipt.hops=result.hops.map((indexes,i)=>({from:result.nodes[i],to:result.nodes[i+1],records:indexes.map(j=>{
   const edge=edges[j];if(!edge||edge.from!==result.nodes[i]||edge.to!==result.nodes[i+1])throw Error('Native relationship path edge mismatch');return edge;
 })}));
 return receipt;
}
module.exports={schema,query};
