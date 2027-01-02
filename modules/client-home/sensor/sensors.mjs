// Bundled from camera-outputs.mjs
// Single authorized camera. The original track stays local for preview, JPEG
// receipts and detail. No capture, signalling or camera permission in this module.
const nativeVideoIdeals = () => ({
  width:{ideal:3840},height:{ideal:2160},frameRate:{ideal:30},resizeMode:{ideal:'none'}
})

function checkSize(width,height) {
  if (![width,height].every(n=>Number.isSafeInteger(n)&&n>0)) throw RangeError('Camera has no frame size')
}

function wideGeometry(width,height) {
  checkSize(width,height)
  const scale=Math.min(1,1280/Math.max(width,height),720/Math.min(width,height))
  return {width:Math.max(1,Math.round(width*scale)),height:Math.max(1,Math.round(height*scale))}
}

function roiGeometry(width,height,{x,y,span}) {
  checkSize(width,height)
  if (![x,y,span].every(n=>Number.isFinite(n)&&n>=0&&n<=1)||!span) throw RangeError('Invalid camera crop')
  const size=Math.max(1,Math.round(span*Math.min(width,height)))
  const start=(n,axis)=>Math.max(0,Math.min(axis-size,Math.round(n*axis-size/2)))
  const left=start(x,width),top=start(y,height)
  return {sourceWidth:width,sourceHeight:height,left,top,size,outputSize:Math.min(720,size),
          rect:[left/width,top/height,size/width,size/height]}
}

// Keep the original capture canvases and their tracks across adapter setup or
// loss. Both crops read the current external texture within the same JS task.
function cameraShader() {
  let device,ready=false,closed=false,format,pipeline,sampler
  const views=new Map()
  function release(target) {
    const v=views.get(target)
    if(!v) return
    views.delete(target)
    v.rect.destroy()
    v.ctx.unconfigure()
  }
  function close() {
    if(closed)return
    closed=true;ready=false
    for(const target of views.keys())release(target)
    device?.destroy()
  }
  async function init() {
    if(!navigator.gpu||!globalThis.OffscreenCanvas)return
    const adapter=await navigator.gpu.requestAdapter()
    if(closed||!adapter)return
    const info=adapter.info??await adapter.requestAdapterInfo?.()
    if(closed||(info?.isFallbackAdapter??adapter.isFallbackAdapter)!==false||
       /swiftshader|llvmpipe|software|microsoft basic render|warp/i.test([info?.architecture,info?.description].join(' ')))return
    device=await adapter.requestDevice()
    if(closed){device.destroy();return}
    device.lost.then(close)
    device.addEventListener('uncapturederror',close)
    if(!device.importExternalTexture||!device.createRenderPipelineAsync){close();return}
    format=navigator.gpu.getPreferredCanvasFormat()
    const module=device.createShaderModule({code:`
      @group(0) @binding(0) var source: texture_external;
      @group(0) @binding(1) var linear: sampler;
      @group(0) @binding(2) var<uniform> rect: vec4f;
      struct Vertex { @builtin(position) position: vec4f, @location(0) uv: vec2f }
      @vertex fn vertex(@builtin(vertex_index) i:u32)->Vertex {
        let uv = vec2f(f32((i << 1u) & 2u),f32(i & 2u));
        return Vertex(vec4f(uv * vec2f(2.0,-2.0) + vec2f(-1.0,1.0), 0.0, 1.0), rect.xy + uv * rect.zw);
      }
      @fragment fn fragment(in:Vertex)->@location(0) vec4f {
        return textureSampleBaseClampToEdge(source,linear,in.uv);
      }`})
    sampler=device.createSampler({minFilter:'linear',magFilter:'linear'})
    pipeline=await device.createRenderPipelineAsync({layout:'auto',
      vertex:{module,entryPoint:'vertex'},fragment:{module,entryPoint:'fragment',targets:[{format}]}})
    if(!closed)ready=true
  }
  function view(target) {
    let v=views.get(target)
    if(!v) {
      const canvas=new OffscreenCanvas(target.width,target.height)
      const ctx=canvas.getContext('webgpu')
      ctx.configure({device,format,alphaMode:'opaque'})
      v={canvas,ctx,rect:device.createBuffer({size:16,usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST}),data:new Float32Array(4)}
      views.set(target,v)
    }
    if(v.canvas.width!==target.width)v.canvas.width=target.width
    if(v.canvas.height!==target.height)v.canvas.height=target.height
    return v
  }
  function paint(video,targets) {
    if(!ready||!targets.length)return false
    try {
      const source=device.importExternalTexture({source:video})
      const cmd=device.createCommandEncoder()
      for(const {canvas,rect} of targets) {
        const v=view(canvas)
        v.data.set(rect)
        device.queue.writeBuffer(v.rect,0,v.data)
        const group=device.createBindGroup({layout:pipeline.getBindGroupLayout(0),entries:[
          {binding:0,resource:source},{binding:1,resource:sampler},{binding:2,resource:{buffer:v.rect}}]})
        const pass=cmd.beginRenderPass({colorAttachments:[{view:v.ctx.getCurrentTexture().createView(),
          clearValue:{r:0,g:0,b:0,a:1},loadOp:'clear',storeOp:'store'}]})
        pass.setPipeline(pipeline);pass.setBindGroup(0,group);pass.draw(3);pass.end()
      }
      device.queue.submit([cmd.finish()])
      // 1:1 compositor blit to the existing capture surface. No JS pixel readback.
      for(const {canvas,paint} of targets)paint(views.get(canvas).canvas,0,0,canvas.width,canvas.height)
      return true
    } catch { close();return false }
  }
  void init().catch(close)
  return {close,release,paint,get ready(){return ready}}
}

function surface(width,height) {
  const canvas=document.createElement('canvas')
  canvas.width=width;canvas.height=height
  const ctx=canvas.getContext('2d',{alpha:false})
  if (!ctx) throw Error('Camera render surface unavailable')
  // A frame is delivered only on a paint. No independent animation timer.
  const stream=canvas.captureStream(30),track=stream.getVideoTracks()[0]
  return {
    stream,canvas,
    resize(w,h) {
      if(canvas.width!==w) canvas.width=w
      if(canvas.height!==h) canvas.height=h
    },
    paint(video,x,y,w,h) {
      ctx.drawImage(video,x,y,w,h,0,0,canvas.width,canvas.height)
      track.enabled=true
    },
    blank() {
      ctx.clearRect(0,0,canvas.width,canvas.height)
      track.enabled=false
    },
    close(){track.stop();canvas.width=canvas.height=0}
  }
}

