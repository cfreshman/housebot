const token=new URLSearchParams(location.search).get('token'),param='?token='+encodeURIComponent(token)
const notify=type=>parent.postMessage({type,token},location.origin)
const image=document.getElementById('art')
let blob=null,url=null,archiveTimer=null,worker=null
async function archive(){
 if(!blob)return
 try{const response=await fetch('/archive2d'+param,{method:'POST',headers:{'Content-Type':'image/png'},body:blob});if(response.ok)clearInterval(archiveTimer)}catch{}
}
async function load(){
 let item,source;
 try{
 item=await fetch('/item'+param,{cache:'no-store'}).then(r=>{if(!r.ok)throw Error('Missing item');return r.json()})
 source=await fetch('/source'+param,{cache:'no-store'}).then(r=>{if(!r.ok)throw Error('Missing artwork');return r.text()})
 }catch{setTimeout(load,5000);return}
 try{
 worker=new Worker('/render-worker.js',{type:'module'})
 blob=await new Promise((ok,fail)=>{worker.onmessage=e=>e.data?.ok&&e.data.blob instanceof Blob?ok(e.data.blob):fail(Error('Artwork did not render'));worker.onerror=()=>fail(Error('Artwork did not render'));worker.postMessage({source,seed:item.seed})})
 worker.terminate();worker=null;image.alt=item.name||'';url=URL.createObjectURL(blob);image.src=url;await image.decode()
 // Actual visible image has been painted before the parent can acknowledge it.
 requestAnimationFrame(()=>requestAnimationFrame(()=>{notify('unified-ready');archiveTimer=setInterval(archive,15000);archive()}))
}catch{notify('unified-failed')}
}
load()
addEventListener('pagehide',()=>{if(worker)worker.terminate();clearInterval(archiveTimer);if(url)URL.revokeObjectURL(url)})
