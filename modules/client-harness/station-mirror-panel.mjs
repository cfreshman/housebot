import {stationMirrorClient} from './station-mirror-client.mjs'
export function stationMirrorPanel({keys,ticket,linked,origin=location.origin,root=document}){
 const open=root.getElementById('openStationMirror'),dialog=root.getElementById('stationMirror'),image=root.getElementById('stationMirrorImage'),status=root.getElementById('stationMirrorStatus'),close=root.getElementById('closeStationMirror'),rotate=root.getElementById('rotateStationMirror')
 let current=null,previous=null,lastAt=0,clock=null
 function clearImage(){if(current)URL.revokeObjectURL(current);if(previous)URL.revokeObjectURL(previous);current=previous=null;image.removeAttribute('src');image.hidden=true;lastAt=0}
 const client=stationMirrorClient({role:'phone',url:origin.replace(/^http/,'ws')+'/realtime/v1?lane=station',ticket,keys,enabled:()=>dialog.open&&!document.hidden&&linked(),
  onFrame:(data,at)=>{
   if(!dialog.open||document.hidden||at<=lastAt)return;lastAt=at
   if(previous)URL.revokeObjectURL(previous)
   previous=current;current=URL.createObjectURL(new Blob([data],{type:'image/jpeg'}))
   image.src=current;image.hidden=false;status.hidden=true
  },onState:state=>{if(!dialog.open)return;if(state==='disconnected'){clearImage();status.textContent='Reconnecting to Station…';status.hidden=false}else if(!lastAt){status.textContent='Waiting for live Station…';status.hidden=false}}})
 function stop(){clearInterval(clock);clock=null;client.stop();clearImage()}
 function start(){if(!linked()||document.hidden)return;status.textContent='Connecting to Station…';status.hidden=false;client.start();clearInterval(clock);clock=setInterval(()=>{if(lastAt&&Date.now()-lastAt>2500){clearImage();status.textContent='Waiting for live Station…';status.hidden=false}},500)}
 open.onclick=()=>{if(!linked())return;if(!dialog.open)dialog.showModal();start()}
 rotate.onclick=()=>{const rotated=dialog.dataset.rotated!=='true';dialog.dataset.rotated=String(rotated);rotate.setAttribute('aria-pressed',String(rotated));rotate.setAttribute('aria-label',rotated?'Restore display orientation':'Rotate display 90 degrees')}
 close.onclick=()=>dialog.close()
 dialog.addEventListener('close',stop)
 document.addEventListener('visibilitychange',()=>{if(!dialog.open)return;if(document.hidden)stop();else start()})
 return {stop(){if(dialog.open)dialog.close();stop()}}
}
