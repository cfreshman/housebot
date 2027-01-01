// Local owner device camera-only stop. No new capture; microphone never
// touched. Only actual camera slots/preview tracks/producer close receipts.
export async function stopDeviceCameras({states,producers,desired,stop,wait=ms=>new Promise(r=>setTimeout(r,ms)),now=Date.now,timeoutMs=6000}){
 const cameraKeys=['front','rear'];const tracks=new Set(),closers=[];let setupOk=true;
 const mic=states.get('audio'),micStream=mic?.stream,micTracks=[...(micStream?.getTracks()||[])],micStates=micTracks.map(t=>t.readyState),micProducer=producers.get('audio');
 for(const k of cameraKeys){
  const s=states.get(k),p=producers.get(k);if(!s){setupOk=false;continue}
  for(const source of [s.stream,s.video?.srcObject])for(const t of source?.getVideoTracks?.()||[])tracks.add(t);
  for(const t of p?.ownedVideoTracks?.()||[])if(t.kind==='video')tracks.add(t);
  if(p&&typeof p.closeAndWait!=='function')setupOk=false;
  if(p?.closeAndWait)closers.push(Promise.resolve(p.closeAndWait()));
  stop(k);
 }
 // Stop any independently retained video preview/producer clone, never audio.
 for(const t of tracks)if(t.readyState!=='ended')t.stop();
 const deadline=now()+timeoutMs;
 let transportProof=false;
 await Promise.race([Promise.allSettled(closers).then(r=>{transportProof=r.every(x=>x.status==='fulfilled'&&x.value===true)}),wait(timeoutMs)]);
 while(now()<deadline&&cameraKeys.some(k=>(states.get(k)?.pendingCaptures?.size||0)>0))await wait(Math.min(50,Math.max(0,deadline-now())));
 const pendingCameraRequests=cameraKeys.reduce((a,k)=>a+(states.get(k)?.pendingCaptures?.size||0),0);
 const tracksLive=[...tracks].filter(t=>t.readyState!=='ended').length+cameraKeys.reduce((n,k)=>n+(states.get(k)?.stream?.getVideoTracks?.().filter(t=>t.readyState==='live').length||0),0);
 const transportActive=!transportProof||cameraKeys.some(k=>producers.has(k)||desired.has(k)||states.get(k)?.video?.srcObject);
 const micPreserved=mic?.stream===micStream&&producers.get('audio')===micProducer&&micTracks.every((t,i)=>t.readyState===micStates[i]);
 return{ok:setupOk&&tracksLive===0&&!transportActive&&pendingCameraRequests===0&&micPreserved,tracksLive,transportActive:!!transportActive,pendingCameraRequests,micPreserved,cameraSlotsChecked:cameraKeys.length};
}