function createCameraOutputs({video,stream,onGeometry}) {
  const original=stream.getVideoTracks()[0]
  if (!original||original.readyState!=='live'||video.srcObject!==stream) throw Error('Camera no longer active')
  if (!video.requestVideoFrameCallback) throw Error('Camera frame callback unavailable')
  const settings=original.getSettings()
  let width=video.videoWidth||settings.width,height=video.videoHeight||settings.height
  const initial=wideGeometry(width,height)
  // Do not duplicate frames when the camera cannot exceed the delivery cap.
  // A current 720p mode alone is insufficient: it may resize later.
  const caps=original.getCapabilities?.()??{}
  const maxW=caps.width?.max,maxH=caps.height?.max
  const direct=initial.width===width&&initial.height===height&&Math.max(maxW,maxH)<=1280&&Math.min(maxW,maxH)<=720
  const wide=direct?null:surface(initial.width,initial.height)
  let gpu=wide?cameraShader():null
  let detail=null,geometry=null,closed=false,frameId=null
  function configure(next) {
    if(next) {
      const g=roiGeometry(width,height,next)
      if(!detail) {
        detail=surface(g.outputSize,g.outputSize)
        gpu??=cameraShader()
      }
      else detail.resize(g.outputSize,g.outputSize)
      geometry=g
    } else {
      if(detail)gpu?.release(detail.canvas)
      detail?.close()
      if(!wide){gpu?.close();gpu=null}
      detail=null;geometry=null
    }
    onGeometry?.(geometry)
  }
  function resize() {
    const w=video.videoWidth,h=video.videoHeight
    if(!w||!h||w===width&&h===height) return
    width=w;height=h
    const wideSize=wideGeometry(w,h)
    wide?.resize(wideSize.width,wideSize.height)
    if(detail) configure(null)
  }
  function available() {
    return original.enabled&&!original.muted&&video.readyState>=2&&video.srcObject===stream
  }
  function paint(onlyDetail=false) {
    if(gpu?.ready) {
      const targets=[]
      if(!onlyDetail&&wide)targets.push({canvas:wide.canvas,paint:wide.paint,rect:[0,0,1,1]})
      if(detail)targets.push({canvas:detail.canvas,paint:detail.paint,rect:geometry.rect})
      if(gpu.paint(video,targets))return
    }
    if(!onlyDetail)wide?.paint(video,0,0,width,height)
    if(!detail) return
    const {left,top,size}=geometry
    detail.paint(video,left,top,size,size)
  }
  function blank(){wide?.blank();detail?.blank()}
  function present() {
    if(closed) return
    if(original.readyState!=='live'||video.srcObject!==stream) {close();return}
    frameId=wide||detail?video.requestVideoFrameCallback(present):null
    if(!available()){blank();return}
    resize()
    paint()
  }
  function setRoi(next) {
    if(closed) return null
    if(next===null){if(detail)configure(null);return null}
    if(original.readyState!=='live'||video.srcObject!==stream) {close();return null}
    resize()
    configure(next)
    if(frameId===null)frameId=video.requestVideoFrameCallback(present)
    // Paint immediately so negotiation sees the selected dimensions and frame.
    if(available()) paint(true)
    else detail.blank()
    return detail.stream
  }
  function close() {
    if(closed) return
    closed=true
    if(frameId!==null) video.cancelVideoFrameCallback(frameId)
    original.removeEventListener('ended',close)
    original.removeEventListener('mute',blank)
    video.removeEventListener('emptied',close)
    video.removeEventListener('resize',resize)
    gpu?.close()
    wide?.close()
    if(detail) configure(null)
  }
  original.addEventListener('ended',close)
  original.addEventListener('mute',blank)
  video.addEventListener('emptied',close)
  video.addEventListener('resize',resize)
  try{present()}catch(e){close();throw e}
  return {get preprocessing(){return gpu?.ready?"webgpu":wide||detail?"canvas":"direct"},wideStream:wide?.stream??stream,originalStream:stream,get sourceSize(){return {width,height}},setRoi,get geometry(){return geometry},close}
}

import {createBrowserLiveKitCameraProducer} from './sensor-browser-livekit-producer.candidate.mjs?v=33';import {loadLiveKitSourceSdk,createSourceE2EEWorker} from './livekit-source-loader.mjs';
import {stopDeviceCameras} from './stop-device-cameras.mjs';
import {videoChoices,sourceKey} from './portable-camera.mjs?v=35';
import {browserCameraProducer,microphoneProducer} from './sensor-producers.mjs?v=35';
import {createSensorBrowserAudioProducer} from './sensor-browser-audio-producer.final-candidate.mjs';
// Dedicated, opt-in iPad display. Uses existing paired Housebot request path.
// Local previews are not registered or streamed; no capture on mount.

// Reuse only the exact already-authorized, active camera track. Do not open a
// second camera or turn anything on when learning capabilities.
function hasControllableTorch(track){
 if(!track||track.kind!=='video'||track.readyState!=='live')return false;
 try{const t=track.getCapabilities?.().torch;return t===true||Array.isArray(t)&&t.includes(true)&&t.includes(false)}catch{return false}
}
function torchDescriptor({deviceId,sourceId,label,track}){
 if(!hasControllableTorch(track))return null;
 if(!deviceId||!sourceId)throw Error('Paired sensor identity required');
 return {id:deviceId+'/light-torch',deviceId,provider:'paired-browser-torch',kind:'light',label:label+' torch',capability:{power:true},cameraSourceId:sourceId,location:null}
}
function createTorchAdapter({getTrack,withTrack=fn=>fn(),now=Date.now}){
 let pending=Promise.resolve();
 const read=()=>{
  const t=getTrack();if(!hasControllableTorch(t))return {available:false,state:{power:null},reportedAtMs:now()};
  const power=t.getSettings?.().torch;
  return {available:true,state:{power:typeof power==='boolean'?power:null},reportedAtMs:now()}
 };
 function write(patch){
  if(!patch||Object.keys(patch).length!==1||typeof patch.power!=='boolean')throw Error('Torch supports only a power command');
  const task=pending.then(()=>withTrack(async()=>{
   const track=getTrack();if(!hasControllableTorch(track))return {accepted:false};
   const current=track.getSettings?.().torch;if(current===patch.power)return {accepted:true};
   const prior=track.getConstraints?.()??{};const {torch:old,advanced=[],...rest}=prior;
   // Keep dimensions, fps, focus and any other currently committed camera
   // constraints. Remove previous torch constraints, then set the new one.
   const clean=advanced.map(({torch:_,...other})=>other).filter(x=>Object.keys(x).length);
   await track.applyConstraints({...rest,advanced:[...clean,{torch:patch.power}]});
   if(track!==getTrack()||!hasControllableTorch(track))return {accepted:null};
   // The controller independently reads getSettings(); a fulfilled promise is
   // transport acceptance, not proof that the lamp physically illuminated.
   return {accepted:true}
  }));
  pending=task.catch(()=>{});return task;
 }
 return {read,write}
}

