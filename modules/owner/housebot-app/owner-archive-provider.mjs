import {spawn} from 'node:child_process';import {randomUUID} from 'node:crypto';import {delimiter} from 'node:path';
const CHUNK=1_000_000,MAX_WINDOW=12_000_000;
export function createOwnerArchiveProvider({python,script,state,modules,authorize,clock=Date.now,runWorker=null}){
 if(typeof authorize!=='function')throw Error('Owner archive scope required');
 const windows=new Map(),busy=new Set(),cache=new Map();let total=0;
 const prune=()=>{for(const [id,w] of windows)if(w.expires<=clock()){total-=w.bytes.length;windows.delete(id)}};
 const remove=id=>{const w=windows.get(id);if(w){total-=w.bytes.length;windows.delete(id)}};
 const worker=runWorker||((input)=>new Promise((resolve,reject)=>{
  const p=spawn(python,['-B',script,state],{windowsHide:true,shell:false,stdio:['pipe','pipe','pipe'],env:{...process.env,PYTHONPATH:[modules,process.env.PYTHONPATH].filter(Boolean).join(delimiter)}});let chunks=[],size=0,done=false;
  const finish=(e,x)=>{if(done)return;done=true;clearTimeout(timer);e?reject(e):resolve(x)};
  const timer=setTimeout(()=>{p.kill();finish(Error('Archive request timed out'))},17000);
  p.stderr.resume();p.on('error',e=>finish(e));p.stdin.on('error',e=>finish(e));
  p.stdout.on('data',b=>{size+=b.length;if(size>18_000_000){p.kill();finish(Error('Archive window exceeds transport'));return}chunks.push(b)});
  p.on('close',code=>{if(code!==0)return finish(Error('Archive data unavailable'));try{const x=JSON.parse(Buffer.concat(chunks).toString('utf8'));finish(null,x)}catch(e){finish(e)}});p.stdin.end(JSON.stringify(input));
 }));
 async function provide(req,ctx){
  const owner=await authorize(ctx);if(!owner||ctx?.active?.()===false)throw Error('Owner archive unavailable');
  prune();const input=req?.input??{};
  if(req.op==='archive.window.close'){const w=windows.get(input.id);if(w?.owner===owner)remove(input.id);return {closed:true}}
  if(req.op==='archive.window.chunk'){
   const w=windows.get(input.id);if(!w||w.owner!==owner||!Number.isSafeInteger(input.offset)||input.offset<0||input.offset%CHUNK||input.offset>=w.bytes.length)throw Error('Archive window unavailable');
   w.expires=clock()+60000;return {id:input.id,offset:input.offset,byteLength:w.bytes.length,bytes:new Uint8Array(w.bytes.subarray(input.offset,input.offset+CHUNK))};
  }
  if(!['archive.sources','archive.timeline','archive.window.open'].includes(req.op))throw Error('Unknown archive request');
  const op=req.op==='archive.sources'?'sources':req.op==='archive.timeline'?'timeline':'window';
  const key=JSON.stringify([owner,op,input]);if(op==='timeline'){const c=cache.get(key);if(c&&c.expires>clock())return c.value}
  if(busy.has(owner))throw Error('Archive reader busy');busy.add(owner);
  try{
   const x=await worker({...input,op});
   if(ctx?.active?.()===false||await authorize(ctx)!==owner)throw Error('Owner archive unavailable');
   if(op==='timeline'){cache.set(key,{value:x,expires:clock()+30000});while(cache.size>8)cache.delete(cache.keys().next().value);return x}
   if(op!=='window')return x;
   const {bytesBase64,...meta}=x,b=Buffer.from(bytesBase64||'','base64');if(b.length!==x.byteLength||b.length>MAX_WINDOW)throw Error('Invalid archive playback package');
   for(const [id,w] of windows)if(w.owner===owner&&windows.size>=2)remove(id);
   while(total+b.length>2*MAX_WINDOW&&windows.size)remove(windows.keys().next().value);
   const id=randomUUID();windows.set(id,{owner,bytes:b,expires:clock()+60000});total+=b.length;
   return {...meta,id,chunkSize:CHUNK};
  }finally{busy.delete(owner)}
 }
 return {provide,close(){windows.clear();cache.clear();total=0}};
}
