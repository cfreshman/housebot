// Device ranges are hints. Record the granted stream and separate it from final encoded metadata.
export const requestVideo={facingMode:{ideal:'environment'},width:{ideal:3840},height:{ideal:2160},frameRate:{ideal:60},aspectRatio:{ideal:16/9}}
const mode=track=>{
 const a=track.getSettings?.()||{}
 return Object.fromEntries(['width','height','frameRate','facingMode','resizeMode','aspectRatio'].map(k=>[k,a[k]]).filter(r=>r[1]!=null))
}
const shape=s=>[Math.max(s.width||0,s.height||0),Math.min(s.width||0,s.height||0)]
const ultra=s=>shape(s)[0]>=3840&&shape(s)[1]>=2160
function measured(track,video){
 if(!video?.requestVideoFrameCallback)return Promise.resolve(null)
 return new Promise(resolve=>{
   const a=[];let handle
   const end=()=>{
     clearTimeout(timer);video.cancelVideoFrameCallback?.(handle)
     const head=a[2],tail=a.at(-1)
     if(!head||tail.t<=head.t||a.length<8)return resolve(null)
     const dt=tail.t-head.t
     resolve({count:a.length,spanMs:dt*1000,mediaFps:(tail.i-head.i)/dt,callbackFps:(a.length-3)/dt,wallMs:tail.w-head.w})
   }
   function next(t,f){
     a.push({i:f.presentedFrames,t:f.mediaTime,w:t})
     if(a.length>3&&f.mediaTime-a[2].t>=.7)return end()
     handle=video.requestVideoFrameCallback(next)
   }
   const timer=setTimeout(end,1400);handle=video.requestVideoFrameCallback(next)
 })
}
export function bits(s){
 const pixels=(s.width||1920)*(s.height||1080),rate=s.frameRate||30
 return Math.round(pixels*(rate<=30?.153*rate:.153*30+.108*(rate-30))/100000)*100000||4000000
}
export async function negotiate(track,video,observe=measured){
 let capabilities={}
 try{
  const c=track.getCapabilities?.()||{}
  for(const k of ['width','height','aspectRatio','frameRate','resizeMode','facingMode','zoom','focusMode','exposureMode'])if(c[k]!=null)capabilities[k]=c[k]
 }catch{}
 const initial=mode(track),attempts=[],reasons=[]
 const request=async(w,h,hz,cap=false)=>{
  if(!track.applyConstraints)return false
  const v={width:{exact:w},height:{exact:h},frameRate:cap?{ideal:hz,max:hz}:{ideal:hz,min:hz*.96}}
  try{await track.applyConstraints(v);attempts.push({target:[w,h,hz],granted:mode(track)});return true}
  catch(e){attempts.push({target:[w,h,hz],error:e.name});return false}
 }
 const c=capabilities,can=(w,h)=>!(c.width?.max<w||c.height?.max<h)
 if(!ultra(initial)&&can(3840,2160)){
   if(!((c.frameRate?.max??60)>=57.6&&await request(3840,2160,60)))await request(3840,2160,30)
 }else if(ultra(initial)&&(initial.frameRate||0)<55&&(c.frameRate?.max??60)>=57.6)await request(3840,2160,60)
 let current=mode(track)
 if(!ultra(current)&&shape(current)[0]<1920&&can(1920,1080)){
   if(!((c.frameRate?.max??60)>=57.6&&await request(1920,1080,60)))await request(1920,1080,30)
 }
 current=mode(track)
 let cadence=null,encoding=null
 if(current.frameRate>42){
   const h264=ultra(current)?'avc1.640034':'avc1.64002a'
   const info=navigator.mediaCapabilities?.encodingInfo
   const query={type:'record',video:{contentType:'video/mp4; codecs="'+h264+'"',width:current.width,height:current.height,bitrate:bits(current),framerate:current.frameRate}}
   const probe=info?Promise.race([navigator.mediaCapabilities.encodingInfo(query).then(({supported,smooth,powerEfficient})=>({supported,smooth,powerEfficient})).catch(()=>null),new Promise(r=>setTimeout(()=>r(null),900))]):Promise.resolve(null)
   ;[cadence,encoding]=await Promise.all([observe(track,video),probe])
   // Preview timestamps are a warning about sustained delivery, never exposure timestamps.
   const slow=cadence?.spanMs>=600&&cadence.mediaFps<current.frameRate*.88
   if(slow||(encoding?.supported&&encoding.smooth===false)){
     if(await request(...shape(current),30,true))reasons.push(slow?'preview-cadence':'encoder-smoothness')
   }
 }
 const granted=mode(track)
 if(!ultra(granted))reasons.push('browser-resolution')
 if((granted.frameRate??60)<55&&!reasons.some(x=>x==='preview-cadence'||x==='encoder-smoothness'))reasons.push('browser-frame-rate')
 return {requested:requestVideo,capabilities,initial,attempts,granted,cadence,encoding,reasons,requestedBps:bits(granted)}
}
export function chooseRecorder(stream,q,Recorder=MediaRecorder){
 const mic=stream.getAudioTracks().length>0,a=mic?',mp4a.40.2':''
 const big=ultra(q.granted),fast=q.granted.frameRate>32
 const profile=big?(fast?'640034':'640033'):(fast?'64002a':'42E028')
 const codecs=['video/mp4;codecs=avc1.'+profile+a,'video/mp4;codecs=avc1'+a,'video/mp4','video/webm;codecs=vp9'+(mic?',opus':''),'video/webm','']
 for(const mimeType of codecs){
   if(mimeType&&Recorder.isTypeSupported&&!Recorder.isTypeSupported(mimeType))continue
   try{
     const r=new Recorder(stream,{...(mimeType?{mimeType}:{}),videoKeyFrameIntervalDuration:1000,videoBitsPerSecond:q.requestedBps})
     q.recorder={mime:r.mimeType,configuredBps:r.videoBitsPerSecond,audioBps:r.audioBitsPerSecond}
     return r
   }catch{}
 }
 throw Error('No supported camera encoder.')
}
export function qualityLabel(q){
 const v=q.granted
 return (v.width&&v.height?v.width+' × '+v.height:'Camera')+(v.frameRate?' · '+Math.round(v.frameRate)+' fps':'')
}
