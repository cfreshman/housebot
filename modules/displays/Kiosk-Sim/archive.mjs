// Only called AFTER the existing KioskArchive pinned mTLS authorization.
import {readdir,lstat,readFile} from 'node:fs/promises';
import {createReadStream,existsSync} from 'node:fs';
import {join,resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
const ID=/^[a-f0-9]{64}$/;
const HERE=dirname(fileURLToPath(import.meta.url));
export const defaultRoot=()=>resolve(process.env.KIOSKSIM_ARCHIVE||(process.platform==='win32'&&existsSync('E:\\')?'E:\\turtle-hares\\kiosk-sim-archive':join(HERE,'..','work','kiosk-sim-archive')));
export function parseRange(raw,size){
 if(!raw)return {status:200,start:0,end:size-1};
 const m=/^bytes=(\d*)-(\d*)$/.exec(raw);if(!m||!m[1]&&!m[2])return null;
 let start,end;
 if(!m[1]){const n=Number(m[2]);if(!Number.isSafeInteger(n)||n<=0)return null;start=Math.max(0,size-n);end=size-1}
 else{start=Number(m[1]);end=m[2]?Number(m[2]):size-1;if(!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||start>=size||end<start)return null;end=Math.min(end,size-1)}
 return {status:206,start,end}
}
export function makeSimArchive(root=defaultRoot()){
 const base=resolve(root),cache=new Map();
 async function lookup(id){
  if(!ID.test(id))throw Error('Invalid id');
  const dir=join(base,id),mf=join(dir,'manifest.json'),video=join(dir,'art.mp4');
  const ds=await lstat(dir),ms=await lstat(mf),vs=await lstat(video);
  if(!ds.isDirectory()||ds.isSymbolicLink()||!ms.isFile()||ms.isSymbolicLink()||!vs.isFile()||vs.isSymbolicLink())throw Error('Invalid file');
  const m=JSON.parse(await readFile(mf,'utf8'));
  if(m.version!==1||m.kind!=='sim'||m.id!==id||m.videoSha256!==id||m.videoBytes!==vs.size||vs.size<1||typeof m.title!=='string'||!m.title.trim()||typeof m.completedAt!=='string'||!Number.isFinite(Date.parse(m.completedAt))||m.durationSeconds!==900||!Number.isSafeInteger(m.seed)||m.seed<0||m.seed>0xffffffff)throw Error('Invalid manifest');
  const key=vs.mtimeMs+':'+vs.size+':'+ms.mtimeMs;
  if(cache.get(id)!==key){
    const h=createHash('sha256');for await(const b of createReadStream(video))h.update(b);
    if(h.digest('hex')!==id)throw Error('Checksum mismatch');cache.set(id,key)
  }
  return {manifest:{id,title:m.title,seed:m.seed,completedAt:m.completedAt,durationSeconds:m.durationSeconds,videoSha256:id,videoBytes:vs.size,family:m.family,direction:m.direction,palette:m.palette},video}
 }
 function json(res,status,obj){
  const b=Buffer.from(JSON.stringify(obj));res.writeHead(status,{'Content-Type':'application/json','Content-Length':b.length,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});res.end(b)
 }
 return async function handle(req,res){
  const raw=req.url||'';if(!raw.startsWith('/kiosksim/'))return false;
  let u;try{u=new URL(raw,'http://127.0.0.1')}catch{json(res,400,{error:'Invalid Sim route'});return true}
  if(req.method!=='GET'&&req.method!=='HEAD'){json(res,405,{error:'Unsupported method'});return true}
  if(u.pathname==='/kiosksim/catalog'){
   if(req.method!=='GET'){json(res,405,{error:'Unsupported method'});return true}
   const after=Number(u.searchParams.get('after')||0);
   if(!Number.isSafeInteger(after)||after<0){json(res,400,{error:'Invalid cutoff'});return true}
   const rows=[];
   try{
    for(const e of await readdir(base,{withFileTypes:true})){
     if(!ID.test(e.name)||!e.isDirectory()||e.isSymbolicLink())continue;
     try{const mf=join(base,e.name,'manifest.json'),ms=await lstat(mf);if(!ms.isFile()||ms.isSymbolicLink())continue;const m=JSON.parse(await readFile(mf,'utf8'));if(Date.parse(m.completedAt)<=after)continue;rows.push((await lookup(e.name)).manifest)}catch{}
    }
   }catch(e){if(e.code!=='ENOENT'){json(res,503,{error:'Sim catalogue unavailable'});return true}}
   rows.sort((a,b)=>Date.parse(a.completedAt)-Date.parse(b.completedAt)||a.id.localeCompare(b.id));json(res,200,rows);return true
  }
  const match=/^\/kiosksim\/video\/([a-f0-9]{64})$/.exec(u.pathname);
  if(!match||u.search){json(res,404,{error:'Not found'});return true}
  try{
   const {manifest:m,video}=await lookup(match[1]);const size=m.videoBytes,etag='"'+m.id+'"';
   const range=parseRange(req.headers['if-range']&&req.headers['if-range']!==etag?null:req.headers.range,size);
   if(!range){res.writeHead(416,{'Content-Range':'bytes */'+size,'Accept-Ranges':'bytes','Content-Length':'0','Cache-Control':'no-store'});res.end();return true}
   const headers={'Content-Type':'video/mp4','Content-Length':range.end-range.start+1,'Accept-Ranges':'bytes','X-Archive-Sha256':m.id,'ETag':etag,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'};
   if(range.status===206)headers['Content-Range']='bytes '+range.start+'-'+range.end+'/'+size;
   res.writeHead(range.status,headers);
   if(req.method==='HEAD'){res.end();return true}
   const stream=createReadStream(video,{start:range.start,end:range.end});stream.once('error',()=>res.destroy());res.once('close',()=>stream.destroy());stream.pipe(res);
  }catch(e){if(!res.headersSent)json(res,404,{error:'Completed simulation unavailable'});else res.destroy()}
  return true
 }
}
