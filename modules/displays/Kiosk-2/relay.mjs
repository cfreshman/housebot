// Called only after the existing archive server's pinned mTLS authentication.
import http from 'node:http';
export async function relayKiosk2(req,res){
 if(!req.url?.startsWith('/kiosk2/'))return false;
 const path=req.url.slice('/kiosk2'.length);
 const get=req.method==='GET'&&(/^\/(?:viewer\.js|style\.css|render-worker\.js|api\/catalog)?$/.test(path)||/^\/api\/source\/[0-9a-f]{64}$/.test(path));
 const post=req.method==='POST'&&/^\/api\/archive\?source=[0-9a-f]{64}&seed=\d{1,10}$/.test(path)&&req.headers['content-type']==='image/png';
 if(!get&&!post){res.writeHead(404);res.end();return true}
 if(post&&(!/^\d+$/.test(req.headers['content-length']||'')||Number(req.headers['content-length'])>12*1024*1024)){res.writeHead(413);res.end();return true}
 await new Promise(resolve=>{
  const headers=post?{'Content-Type':'image/png','Content-Length':req.headers['content-length'],Origin:'http://127.0.0.1:18771'}:{};
  const q=http.request({hostname:'127.0.0.1',port:18771,path,method:req.method,headers},r=>{
   res.writeHead(r.statusCode,r.headers);r.pipe(res);r.once('end',resolve);r.once('error',()=>{res.destroy();resolve()})
  });
  q.once('error',()=>{if(!res.headersSent)res.writeHead(502);res.end();resolve()});
  req.once('aborted',()=>q.destroy());res.once('close',()=>q.destroy());
  if(post)req.pipe(q);else q.end();
 });
 return true
}
