const token=new URLSearchParams(location.search).get('token'),frame=document.getElementById('slide')
const post=type=>parent.postMessage({type,token},location.origin)
try{
 const r=await fetch('/slide-source?token='+encodeURIComponent(token),{cache:'no-store'});if(!r.ok)throw Error('Slide unavailable')
 const source=await r.text()
 // The HTML is original generated content, not a trusted parent document.
 // Opaque origin + no network, storage, forms, top navigation, media or popups.
 const policy="<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src 'none'; connect-src 'none'; object-src 'none'; frame-src 'none'; worker-src 'none'; form-action 'none'; base-uri 'none'\">"
 const body=source.replace(/^\s*<!doctype[^>]*>/i,'')
 frame.addEventListener('load',()=>requestAnimationFrame(()=>requestAnimationFrame(()=>post('unified-ready'))),{once:true})
 frame.srcdoc='<!doctype html>'+policy+body
}catch{post('unified-failed')}
