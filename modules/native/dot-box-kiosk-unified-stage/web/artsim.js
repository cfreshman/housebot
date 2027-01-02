const token=new URLSearchParams(location.search).get('token'),param='?token='+encodeURIComponent(token)
const notify=type=>parent.postMessage({type,token},location.origin)
const video=document.getElementById('art');video.muted=true;video.playsInline=true;video.loop=false
let item=null,ready=false,generation=0,offset=0,closed=false,retry=null,ended=false
function wait(){if(ready){ready=false;notify('unified-waiting')}}
function ack(){
 if(closed||document.hidden||video.paused&&!ended||video.readyState<2)return
 if(!ready){ready=true;notify('unified-ready')}
}
// A decoded video frame must be presented before visible time accrues.
function decoded(g){
 if(typeof video.requestVideoFrameCallback==='function')video.requestVideoFrameCallback(()=>{if(g===generation)ack()})
 else requestAnimationFrame(()=>requestAnimationFrame(()=>{if(g===generation)ack()}))
}
async function play(){
 if(closed||document.hidden||ended)return
 try{await video.play();decoded(generation)}catch{wait();clearTimeout(retry);retry=setTimeout(play,2000)}
}
async function load(){
 if(closed)return
 const g=++generation;wait()
 try{
  item=await fetch('/item'+param,{cache:'no-store'}).then(r=>{if(!r.ok)throw Error('Missing simulation');return r.json()})
  if(g!==generation||closed)return
  offset=Math.max(offset,(item.visibleMs||0)/1000);video.src='/sim-video'+param;video.load()
 }catch{clearTimeout(retry);retry=setTimeout(load,5000)}
}
video.addEventListener('loadedmetadata',()=>{
 if(closed)return
 if(!Number.isFinite(video.duration)||Math.abs(video.duration-(item?.durationSeconds||900))>.1){notify('unified-failed');return}
 if(offset>0)video.currentTime=Math.min(offset,Math.max(0,video.duration-.2))
 play()
})
video.addEventListener('playing',()=>decoded(generation))
video.addEventListener('waiting',()=>{if(!ended)wait()})
video.addEventListener('stalled',()=>{if(!ended&&video.readyState<3)wait()})
video.addEventListener('seeking',wait)
video.addEventListener('seeked',()=>{if(!document.hidden)play()})
video.addEventListener('ended',()=>{ended=true;if(!document.hidden&&video.readyState>=2){ready=true;notify('unified-ready')}})
video.addEventListener('error',()=>{
 if(closed)return
 if(video.error?.code===3||video.error?.code===4){notify('unified-failed');return}
 offset=Math.max(offset,video.currentTime||0);wait();clearTimeout(retry);retry=setTimeout(load,3000)
})
document.addEventListener('visibilitychange',()=>{if(document.hidden){video.pause();wait()}else if(ended){ready=true;notify('unified-ready')}else play()})
addEventListener('pagehide',()=>{closed=true;generation++;clearTimeout(retry);video.pause();video.removeAttribute('src');video.load()})
load()