function createTorchExchangeClient({request,adapter,getSource}){
 let receipt=null,busy=false;
 return async function sync(){
  if(busy)return;const source=getSource();if(!source)return;busy=true;
  try{
   const state=adapter.read(),sent=receipt;
   const r=await request('lights.sensor.exchange',{sourceId:source.sourceId,epoch:source.epoch,available:state.available,power:state.state.power,...(sent?{receipt:sent}:{})});
   if(receipt===sent)receipt=null;
   const command=r?.command,current=getSource();
   if(!command)return;
   let accepted=null;
   if(current?.sourceId===command.sourceId&&current.epoch===command.epoch){try{accepted=(await adapter.write({power:command.power})).accepted}catch{}}
   receipt={actionId:command.actionId,epoch:command.epoch,accepted};
  }finally{busy=false}
 }
}

function attachSensorTorch({request,states,isSharing,schedule=setInterval,cancel=clearInterval,intervalMs=1000}){
 let closed=false,selected=null;
 function choose(){
  if(closed||!isSharing())return null
  const candidates=[...states.values()].flatMap(s=>{
   const t=s.stream?.getVideoTracks?.()[0]
   return s.sourceId&&s.captureId&&hasControllableTorch(t)?[{sourceId:s.sourceId,epoch:s.captureId,track:t}]:[]
  });
  const current=candidates.find(c=>c.sourceId===selected?.sourceId&&c.epoch===selected?.epoch&&c.track===selected?.track);
  selected=current??candidates[0]??null;return selected
 }
 const adapter=createTorchAdapter({getTrack:()=>choose()?.track});
 const sync=createTorchExchangeClient({request,adapter,getSource:()=>choose()});
 const tick=()=>{if(!closed&&choose())void sync().catch(()=>{})};
 const timer=schedule(tick,intervalMs);tick();
 return {close(){closed=true;selected=null;cancel(timer)}}
}

