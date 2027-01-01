import {spawn as spawnProcess} from 'node:child_process';
import {createInterface} from 'node:readline';
// One on-demand process per accepted call; only processed cutouts, latest-only.
export function createHostCutoutWorker({python,script,model,ffmpeg,sources,device='cpu',runtimePath='',mode='full',session,active,clock=Date.now,spawn=spawnProcess}){
 if(!['full','face'].includes(mode)||typeof active!=='function'||!active(session)||!Array.isArray(sources)||!sources.length)throw Error('Accepted host cutout configuration required');
 const seen=new Set();const args=[script,'--model',model,'--ffmpeg',ffmpeg,'--device',device,'--mode',mode];
 for(const s of sources){const u=new URL(s.url);if(!/^[A-Za-z0-9_-]{1,128}$/.test(s.id)||seen.has(s.id)||u.protocol!=='rtsp:'||!['127.0.0.1','localhost'].includes(u.hostname)||!u.port||u.username||u.password||u.search||u.hash||!/^\/[A-Za-z0-9_-]{1,120}$/.test(u.pathname))throw Error('Registered local source required');seen.add(s.id);args.push('--source',`${s.id}=${s.url}`)}
 const child=spawn(python,args,{windowsHide:true,stdio:['ignore','pipe','ignore'],env:{...process.env,PYTHONPATH:runtimePath,TORCH_FORCE_WEIGHTS_ONLY_LOAD:'1',OMP_NUM_THREADS:'2',OPENBLAS_NUM_THREADS:'2'}});let latest=null,closed=false,generation=0,received=0,lastAt=0,exit=null;
 const lines=createInterface({input:child.stdout,crlfDelay:Infinity});
 function close(){if(closed)return;closed=true;latest=null;lines.close();clearInterval(watch);try{child.kill()}catch{}}
 child.once('exit',(code)=>{exit=code;close()});child.once('error',()=>{exit='process-error';close()});
 lines.on('line',line=>{if(closed||!active(session)){close();return}if(line.length>800000)return;let m;try{m=JSON.parse(line)}catch{return}if(m.type==='empty'){latest=null;generation++;return}if(m.type!=='cutout'||m.mode!==mode||!seen.has(m.source)||typeof m.epoch!=='string'||!Number.isSafeInteger(m.sequence)||m.sequence<0||!Number.isFinite(m.ageMs)||m.ageMs<0||m.ageMs>450||typeof m.jpeg!=='string'||m.jpeg.length>750000)return;
   const now=clock();latest={...m,arrival:now,generation:++generation};lastAt=now;received++;
 });
 const watch=setInterval(()=>{if(!active(session))close()},100);watch.unref?.();
 function pull(after=-1){if(closed||!active(session)){close();return{active:false}}if(!latest||clock()-latest.arrival+latest.ageMs>450)return{active:true,frame:{type:'empty',generation}};if(latest.generation<=after)return{active:true,frame:null};const{arrival,...frame}=latest;return{active:true,frame:{...frame,ageMs:frame.ageMs+clock()-arrival}}}
 return{pull,close,stats:()=>({active:!closed,received,lastAt,exit,mode})};
}