// One local processed host camera, same MediaStreamTrack for publication and preview.
export async function createHostCutoutTrack({active,subscribe,mode='full',width=540,height=960,documentImpl=document,clock=()=>performance.now()}){
 if(mode==='none')return null;if(!['full','face'].includes(mode)||typeof active!=='function'||!active()||typeof subscribe!=='function')throw Error('Active host cutout required');
 const canvas=documentImpl.createElement('canvas');canvas.width=width;canvas.height=height;const ctx=canvas.getContext('2d',{alpha:false});ctx.fillStyle='#000';ctx.fillRect(0,0,width,height);
 const stream=canvas.captureStream(0);const track=stream.getVideoTracks()[0];if(!track||typeof track.requestFrame!=='function'){track?.stop();throw Error('On-demand canvas capture unavailable')}
 let closed=false,release=null,lifecycle=0,newest=null,lastGoodAt=null,swapped=false,expiry=null,received=0;const histories=new Map();
 const blank=()=>{ctx.fillStyle='#000';ctx.fillRect(0,0,width,height);if(!closed)track.requestFrame();lastGoodAt=null};
 function close(){if(closed)return;closed=true;lifecycle++;clearInterval(expiry);try{release?.()}catch{};track.stop();ctx.clearRect(0,0,width,height);histories.clear()}
 async function offer(r){if(closed||!active()){close();return false}if(!r||r.type==='empty'){if(lastGoodAt!==null&&clock()-lastGoodAt>1200){lifecycle++;newest=null;blank()}return false}
  if(r.type!=='cutout'||r.mode!==mode||typeof r.source!=='string'||typeof r.epoch!=='string'||!Number.isSafeInteger(r.sequence)||r.sequence<0||!Number.isFinite(r.ageMs)||r.ageMs<0||r.ageMs>450||typeof r.jpeg!=='string'||r.jpeg.length>800000)return false;
  const key=r.source+'\0'+r.epoch,prior=histories.get(key)??-1;if(r.sequence<=prior)return false;histories.set(key,r.sequence);const id=++lifecycle;newest=id;const receivedAt=clock();let bitmap;
  try{const raw=Uint8Array.from(atob(r.jpeg),c=>c.charCodeAt(0));bitmap=await createImageBitmap(new Blob([raw],{type:'image/jpeg'}));if(closed||!active()||id!==newest||clock()-receivedAt+r.ageMs>450||bitmap.width!==width||bitmap.height!==height)return false;ctx.drawImage(bitmap,0,0);track.requestFrame();lastGoodAt=clock();received++;return true}catch{return false}finally{bitmap?.close()}
 }
 try{release=await subscribe(offer);if(!active()){close();throw Error('Host call ended')};expiry=setInterval(()=>{if(!active())close();else if(lastGoodAt!==null&&clock()-lastGoodAt>1200){lifecycle++;newest=null;blank()}},100);track.requestFrame();return {track,stream,canvas,close,stats:()=>({received,active:!closed,frameAgeMs:lastGoodAt===null?null:clock()-lastGoodAt,mode})}}catch(e){close();throw e}
}
