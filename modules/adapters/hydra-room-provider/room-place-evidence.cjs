'use strict';
const {spawn}=require('node:child_process');const {resolve}=require('node:path');
function schema(z){return z.object({layer:z.enum(['rooms','places','all']).optional(),nativeId:z.string().optional(),edgeOffset:z.number().int().nonnegative().optional(),edgeLimit:z.number().int().positive().optional()}).strict()}
function query(cfg,args,signal){return new Promise((resolveResult,reject)=>{
 const script=resolve(__dirname,'..','..','housebot','research','hydra-room-provider','query_room_place.py');
 const p=spawn(cfg.python,['-B',script,'--state',cfg.state],{stdio:['pipe','pipe','ignore'],windowsHide:true,signal});let out='';p.stdout.setEncoding('utf8');p.stdout.on('data',x=>out+=x);p.on('error',reject);p.stdin.on('error',reject);p.on('close',code=>{if(code!==0)return reject(Error('Native room-place evidence unavailable'));try{resolveResult(JSON.parse(out))}catch{reject(Error('Native room-place evidence response unavailable'))}});
 p.stdin.end(JSON.stringify({...args.roomPlace,limit:args.limit,offset:args.offset}));
})}
module.exports={schema,query};

