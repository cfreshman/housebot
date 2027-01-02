import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';
import {randomUUID} from 'node:crypto';
// One local provider process. Caller injects the normal private credentials
// and absolute Python/worker paths. No logs or secret-bearing command args.
export function createTapoClient({python,worker,env,launch=spawn,timeoutMs=20000}){
 let child=null,reader=null;const waiting=new Map();
 function close(){
  const c=child;child=null;reader?.close();reader=null;if(c)c.kill();
  for(const p of waiting.values()){clearTimeout(p.timer);p.reject(Error('Tapo provider closed'))}waiting.clear();
 }
 function open(){
  if(child)return;
  const c=child=launch(python,['-B','-u',worker],{windowsHide:true,env:{...process.env,...env},stdio:['pipe','pipe','ignore']});
  reader=createInterface({input:c.stdout});reader.on('line',line=>{try{const v=JSON.parse(line),p=waiting.get(v.id);if(!p)return;waiting.delete(v.id);clearTimeout(p.timer);v.ok===true?p.resolve(v.data):p.reject(Error('Tapo '+(v.error||'unavailable')))}catch{close()}});
  c.on('error',()=>{if(child===c)close()});c.on('exit',()=>{if(child===c)close()});
 }
 function request(op,input={}){
  open();const id=randomUUID(),c=child;
  return new Promise((resolve,reject)=>{const timer=setTimeout(()=>{waiting.delete(id);reject(Error('Tapo provider response unavailable'))},timeoutMs);timer.unref?.();waiting.set(id,{resolve,reject,timer});c.stdin.write(JSON.stringify({id,op,...input})+'\n',error=>{if(error&&child===c)close()})});
 }
 async function register(controller){
  const {devices}=await request('discover');
  for(const desc of devices)controller.register({...desc,adapter:{read:()=>request('read',{endpoint:desc.id}),write:state=>request('write',{endpoint:desc.id,state})}});
  return devices;
 }
 return {register,close};
}
