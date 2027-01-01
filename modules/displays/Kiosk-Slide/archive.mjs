// Called only after the existing archive listener verifies the pinned Mac client.
import {openSlideArchive} from './core.mjs'
export function makeSlideArchive(root){
 const archive=openSlideArchive(root)
 function send(res,status,body,type='application/json',extra={}){
  const bytes=Buffer.isBuffer(body)?body:Buffer.from(JSON.stringify(body))
  res.writeHead(status,{'Content-Type':type,'Content-Length':bytes.length,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',...extra});res.end(bytes)
 }
 return async function(req,res){
  if(!req.url?.startsWith('/kioskslide/'))return false
  try{
   const u=new URL(req.url,'http://127.0.0.1')
   if(req.method!=='GET'){send(res,405,{error:'Read-only slide archive'});return true}
   if(u.pathname==='/kioskslide/catalog'){const after=Number(u.searchParams.get('after')||0);if(!Number.isSafeInteger(after)||after<0){send(res,400,{error:'Invalid cutoff'});return true}send(res,200,await archive.catalogue(after));return true}
   const match=/^\/kioskslide\/(source|preview)\/([a-f0-9]{64})$/.exec(u.pathname)
   if(!match||u.search){send(res,404,{error:'Slide unavailable'});return true}
   const art=await archive.artifact(match[2],match[1]);send(res,200,art.bytes,match[1]==='source'?'text/plain; charset=utf-8':'image/png',{'X-Archive-Sha256':art.sha256,ETag:'"'+art.sha256+'"'})
  }catch{if(!res.headersSent)send(res,404,{error:'Verified slide unavailable'});else res.destroy()}
  return true
 }
}

