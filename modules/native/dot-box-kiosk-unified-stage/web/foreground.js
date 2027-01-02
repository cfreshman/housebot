const token=new URLSearchParams(location.search).get('token')
const post=type=>parent.postMessage({type,token},location.origin)
let announced=false;const ready=()=>{if(announced)return;announced=true;post('unified-ready');setInterval(()=>post('unified-ready'),1000)}
try{
 const meta=await fetch('/foreground-meta?token='+encodeURIComponent(token),{cache:'no-store'}).then(r=>{if(!r.ok)throw Error();return r.json()})
 const data='/foreground-data?token='+encodeURIComponent(token)
 if(meta.kind==='image'){
   const img=new Image();img.addEventListener('load',()=>{if(img.naturalWidth>0)ready();else post('unified-failed')},{once:true});img.addEventListener('error',()=>post('unified-failed'),{once:true});img.src=data;document.body.append(img)
 }else if(meta.kind==='video'){
   const video=document.createElement('video');video.src=data;video.autoplay=true;video.loop=true;video.muted=true;video.playsInline=true;video.addEventListener('loadeddata',ready,{once:true});video.addEventListener('error',()=>post('unified-failed'));document.body.append(video)
 }else if(meta.kind==='html'){
   const frame=document.createElement('iframe');frame.sandbox='allow-scripts';
   const source=await fetch(data).then(r=>{if(!r.ok)throw Error();return r.text()})
   const policy="<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; connect-src 'none'; object-src 'none'; frame-src 'none'; form-action 'none'; base-uri 'none'\">"
   frame.addEventListener('load',ready,{once:true});frame.srcdoc='<!doctype html>'+policy+source.replace(/^\s*<!doctype[^>]*>/i,'');document.body.append(frame)
 }else if(meta.kind==='url'){
   const frame=document.createElement('iframe');frame.sandbox='allow-scripts allow-same-origin';frame.addEventListener('load',ready,{once:true});frame.src=meta.url;document.body.append(frame)
 }else throw Error()
}catch{post('unified-failed')}
