/** Observations only: never request a camera, permission, recorder, or extra media track. */
export function scanTimingCapabilities(realm=globalThis){
  const have=name=>typeof realm[name]==='function'
  return {schema:1,realm:'window',
    genericSensor:{accelerometer:have('Accelerometer'),gyroscope:have('Gyroscope'),
      permissionQuery:typeof realm.navigator?.permissions?.query==='function'},
    video:{videoFrame:have('VideoFrame'),videoEncoder:have('VideoEncoder'),
      trackProcessorInWindow:have('MediaStreamTrackProcessor'),trackProcessorInWorker:null,
      previewFrameCallback:typeof realm.HTMLVideoElement?.prototype?.requestVideoFrameCallback==='function'},
    exactRecordedFrameIdentity:false,physicalExposureVerified:false,hardwareImuSampleTimeVerified:false}
}

/** The existing user-selected motion setting governs this observation.
 * Query first; only start a Generic Sensor with an already-granted permission.
 * No requestPermission(), no new user prompt, no fallback substitution.
 * Each reading has its own browser sensor timestamp; no nearest-neighbor pairing.
 */
export function observeGrantedMotion({realm=globalThis,signal,active,log}){
  let stopped=false
  const cleanups=[],alive=()=>!stopped&&!signal?.aborted&&active()
  const stop=()=>{
    if(stopped)return
    stopped=true
    for(const cleanup of cleanups.splice(0))try{cleanup()}catch{}
    signal?.removeEventListener('abort',stop)
  }
  signal?.addEventListener('abort',stop,{once:true})
  if(!alive()){stop();return stop}
  const kinds=[['Accelerometer','accelerometer','m/s^2'],['Gyroscope','gyroscope','rad/s']]
  for(const [api,permission,units] of kinds)void (async()=>{
    if(typeof realm[api]!=='function'||typeof realm.navigator?.permissions?.query!=='function')return
    let grant
    try{grant=await realm.navigator.permissions.query({name:permission})}catch{return}
    if(!alive())return
    log('sensor-timing-permission',{kind:permission,state:['granted','prompt','denied'].includes(grant?.state)?grant.state:'unknown'})
    if(grant?.state!=='granted')return
    let sensor,detached=false
    const cleanup=()=>{
      if(detached)return
      detached=true;grant.removeEventListener?.('change',changed)
      try{sensor?.removeEventListener('reading',reading);sensor?.removeEventListener('error',error);sensor?.stop()}catch{}
    }
    const changed=()=>{if(grant.state!=='granted')cleanup()}
    const error=()=>{if(alive()&&!detached)log('sensor-timing-status',{kind:permission,state:'unavailable'});cleanup()}
    const reading=()=>{
      if(!alive()||grant.state!=='granted'){cleanup();return}
      if(detached)return
      const timestamp=sensor.timestamp,axes=[sensor.x,sensor.y,sensor.z]
      if(Number.isFinite(timestamp)&&axes.every(Number.isFinite))
        log('sensor-reading',{schema:1,kind:permission,sampleTimeMs:timestamp,units,axes,
          clockBasis:'generic-sensor-reading-relative-to-page-time-origin',
          hardwareAcquisitionVerified:false})
    }
    try{
      sensor=new realm[api]({frequency:60})
      cleanups.push(cleanup)
      grant.addEventListener?.('change',changed)
      sensor.addEventListener('reading',reading)
      sensor.addEventListener('error',error)
      if(!alive()||grant.state!=='granted'){cleanup();return}
      sensor.start()
    }catch{error()}
  })()
  return stop
}
