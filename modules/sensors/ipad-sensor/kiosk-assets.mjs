import {createHash} from 'node:crypto';
const allowed=new Set(['/item','/source','/slide-source','/glb','/wiki-qr','/sim-video','/foreground-meta','/foreground-data']);
const chunk=262144,maxAsset=64*1024*1024;
export function wrapKioskAssets(execute,{authorizeDisplay,origin='http://127.0.0.1:18776',fetchImpl=fetch}={}){
 if(origin!=='http://127.0.0.1:18776')throw Error('Expected local Unified Kiosk');
 let cached=null;
 const get=async(path,headers={})=>fetchImpl(origin+path,{headers,redirect:'error',signal:AbortSignal.timeout(10000)});
 return async(viewer,m,body)=>{
  if(m.type!=='kiosk-asset')return execute(viewer,m,body);
  if(body.length||!allowed.has(m.path)||typeof m.token!=='string'||!await authorizeDisplay(viewer,m.sourceId)||!Number.isSafeInteger(m.offset)||m.offset<0)return {ok:false,error:'Invalid Kiosk artifact request'};
  const state=await get('/status').then(r=>r.json());if(state.current?.token!==m.token)return {ok:false,error:'Kiosk item changed'};
  const target=m.path+'?token='+encodeURIComponent(m.token),key=target;
  if(m.path==='/sim-video'){
   const r=await get(target,{Range:'bytes='+m.offset+'-'+(m.offset+chunk-1)});
   if(r.status!==206)return {ok:false,error:'Kiosk video range unavailable'};
   const content=r.headers.get('content-range')?.match(/^bytes (\d+)-(\d+)\/(\d+)$/),total=Number(content?.[3]);
   if(!content||Number(content[1])!==m.offset||!Number.isSafeInteger(total)||total<0)return {ok:false,error:'Kiosk video range invalid'};
   const data=new Uint8Array(await r.arrayBuffer());if(data.length!==Number(content[2])-m.offset+1||data.length>chunk)return {ok:false,error:'Invalid Kiosk video range'};
   return {meta:{ok:true,type:'kiosk-asset',offset:m.offset,total,status:200,mime:'video/mp4',sha256:r.headers.get('x-archive-sha256')},body:data};
  }
  if(cached?.key!==key||m.offset===0){
   const r=await get(target),status=r.status;
   if([202,204].includes(status))return {meta:{ok:true,type:'kiosk-asset',offset:0,total:0,status,mime:r.headers.get('content-type')||'application/octet-stream'},body:new Uint8Array()};
   if(!r.ok)return {ok:false,error:'Kiosk artifact unavailable'};
   const length=Number(r.headers.get('content-length'));if(!Number.isSafeInteger(length)||length<0||length>maxAsset)return {ok:false,error:'Kiosk artifact exceeds bounded browser transfer'};
   const bytes=new Uint8Array(await r.arrayBuffer());if(bytes.length!==length)return {ok:false,error:'Kiosk artifact changed'};
   cached={key,bytes,mime:r.headers.get('content-type')||'application/octet-stream',sha256:createHash('sha256').update(bytes).digest('hex')};
  }
  if(m.offset>=cached.bytes.length&&cached.bytes.length)return {ok:false,error:'Kiosk artifact offset invalid'};
  const data=cached.bytes.slice(m.offset,m.offset+chunk);
  return {meta:{ok:true,type:'kiosk-asset',offset:m.offset,total:cached.bytes.length,status:200,mime:cached.mime,sha256:cached.sha256},body:data};
 };
}