export function mountIpad(root,{select,request,makeSensorClient,keepClient=false,appSettings=null}) {
 const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
 const shell=el('section',null,'ipad-home ipad-v2'),headline=el('div',null,'ipad-title'),clock=el('time',null,'ipad-clock'),date=el('p',null,'muted');
 let closed=false,active=false,wake=null,wakeRequested=false,refreshBusy=false,ctx=null,meterFrame=null;
 const states=new Map(),listeners=[];let deviceKeys={};try{deviceKeys=JSON.parse(localStorage.getItem('hb-console-source-keys')||'{}')}catch{};let shareClient=null,shareEpoch=0,sharing=false;const producers=new Map(),receipts=new Map(),failedSources=new Map(),retryTimers=new Map(),producerGenerations=new Map(),cameraTransports=new Map(),diagnosticTimes=new Map();let diagnosticClient=null;const intentKey='hb-sensor-deliberate-share-v2';let intentKnown=false,desired=new Map(),restoreBusy=false,restoreTimer=null,restoreAttempts=0,permissionBlocked=new Set(),permissionButtons=new Map(),permissionWatch=new Map();try{const raw=localStorage.getItem(intentKey);if(raw!==null){intentKnown=true;for(const d of JSON.parse(raw)){if(['front','rear','audio'].includes(d.kind))desired.set(d.kind,{kind:d.kind,choice:d.choice??null,capKey:d.capKey??null})}}}catch{}
 function persistIntent(){intentKnown=true;try{localStorage.setItem(intentKey,JSON.stringify([...desired.values()]))}catch{}}
 function clearIntent(kind){if(kind){desired.delete(kind);permissionButtons.get(kind)?.remove();permissionButtons.delete(kind)}else{desired.clear();for(const b of permissionButtons.values())b.remove();permissionButtons.clear()}permissionBlocked.delete(kind);if(!kind)permissionBlocked.clear();persistIntent();try{sessionStorage.removeItem('hb-sensor-resume')}catch{}}
 function recordIntent(enabled){for(const [kind,s] of enabled)desired.set(kind,{kind,choice:s.choice?.value??null,capKey:s.capKey??null});persistIntent()}
 const torch=attachSensorTorch({request,states,isSharing:()=>sharing&&!closed});
 function scheduleRestore(ms=1500){if(closed||document.hidden||!desired.size||restoreTimer)return;restoreTimer=setTimeout(()=>{restoreTimer=null;void restore()},Math.min(ms,30000))}
const on=(target,name,handler)=>{target.addEventListener(name,handler);listeners.push(()=>target.removeEventListener(name,handler))};
 function diagnostic(kind,event,extra={}){const state=states.get(kind),track=state?.stream?.getTracks()[0],settings=track?.getSettings?.()||{},t=Date.now();const critical=event.endsWith('error')||event==='track-ended'||event==='capture-gap'||event==='capture-stopped';if(!critical&&t-(diagnosticTimes.get(kind)||0)<5000)return;diagnosticTimes.set(kind,t);let c=shareClient||diagnosticClient;try{if(!c&&makeSensorClient)c=diagnosticClient=makeSensorClient();if(!c)return;const safeName=String(extra.errorName||'').slice(0,64);const captureReason={NotAllowedError:'Permission declined',NotReadableError:'Capture device unavailable or busy',NotFoundError:'No matching capture device',OverconstrainedError:'Requested capture settings unavailable',AbortError:'Capture aborted',NotSupportedError:'Capture feature unsupported'}[safeName];const raw=String(extra.reason||'');const reason=captureReason||(/backpressure|backlog|fell behind/i.test(raw)?'Audio transport backlog':/receipt|ack/i.test(raw)?'Sensor receipt unavailable':/disconnect|timeout|unavailable/i.test(raw)?'Transport unavailable':safeName?'Capture or transport error':undefined);const numeric={};for(const k of ['capturedFrames','acceptedFrames','callbackCount','pendingBatches','pendingFrames','unconfirmedFrames','gapFrames','droppedFrames','lastCallbackAt','lastAckAt','ackLatencyMs'])if(Number.isFinite(extra[k])&&extra[k]>=0)numeric[k]=extra[k];void c.requestBinary({type:'sensor-diagnostic',kind:kind==='audio'?'microphone':'camera',event,sourceId:state?.sourceId||undefined,captureId:state?.captureId||undefined,observedAtMs:t,trackEnabled:track?!!track.enabled:undefined,trackMuted:track?!!track.muted:undefined,trackState:track?.readyState,contextState:kind==='audio'?ctx?.state:undefined,sampleRate:extra.sampleRate||settings.sampleRate||(kind==='audio'?ctx?.sampleRate:undefined),channels:extra.channels||settings.channelCount,errorName:safeName||undefined,reason,...numeric}).catch(()=>{})}catch{}}
 function tick(){const now=new Date();clock.textContent=now.toLocaleTimeString([],{hour:'numeric',minute:'2-digit'});date.textContent=now.toLocaleDateString([],{weekday:'long',month:'long',day:'numeric'});clock.dateTime=now.toISOString()}tick();const timer=setInterval(tick,1000);
 headline.append(clock,date);const status=el('p','Connecting to Housebot','ipad-health');status.setAttribute('role','status');headline.append(status);shell.append(headline);
  const consolePanel=el('section',null,'panel console-surface'),display=el('div','','console-display'),consoleState=el('p','Awaiting console receiver capability','muted'),form=el('form',null,'console-command'),input=el('input'),send=el('button','Send'); input.type='text';input.placeholder='Command Housebot…';input.setAttribute('aria-label','Command Housebot');input.maxLength=2000;input.disabled=send.disabled=true;send.type='submit';form.append(input,send);consolePanel.append(el('h2','Console'),display,consoleState,form);shell.append(consolePanel);
 let consoleReady=false;
 async function refreshConsole(){if(closed||document.hidden||!request)return;try{const c=await request('console.capabilities');if(closed)return;consoleReady=c?.registered===true&&c?.capabilities?.command===true;input.disabled=send.disabled=!consoleReady;consoleState.textContent=consoleReady?'Touch console connected':'Console not registered';if(c?.capabilities?.display===true&&typeof c?.display?.text==='string')display.textContent=c.display.text.slice(0,4000)}catch{if(!closed){consoleReady=false;input.disabled=send.disabled=true;consoleState.textContent='Console receiver not available yet'}}}
 const consoleTimer=setInterval(refreshConsole,10000);void refreshConsole();form.onsubmit=async e=>{e.preventDefault();const text=input.value.trim();if(!consoleReady||!text)return;send.disabled=true;consoleState.textContent='Sending…';try{const r=await request('console.command',{text});if(closed)return;if(r?.accepted===true){input.value='';consoleState.textContent='Accepted by Housebot';if(typeof r.display?.text==='string')display.textContent=r.display.text.slice(0,4000)}else consoleState.textContent='Command not accepted'}catch{if(!closed)consoleState.textContent='Console command unavailable'}finally{if(!closed)send.disabled=!consoleReady}};
 const main=el('div',null,'ipad-columns'),overview=el('section',null,'panel ipad-overview');overview.append(el('h2','Connection and capabilities'));
 const metrics=el('div',null,'ipad-metrics');function metric(label){const card=el('div',null,'ipad-metric'),v=el('strong','—');card.append(v,el('span',label,'muted'));metrics.append(card);return v}const people=metric('Paired receiver'),cameras=metric('Device camera feed'),alignment=metric('Device mic feed'),speaker=metric('Speaker');speaker.textContent='Off';overview.append(metrics);const last=el('p','Waiting for a fresh observation','muted');overview.append(last);main.append(overview);
 async function refresh(){if(closed||document.hidden||refreshBusy||!request)return;refreshBusy=true;try{const x=await request('room.live');if(closed)return;status.textContent=x.available===true?'Housebot online':'Housebot observations unavailable';status.dataset.online=x.available===true?'yes':'no';people.textContent='Connected';if(!sharing){cameras.textContent='Not sharing';alignment.textContent='Not sharing'}last.textContent=x.available===true?'Updated '+new Date(x.at??Date.now()).toLocaleTimeString():'No fresh observation'}catch{if(!closed){status.textContent='Connection unavailable';status.dataset.online='no';people.textContent=cameras.textContent=alignment.textContent='—';last.textContent='Refresh pending'}}finally{refreshBusy=false}}
 void refresh();const refreshTimer=setInterval(refresh,5000);
 const sensors=el('section',null,'panel ipad-senses');sensors.append(el('h2','This device'),el('p','Preview locally first, then explicitly share active sensors with Housebot.','muted'));
 const camerasPanel=el('div',null,'sensor-camera-grid'),dualLabel=el('p','Select a camera; additional cameras require separate supported tracks.','muted');sensors.append(dualLabel,camerasPanel);
 const meter=el('meter');meter.min=0;meter.max=1;meter.value=0;meter.setAttribute('aria-label','Local microphone level');meter.hidden=true;
 function setPreview(state,visible){if(!state?.video)return;state.video.hidden=!visible;if(state.previewToggle){state.previewToggle.hidden=!state.stream;state.previewToggle.textContent=visible?"Hide local preview":"Show local preview"}} function updateDual(){const a=states.get('front'),b=states.get('rear');const fresh=x=>x?.stream?.getVideoTracks()[0]?.readyState==='live'&&!x.stream.getVideoTracks()[0].muted&&performance.now()-(x.lastFrame||-Infinity)<1600;const af=a?.stream?.getVideoTracks()[0]?.getSettings()||{},bf=b?.stream?.getVideoTracks()[0]?.getSettings()||{};const distinct=(af.facingMode==='user'&&bf.facingMode==='environment')||(af.deviceId&&bf.deviceId&&af.deviceId!==bf.deviceId);const next=fresh(a)&&fresh(b)&&distinct?'Two distinct cameras delivering simultaneous local frames':a?.stream&&b?.stream?'Two requests active; distinct simultaneous frames not verified':'Select a camera; additional cameras require separate supported tracks.';if(dualLabel.textContent!==next)dualLabel.textContent=next}
 function stop(kind,{preserveIntent=false}={}){if(!preserveIntent)clearIntent(kind);producers.get(kind)?.close();producers.delete(kind);receipts.delete(kind);cameraTransports.delete(kind);if(retryTimers.has(kind))clearTimeout(retryTimers.get(kind));retryTimers.delete(kind);failedSources.delete(kind);producerGenerations.set(kind,(producerGenerations.get(kind)||0)+1);if(sharing&&!producers.size&&!retryTimers.size&&!desired.size)stopShare(undefined,{preserveIntent});const state=states.get(kind);if(!state)return;state.epoch++;state.stream?.getTracks().forEach(t=>t.stop());state.stream=null;state.button.disabled=false;state.button.textContent=state.startLabel;state.label.textContent='Off';if(state.video){if(state.frameId!=null&&state.video.cancelVideoFrameCallback)state.video.cancelVideoFrameCallback(state.frameId);state.video.srcObject=null;setPreview(state,false);state.lastFrame=null;updateDual()}else{if(meterFrame!=null)cancelAnimationFrame(meterFrame);meterFrame=null;ctx?.close().catch(()=>{});ctx=null;meter.value=0;meter.hidden=true}}
 function setup(kind){const isCam=kind!=='audio',front=kind==='front',title=isCam?(front?'Camera 1':'Camera 2'):'Microphone',startLabel=isCam?'Start '+title.toLowerCase():'Start microphone check',button=el('button',startLabel),label=el('span','Off','muted'),row=el('div',null,'row'),holder=isCam?el('div',null,'sensor-camera'):sensors;row.append(button,label);holder.append(row);let choice=null,preview=null,previewToggle=null;if(isCam){choice=el('select');choice.setAttribute('aria-label',title+' input');const opts=[['default','Default camera'],['user','Front camera'],['environment','Rear camera']];for(const [value,text] of opts){const opt=el('option',text);opt.value=value;choice.append(opt)}choice.value=front?'default':'environment';holder.append(choice);const load=async()=>{try{const found=videoChoices(await navigator.mediaDevices.enumerateDevices());for(const d of found.slice(1)){if([...choice.options].some(o=>o.value===d.id))continue;const opt=el('option',d.label);opt.value=d.id;choice.append(opt)}}catch{}};void load();on(choice,'focus',load);on(navigator.mediaDevices||window,'devicechange',load)}if(isCam){preview=el('video',null,'camera');preview.playsInline=true;preview.muted=true;preview.autoplay=true;preview.hidden=true;previewToggle=el("button","Show local preview");previewToggle.hidden=true;previewToggle.type="button";holder.append(previewToggle,preview);camerasPanel.append(holder)}const state={button,label,choice,stream:null,epoch:0,video:preview,previewToggle,startLabel,lastFrame:null,frameId:null,pendingCaptures:new Set()};states.set(kind,state);if(previewToggle)previewToggle.onclick=()=>setPreview(state,state.video.hidden);button.onclick=async()=>{if(state.stream){stop(kind);return}const epoch=++state.epoch;if(isCam)state.pendingCaptures.add(epoch);state.captureId=crypto.randomUUID();state.sourceId=null;button.disabled=true;label.textContent='Waiting for permission';diagnostic(kind,'capture-request');try{if(!navigator.mediaDevices?.getUserMedia)throw Error('Unavailable');const stream=await navigator.mediaDevices.getUserMedia(isCam?{video:{...(choice.value==='default'?{}:choice.value==='user'||choice.value==='environment'?{facingMode:{exact:choice.value}}:{deviceId:{exact:choice.value}}),...nativeVideoIdeals()},audio:false}:{audio:true,video:false});if(closed||epoch!==state.epoch||document.hidden){stream.getTracks().forEach(t=>t.stop());return}state.stream=stream;diagnostic(kind,'capture-granted');const track=stream.getTracks()[0],deviceId=track?.getSettings()?.deviceId||kind;try{deviceKeys={...deviceKeys,...JSON.parse(localStorage.getItem('hb-console-source-keys')||'{}')}}catch{}const allocation=sourceKey(isCam?'camera':'microphone',deviceId,deviceKeys);state.capKey=allocation.key;deviceKeys=allocation.keys;try{localStorage.setItem('hb-console-source-keys',JSON.stringify(deviceKeys))}catch{};label.textContent='Local only';button.textContent='Stop '+title.toLowerCase();for(const track of stream.getTracks()){track.addEventListener('ended',()=>{if(state.stream===stream){diagnostic(kind,'track-ended');stop(kind,{preserveIntent:true});if(desired.has(kind))scheduleRestore()}},{once:true});track.addEventListener('mute',()=>{if(state.stream===stream){label.textContent='Stream paused by browser';diagnostic(kind,'track-muted');updateDual()}});track.addEventListener('unmute',()=>{if(state.stream===stream){label.textContent='Local preview';diagnostic(kind,'track-unmuted');updateDual()}})}if(isCam){preview.srcObject=stream;setPreview(state,true);await preview.play().catch(()=>{});const settings=stream.getVideoTracks()[0].getSettings();label.textContent='Local '+(settings.facingMode||'camera')+' · '+(settings.width||'?')+'×'+(settings.height||'?');if(preview.requestVideoFrameCallback){const frame=()=>{if(closed||state.stream!==stream)return;state.lastFrame=performance.now();state.frameId=preview.requestVideoFrameCallback(frame)};state.frameId=preview.requestVideoFrameCallback(frame)}else label.textContent+=' · frame receipt unavailable';updateDual()}else{const Audio=globalThis.AudioContext||globalThis.webkitAudioContext;if(Audio){ctx=new Audio();const localCtx=ctx;await Promise.race([ctx.resume().catch(()=>{}),new Promise(r=>setTimeout(r,1500))]);if(closed||state.stream!==stream||ctx!==localCtx)return;if(ctx.state!=='running'){label.textContent='Microphone captured; browser audio processing waiting';diagnostic(kind,'capture-error',{errorName:'Error',reason:'Browser audio context suspended'})}const analyser=ctx.createAnalyser();analyser.fftSize=512;ctx.createMediaStreamSource(stream).connect(analyser);const buf=new Float32Array(analyser.fftSize);meter.hidden=false;const draw=()=>{if(closed||state.stream!==stream)return;analyser.getFloatTimeDomainData(buf);let sum=0;for(const v of buf)sum+=v*v;meter.value=Math.min(1,Math.sqrt(sum/buf.length)*5);meterFrame=requestAnimationFrame(draw)};draw()}else label.textContent='Local mic active; meter unsupported'}}catch(e){if(epoch!==state.epoch||closed)return;diagnostic(kind,'capture-error',{errorName:e.name});stop(kind,{preserveIntent:true});if(desired.has(kind)){if(['NotAllowedError','SecurityError'].includes(e.name))permissionBlocked.add(kind);else scheduleRestore(3000)}label.textContent=e.name==='NotAllowedError'?'Permission declined':e.name==='OverconstrainedError'?'Requested camera unavailable':'Not available'}finally{if(isCam)state.pendingCaptures.delete(epoch);if(!closed)button.disabled=false}}}
  setup('front');setup('rear');const both=el('button','Start selected cameras');both.className='primary';both.onclick=()=>{const a=states.get('front'),b=states.get('rear');if(a.stream||a.button.disabled)stop('front');if(b.stream||b.button.disabled)stop('rear');both.disabled=true;dualLabel.textContent='Requesting distinct front and rear cameras together…';const aStart=a.button.onclick(),bStart=b.button.onclick();void Promise.allSettled([aStart,bStart]).then(()=>{if(!closed){both.disabled=false;updateDual()}})};sensors.insertBefore(both,camerasPanel);setup('audio');sensors.append(meter);
 const share=el('button','Share active sensors'),shareStatus=el('p','Previews are local. Sharing can continue in the background.','muted');share.className='primary';shareStatus.setAttribute('role','status');share.disabled=!makeSensorClient;sensors.append(share,shareStatus);
 function updateShare(){if(!sharing)return;const live=[...receipts].filter(([key,t])=>producers.has(key)&&Date.now()-t<5000).map(([key])=>key==='audio'?'microphone':key+' camera'+((Date.now()-(cameraTransports.get(key)?.encodedAt||0)<7000?' (full-rate + sampled)':Date.now()-(cameraTransports.get(key)?.encodedLowerAt||0)<7000?' (video + sampled)':(['encoded-old-session','encoded-negotiation','encoded-control','encoded-stall'].includes(cameraTransports.get(key)?.phase)?' (sampled; encoded reconnecting)':cameraTransports.get(key)?.phase==='encoded-exhausted'?' (sampled; encoded retry exhausted)':' (sampled)'))));const failed=[...failedSources].map(([key,r])=>(key==='audio'?'Microphone':key+' camera')+': '+r.reason);shareStatus.textContent=(live.length?'Housebot received: '+live.join(', '):'Registered; waiting for confirmed media receipt')+(failed.length?' · '+failed.join(' · '):'');cameras.textContent=live.some(x=>x.includes('full-rate'))?'Full-rate':live.some(x=>x.includes('camera'))?'Sampled':'No receipt';alignment.textContent=live.includes('microphone')?'Live':failedSources.has('audio')?'Transport recovering':'No receipt'}
 function stopShare(reason='Sharing stopped. Previews are local.',{preserveIntent=false}={}) {if(!preserveIntent)clearIntent();if(restoreTimer){clearTimeout(restoreTimer);restoreTimer=null}++shareEpoch;sharing=false;for(const s of states.values())if(s.video&&s.stream)setPreview(s,true);for(const timer of retryTimers.values())clearTimeout(timer);retryTimers.clear();failedSources.clear();producerGenerations.clear();for(const p of producers.values())p.close();producers.clear();receipts.clear();cameraTransports.clear();if(!keepClient)shareClient?.close();shareClient=null;share.textContent='Share active sensors';share.disabled=!makeSensorClient;shareStatus.textContent=reason;cameras.textContent=alignment.textContent='Not sharing'}
 const devicePauseRequests=new Set(); function accepted(key,id,ack){if(!sharing||ack?.ok!==true||ack.sourceId!==id||typeof ack.epoch!=='string')throw Error('No matching durable sensor receipt');const c=ack.capturePause;if(c?.operation==='pause-device-cameras'&&typeof c.requestId==='string'&&typeof c.sourceId==='string'&&!devicePauseRequests.has(c.requestId)){devicePauseRequests.clear();devicePauseRequests.add(c.requestId);const client=shareClient;void stopDeviceCameras({states,producers,desired,stop}).then(r=>{if(r.ok){for(const k of ['front','rear']){const s=states.get(k);if(s)s.label.textContent='Paused by owner'}updateShare();void client?.requestBinary({type:'capture-pause-receipt',sourceId:c.sourceId,requestId:c.requestId,operation:c.operation,tracksLive:r.tracksLive,transportActive:r.transportActive,cameraSlotsChecked:r.cameraSlotsChecked,pendingCameraRequests:r.pendingCameraRequests,micPreserved:r.micPreserved}).then(a=>{if(a?.meta?.type!=='capture-pause-ack')devicePauseRequests.delete(c.requestId)}).catch(()=>devicePauseRequests.delete(c.requestId))}else devicePauseRequests.delete(c.requestId)}).catch(()=>devicePauseRequests.delete(c.requestId))} if(ack.capturePause?.operation!=='pause-device-cameras'&&ack.capturePause?.sourceId===id&&typeof ack.capturePause.requestId==='string'){const state=states.get(key),client=shareClient,tracks=[...(state?.stream?.getTracks()||[])],requestId=ack.capturePause.requestId;stop(key);if(tracks.every(t=>t.readyState==='ended')&&!producers.has(key)&&!desired.has(key)){if(state)state.label.textContent='Paused by owner';updateShare();void client?.requestBinary({type:'capture-pause-receipt',sourceId:id,requestId,tracksLive:0,transportActive:false}).catch(()=>{})}return;}if(key!=='audio'&&ack.type==='video-status'&&ack.cameraTransport==='encoded-webrtc'&&ack.inboundVideo?.ready===true&&ack.inboundVideo.continuousDecodeCalls===0&&ack.inboundVideo.packetsReceived>0)cameraTransports.set(key,{...cameraTransports.get(key),encodedAt:Date.now()});else if(key!=='audio'&&ack.type==='video-livekit-status'&&ack.cameraTransport==='livekit'&&ack.inboundVideo?.ready===true&&Number.isSafeInteger(ack.inboundVideo.framesDecoded)&&ack.inboundVideo.framesDecoded>0){const t=cameraTransports.get(key)||{};cameraTransports.set(key,{...t,encodedAt:ack.inboundVideo.fullRate===true?Date.now():0,encodedLowerAt:ack.inboundVideo.fullRate===true?0:Date.now()})}else if(ack.type==='sample-receipt'&&Number.isInteger(ack.sequence)){if(key!=='audio')cameraTransports.set(key,{...cameraTransports.get(key),sampledAt:Date.now()})}else throw Error('No matching durable sensor receipt');receipts.set(key,Date.now());failedSources.delete(key);updateShare()}
 async function launchProducer(key,s,id,epoch,localClient,tries=0){if(closed||epoch!==shareEpoch||!sharing||!s.stream)return;const generation=(producerGenerations.get(key)||0)+1;producerGenerations.set(key,generation);const abort=new AbortController();const current=()=>!closed&&epoch===shareEpoch&&sharing&&producerGenerations.get(key)===generation;
  function failure(e){if(!current())return;abort.abort();producerGenerations.set(key,generation+1);producers.get(key)?.close();producers.delete(key);receipts.delete(key);const reason=String(e?.message||'Transport error').slice(0,100);failedSources.set(key,{reason});diagnostic(key,'transport-error',{reason,errorName:e?.name||'Error'});updateShare();if(desired.has(key)&&s.stream?.getTracks().some(t=>t.readyState==='live'&&!t.muted)){const timer=setTimeout(()=>{retryTimers.delete(key);if(sharing&&shareEpoch===epoch&&desired.has(key))void launchProducer(key,s,id,epoch,localClient,tries+1)},Math.min(30000,1000*2**Math.min(tries,5)));retryTimers.set(key,timer)}else if(desired.has(key))scheduleRestore(3000)}
  try{s.sourceId=id;let ownerMic=null,ownerMicEpoch=null,ownerMicStarting=false,ownerMicClosed=false,ownerMicNext=0,ownerMicFailures=0;
 // A confirmed media receipt ends an outage. Previous disconnects must not
 // accumulate across successful sharing sessions.
 function retryOwnerMic(ep){
  if(!current()||ownerMicClosed||ownerMicEpoch!==ep)return;
  ownerMicNext=Date.now()+Math.min(5000,250*2**Math.min(5,ownerMicFailures++))
 }
 const signal=async m=>(await localClient.requestBinary(m)).meta;
 function ownerMicReceipt(ack){if(key!=='audio'||ownerMicClosed||!current()||typeof ack?.epoch!=='string'||(ack.epoch===ownerMicEpoch&&Date.now()<ownerMicNext))return;const track=s.stream?.getAudioTracks()[0];if(!track||track.readyState!=='live'||!track.enabled||track.muted)return;
 if(ownerMicEpoch!==ack.epoch){const old=ownerMic;ownerMic=null;ownerMicEpoch=ack.epoch;ownerMicStarting=false;ownerMicNext=0;ownerMicFailures=0;void old?.stop()}
 if(ownerMic||ownerMicStarting)return;ownerMicStarting=true;const ep=ownerMicEpoch,bridge=createSensorBrowserAudioProducer({loadSdk:loadLiveKitSourceSdk,workerFactory:createSourceE2EEWorker,trustedUrl:location.origin.replace(/^http/,'ws'),signal,getSource:sourceId=>sourceId===id&&current()&&!ownerMicClosed&&ownerMicEpoch===ep?{sourceId:id,sourceEpoch:ep,track,audioContext:ctx,shareActive:track.readyState==='live'&&track.enabled&&!track.muted}:null,onReceipt:r=>{if(r.active===false&&ownerMic===bridge){ownerMic=null;retryOwnerMic(ep)}}});
 void bridge.start(id).then(ok=>{if(ownerMicClosed||!current()||ownerMicEpoch!==ep){void bridge.stop();return}if(ok){ownerMic=bridge;ownerMicFailures=0}else retryOwnerMic(ep)}).catch(()=>{retryOwnerMic(ep);void bridge.stop()}).finally(()=>{if(ownerMicEpoch===ep)ownerMicStarting=false})
 }
 const outputs=key==='audio'?null:createCameraOutputs({video:s.video,stream:s.stream});
 if(outputs)abort.signal.addEventListener('abort',outputs.close,{once:true});
 const opts={stream:outputs?.wideStream??s.stream,outputs,sourceId:id,send:async(meta,body)=>{const ack=key==='audio'&&localClient.sendSampleOrdered?await localClient.sendSampleOrdered(meta,body,undefined,abort.signal):await localClient.sendSample(meta,body);if(ack.sourceId!==meta.sourceId||ack.epoch!==meta.epoch||ack.sequence!==meta.sequence)throw Error('Mismatched sensor receipt');return ack},onReceipt:ack=>{if(current()){accepted(key,id,ack);if(key==='audio')tries=0;ownerMicReceipt(ack)}},onError:failure,onDiagnostic:r=>diagnostic(key,r.event,r)};const producer=key==='audio'?await microphoneProducer({...opts,audioContext:ctx}):createBrowserLiveKitCameraProducer({baseProducer:browserCameraProducer,loadSdk:loadLiveKitSourceSdk,workerFactory:createSourceE2EEWorker,trustedUrl:location.origin.replace(/^http/,'ws'),...opts,video:s.video,signal:async m=>(await localClient.requestBinary(m)).meta,onEncodedState:phase=>{if(current()){cameraTransports.set(key,{...cameraTransports.get(key),phase});updateShare()}}});if(!current()){abort.abort();producer.close();return}producers.set(key,{...producer,close(){ownerMicClosed=true;void ownerMic?.stop();abort.abort();producer.close()}});diagnostic(key,tries?'capture-reconnect':'sharing-started');updateShare()}catch(e){failure(e)}
 }
 async function startShare({restoring=false}={}){const epoch=++shareEpoch,enabled=[...states].filter(([key,s])=>(!restoring||desired.has(key))&&s.stream?.getTracks().some(t=>t.readyState==='live'&&!t.muted));if(!restoring&&enabled.length)recordIntent(enabled);if(!enabled.length){shareStatus.textContent=restoring?'Waiting to resume previously shared sensors.':'Start a camera or microphone preview first.';return}share.disabled=true;shareStatus.textContent='Connecting to sensor receiver.';try{shareClient=makeSensorClient();const localClient=shareClient;if(new Set(enabled.map(([_,s])=>s.capKey)).size!==enabled.length)throw Error('Select distinct cameras before sharing');const caps=enabled.map(([key,s])=>{if(key==='audio')return {key:s.capKey,kind:'microphone',...(ctx?.sampleRate?{sampleRate:ctx.sampleRate}:{}),...(s.stream.getAudioTracks()[0]?.getSettings()?.channelCount?{channels:s.stream.getAudioTracks()[0].getSettings().channelCount}:{})};const v=s.video,t=s.stream.getVideoTracks()[0],g=t.getSettings();return {key:s.capKey,kind:'camera',facingMode:g.facingMode,width:v.videoWidth||g.width,height:v.videoHeight||g.height}});const reg=await localClient.register(caps);if(closed||epoch!==shareEpoch)return;if(reg?.ok!==true||reg.type!=='registered'||!Array.isArray(reg.sources))throw Error('Registration unconfirmed');sharing=true;restoreAttempts=0;share.textContent='Stop sharing sensors';for(const [key,s] of enabled){if(epoch!==shareEpoch||!s.stream)continue;const id=reg.sources.find(x=>x.key===s.capKey)?.sourceId;if(!id){failedSources.set(key,{reason:'Receiver did not assign source ID'});continue}await launchProducer(key,s,id,epoch,localClient);if(s.video&&producers.has(key))setPreview(s,false)}updateShare()}catch(e){if(epoch===shareEpoch){stopShare('Receiver unavailable; reconnecting automatically. Preview remains local.',{preserveIntent:true});if(desired.size)scheduleRestore(Math.min(30000,1000*2**Math.min(restoreAttempts++,5)))}}finally{if(!closed&&epoch===shareEpoch)share.disabled=false}}
 share.onclick=()=>{if(sharing)stopShare();else void startShare()};const sharingTimer=setInterval(updateShare,750);const dualTimer=setInterval(updateDual,750);main.append(sensors);shell.append(main);
 
 const actions=el('div',null,'ipad-actions'),keep=el('button','Keep display awake'),back=el('button','Reconnect device');keep.disabled=!navigator.wakeLock;keep.title=keep.disabled?'Screen wake lock is unavailable in this browser':'';back.onclick=()=>select('reconnect');actions.append(keep,back);shell.append(actions);
 async function acquireWake(){if(appSettings)return;if(!wakeRequested||document.hidden||closed||wake)return;try{const lock=await navigator.wakeLock.request('screen');if(closed||!wakeRequested){await lock.release();return}wake=lock;keep.textContent='Allow display sleep';lock.addEventListener('release',()=>{if(wake===lock){wake=null;if(!closed)keep.textContent='Keep display awake'}})}catch{wakeRequested=false;keep.textContent='Wake lock unavailable'}}
 let unsubscribeWake=null;const wakeStatus=el('small','','muted');if(appSettings){actions.append(wakeStatus);unsubscribeWake=appSettings.subscribe(s=>{keep.disabled=s.wakeState==='unsupported';keep.textContent=s.keepAwake?'Allow display sleep':'Keep display awake';keep.setAttribute('aria-pressed',String(s.keepAwake));wakeStatus.textContent={held:'Display awake',hidden:'Wake lock released while hidden',released:'Wake lock not held',unsupported:'Screen wake lock unsupported',unavailable:'Screen wake lock unavailable','not-requested':'Display sleep allowed'}[s.wakeState]||'Wake lock not held'});keep.onclick=()=>void appSettings.local({keepAwake:!appSettings.snapshot().keepAwake})}else keep.onclick=()=>{if(wakeRequested){wakeRequested=false;wake?.release().catch(()=>{});wake=null;keep.textContent='Keep display awake'}else{wakeRequested=true;void acquireWake()}};
 // A hidden tab can continue an existing share. A preview or a
 // pending acquisition does not establish permission to share in the background.
 function background(leaving=true){
  if(leaving||!sharing)stopShare(undefined,{preserveIntent:true});
  for(const [k,s] of states){
   if(!leaving&&sharing&&desired.has(k)&&s.stream?.getTracks().some(t=>t.readyState==='live')&&
      (producers.has(k)||retryTimers.has(k)))continue;
   stop(k,{preserveIntent:true})
  }
  wake?.release().catch(()=>{});wake=null
 }
 function foreground(){
  if(closed||document.hidden)return;
  void refresh();void acquireWake();
  if(sharing&&desired.has('audio')&&ctx?.state==='suspended')void ctx.resume().catch(()=>{});
  if(desired.size)scheduleRestore(100)
 }
 on(document,'visibilitychange',()=>{if(document.hidden)background(false);else foreground()});
 on(window,'pagehide',()=>background(true));
 on(window,'pageshow',event=>{if(event.persisted)foreground()});
 function saveResume(){persistIntent();try{sessionStorage.setItem('hb-sensor-resume',JSON.stringify([...desired.values()]))}catch{}}
 async function restore(){if(closed||document.hidden||restoreBusy)return;restoreBusy=true;
  try{
   if(!intentKnown){let prior;try{prior=JSON.parse(sessionStorage.getItem('hb-sensor-resume')||'null')}catch{}if(Array.isArray(prior)&&prior.length){for(const d of prior)if(['front','rear','audio'].includes(d.kind))desired.set(d.kind,{kind:d.kind,choice:d.choice??null,capKey:d.capKey??null});persistIntent()}}
   try{sessionStorage.removeItem('hb-sensor-resume')}catch{}if(!desired.size)return;
   let waiting=false;
   for(const d of desired.values()){
    const s=states.get(d.kind);if(!s)continue;
    if(s.stream?.getTracks().some(t=>t.readyState==='live'&&!t.muted))continue;
    if(s.button.disabled){waiting=true;continue}
    let permission='unknown';try{const p=await navigator.permissions.query({name:d.kind==='audio'?'microphone':'camera'});permission=p.state;if(!permissionWatch.has(d.kind)){permissionWatch.set(d.kind,p);on(p,'change',()=>{if(p.state==='granted'&&desired.has(d.kind)){permissionButtons.get(d.kind)?.remove();permissionButtons.delete(d.kind);permissionBlocked.delete(d.kind);scheduleRestore(100)}})}}catch{}
    if(permission==='denied'||permission==='prompt'){
     if(!permissionBlocked.has(d.kind)){permissionBlocked.add(d.kind);diagnostic(d.kind,'capture-error',{errorName:'NotAllowedError'});const resume=el('button','Allow previously shared '+(d.kind==='audio'?'microphone':'camera'));permissionButtons.set(d.kind,resume);resume.onclick=async()=>{resume.remove();permissionButtons.delete(d.kind);permissionBlocked.delete(d.kind);if(!desired.has(d.kind))return;await s.button.onclick();if(!sharing)await startShare({restoring:true});else scheduleRestore(100)};sensors.append(resume)}
     continue;
    }
    permissionBlocked.delete(d.kind);permissionButtons.get(d.kind)?.remove();permissionButtons.delete(d.kind);
    if(s.choice&&d.choice){if(![...s.choice.options].some(o=>o.value===d.choice)){waiting=true;continue}s.choice.value=d.choice}
    diagnostic(d.kind,'capture-reconnect');await s.button.onclick();if(!s.stream)waiting=true;else if(d.capKey&&s.capKey!==d.capKey){diagnostic(d.kind,'capture-error',{errorName:'NotFoundError'});stop(d.kind,{preserveIntent:true});shareStatus.textContent='Previously selected sensor unavailable; waiting for the same device.';waiting=true}else if(!d.capKey){desired.set(d.kind,{...d,capKey:s.capKey});persistIntent()}
   }
   const good=[...desired.keys()].filter(k=>states.get(k)?.stream?.getTracks().some(t=>t.readyState==='live'&&!t.muted));
   if(good.length){if(!sharing)await startShare({restoring:true});else for(const k of good){if(producers.has(k)||retryTimers.has(k))continue;const s=states.get(k);if(shareClient){try{if(!s.sourceId){const t=k==='audio'?s.stream.getAudioTracks()[0]:s.stream.getVideoTracks()[0],g=t.getSettings(),cap=k==='audio'?{key:s.capKey,kind:'microphone',sampleRate:ctx?.sampleRate,channels:g.channelCount}:{key:s.capKey,kind:'camera',width:s.video.videoWidth||g.width,height:s.video.videoHeight||g.height,facingMode:g.facingMode};const r=await shareClient.register([cap]);s.sourceId=r.sources?.find(x=>x.key===s.capKey)?.sourceId;if(!s.sourceId)throw Error('Source registration unconfirmed')}void launchProducer(k,s,s.sourceId,shareEpoch,shareClient)}catch{waiting=true}}else waiting=true}}
   if(waiting&&desired.size)scheduleRestore(3000);
  }finally{restoreBusy=false}
 }
 on(window,'pointerdown',()=>{if(desired.has('audio')&&ctx?.state==='suspended')void ctx.resume().then(()=>scheduleRestore(100)).catch(()=>{})});on(window,'keydown',()=>{if(desired.has('audio')&&ctx?.state==='suspended')void ctx.resume().then(()=>scheduleRestore(100)).catch(()=>{})});root.append(shell);void restore();return{saveResume,micOff:()=>!states.get('audio')?.stream?.getAudioTracks().some(t=>t.readyState==='live'),close(){closed=true;torch.close();unsubscribeWake?.();if(restoreTimer)clearTimeout(restoreTimer);clearInterval(timer);clearInterval(refreshTimer);clearInterval(consoleTimer);clearInterval(dualTimer);clearInterval(sharingTimer);background(true);for(const l of listeners)l()}};
}











