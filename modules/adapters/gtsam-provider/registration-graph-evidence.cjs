'use strict';
const {spawn}=require('node:child_process');const {resolve}=require('node:path');
function schema(z){return z.object({source:z.string().optional(),representation:z.enum(['ros2']).optional()}).strict()}
function query(cfg,args,sources,signal){return new Promise((resolveResult,reject)=>{
 const script=resolve(__dirname,'..','..','housebot','research','gtsam-provider','query_registration_graph.py');
 const p=spawn(cfg.python,['-B',script,'--state',cfg.state],{stdio:['pipe','pipe','ignore'],windowsHide:true,signal});let out='';p.stdout.setEncoding('utf8');p.stdout.on('data',x=>out+=x);p.on('error',reject);p.stdin.on('error',reject);p.on('close',code=>{if(code!==0)return reject(Error('Native registration graph evidence unavailable'));try{resolveResult(JSON.parse(out))}catch{reject(Error('Native registration graph evidence response unavailable'))}});
 p.stdin.end(JSON.stringify({authorizedSources:sources,source:args.registrationGraph?.source,representation:args.registrationGraph?.representation}));
})}
module.exports={schema,query};

