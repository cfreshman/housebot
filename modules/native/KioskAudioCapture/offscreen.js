// The output remains silent: captured tab audio is suppressed by Chrome.
// A native host handshake must succeed before requesting the tab stream.
let session=null
const report=state=>chrome.runtime.sendMessage({target:'worker',state}).catch(()=>{})
const encode=bytes=>{let s='';for(const v of bytes)s+=String.fromCharCode(v);return btoa(s)}
async function stop(state='idle'){
 const s=session
 if(s&&state==='idle'&&s.worklet&&!s.stopping){
   s.stopping=true
   try{
     const drained=new Promise((resolve,reject)=>{
       s.drain={resolve,reject,flushed:false}
       s.drainTimer=setTimeout(()=>reject(Error('audio source drain timed out')),1500)
     })
     s.worklet.port.postMessage({type:'flush'})
     await drained
   }catch{state='error'}
 }
 if(session!==s)return
 session=null
 if(s){
   clearTimeout(s.timer);clearTimeout(s.drainTimer);s.drain?.reject(Error('source closed'));try{s.port?.disconnect()}catch{}
   for(const t of s.stream?.getTracks()??[])t.stop()
   try{await s.context?.close()}catch{}
 }
 await report(state)
}
async function start(streamId){
 if(session)await stop()
 const s={seq:0,inFlight:new Map(),pending:[],epoch:crypto.randomUUID(),maxQueueDepth:0};session=s
 try{
   const port=s.port=chrome.runtime.connectNative('dev.housebot.kiosk_audio')
   function checkDrain(){
     if(s.drain?.flushed&&!s.pending.length&&!s.inFlight.size){clearTimeout(s.drainTimer);s.drain.resolve()}
   }
   function pump(){
     while(session===s&&s.inFlight.size<5&&s.pending.length){
       const item=s.pending.shift()
       try{s.inFlight.set(item.sequence,item);port.postMessage(item)}
       catch{void stop('error');return}
     }
     checkDrain()
   }
   const ready=new Promise((resolve,reject)=>{
     s.timer=setTimeout(()=>reject(Error('local group bridge unavailable')),2500)
     port.onMessage.addListener(m=>{
       if(session!==s)return
       if(m?.type==='ready'){clearTimeout(s.timer);resolve()}
       if(m?.type==='ack'&&Number.isInteger(m.sequence)){
         const item=s.inFlight.get(m.sequence)
         if(!item||m.accepted!==true){void stop('error');return}
         s.inFlight.delete(m.sequence)
         s.worklet?.port.postMessage({type:'ack',firstFrame:item.firstFrame})
         pump()
       }
       if(m?.type==='error')void stop('error')
     })
     port.onDisconnect.addListener(()=>{reject(Error('local group bridge closed'));if(session===s)void stop('error')})
   })
   port.postMessage({type:'open',epoch:s.epoch})
   await ready
   if(session!==s)return
   s.stream=await navigator.mediaDevices.getUserMedia({audio:{mandatory:{chromeMediaSource:'tab',chromeMediaSourceId:streamId}},video:false})
   if(session!==s){for(const t of s.stream.getTracks())t.stop();return}
   for(const t of s.stream.getTracks())t.addEventListener('ended',()=>{if(session===s)void stop()})
   const ctx=s.context=new AudioContext({sampleRate:48000})
   await ctx.audioWorklet.addModule('capture-worklet.js')
   const worklet=s.worklet=new AudioWorkletNode(ctx,'housebot-kiosk-capture',{numberOfInputs:1,numberOfOutputs:1,outputChannelCount:[2],channelCount:2,channelCountMode:'explicit'})
   const source=ctx.createMediaStreamSource(s.stream);source.connect(worklet)
   // Zero-output worklet connected only to keep Chrome's render quantum running.
   // It never forwards captured PCM to the browser's physical destination.
   worklet.connect(ctx.destination)
   worklet.port.onmessage=({data:m})=>{
      if(session!==s)return
      if(m?.type==='flushed'){if(s.drain){s.drain.flushed=true;checkDrain()}return}
      if(m?.type==='overflow'){awaitReportOverflow(m);return}
      if(m?.type!=='pcm'||!(m.samples instanceof ArrayBuffer)||!Number.isSafeInteger(m.firstFrame))return
      const sequence=s.seq++
      const item={type:'pcm',epoch:s.epoch,sequence,firstFrame:m.firstFrame,frames:m.samples.byteLength/8,rate:ctx.sampleRate,
                  pcmBase64:encode(new Uint8Array(m.samples))}
      s.pending.push(item);s.maxQueueDepth=Math.max(s.maxQueueDepth,s.pending.length+s.inFlight.size)
      // No normal packet skipping. Bound the worklet-to-native outstanding
      // interval and explicitly fail/restore ordinary tab playback on exhaustion.
      if(s.pending.length+s.inFlight.size>25){awaitReportOverflow({reason:'native-backpressure',firstFrame:m.firstFrame});return}
      pump()
   }
   function awaitReportOverflow(m){
     void chrome.runtime.sendMessage({target:'worker',state:'error',reason:'audio-backpressure-overflow',firstUnavailableFrame:m.firstFrame,maxQueueDepth:s.maxQueueDepth}).catch(()=>{})
     void stop('error')
   }
   await ctx.resume();await report('live')
 }catch{if(session===s)await stop('error')}
}
chrome.runtime.onMessage.addListener((m,sender)=>{
 if(sender.id!==chrome.runtime.id||(sender.url&&sender.url!==chrome.runtime.getURL('worker.js'))||m?.target!=='offscreen')return
 if(m.type==='start'&&typeof m.streamId==='string')void start(m.streamId)
 else if(m.type==='stop')void stop()
})
