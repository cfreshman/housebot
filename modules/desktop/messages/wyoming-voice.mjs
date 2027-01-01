import {createConnection} from 'node:net'
import {once} from 'node:events'
const PCM={rate:16000,width:2,channels:1},MAX_AUDIO=19200000
const asObject=x=>x!==null&&typeof x==='object'&&!Array.isArray(x)
const limits={header:65536,data:1048576,payload:1048576}
const length=(v,max)=>{if(v==null)return 0;if(!Number.isSafeInteger(v)||v<0||v>max)throw Error('Invalid Wyoming event length');return v}
const format=x=>{const {rate,width,channels}=x;if(!Number.isSafeInteger(rate)||rate<=0||!Number.isSafeInteger(width)||width<1||width>4||!Number.isSafeInteger(channels)||channels<1)throw Error('Invalid PCM format');return {rate,width,channels}}
const sameFormat=(a,b)=>a.rate===b.rate&&a.width===b.width&&a.channels===b.channels
export function encodeEvent(type,data={},payload=Buffer.alloc(0)){
 if(typeof type!=='string'||!type||!asObject(data)||!Buffer.isBuffer(payload))throw Error('Invalid Wyoming event')
 const meta=Object.keys(data).length?Buffer.from(JSON.stringify(data)):Buffer.alloc(0)
 const head=Buffer.from(JSON.stringify({type,...(meta.length?{data_length:meta.length}:{}),...(payload.length?{payload_length:payload.length}:{})})+'\n')
 length(head.length,limits.header);length(meta.length,limits.data);length(payload.length,limits.payload)
 return Buffer.concat([head,meta,payload])
}
// One TCP chunk may contain part of a header, a split binary payload, or many events.
export async function* readEvents(source){
 let buf=Buffer.alloc(0),head=null,dl=0,pl=0
 for await(const part of source){
   buf=Buffer.concat([buf,part])
   while(true){
     if(!head){
       const at=buf.indexOf(10)
       if(at<0){length(buf.length,limits.header);break}
       length(at,limits.header);head=JSON.parse(buf.subarray(0,at).toString('utf8'));buf=buf.subarray(at+1)
       if(!asObject(head)||typeof head.type!=='string'||!head.type||(head.data!==undefined&&!asObject(head.data)))throw Error('Invalid Wyoming header')
       dl=length(head.data_length,limits.data);pl=length(head.payload_length,limits.payload)
     }
     if(buf.length<dl+pl)break
     const extra=dl?JSON.parse(buf.subarray(0,dl).toString('utf8')):{}
     if(!asObject(extra))throw Error('Invalid Wyoming data')
     const event={type:head.type,data:{...head.data,...extra},payload:Buffer.from(buf.subarray(dl,dl+pl))}
     buf=buf.subarray(dl+pl);head=null
     yield event
   }
 }
 if(head||buf.length)throw Error('Truncated Wyoming event')
}
function link({host,port,timeoutMs=15000,signal}){
 if(typeof host!=='string'||!host||!Number.isInteger(port)||port<1||port>65535)throw Error('Explicit Wyoming TCP endpoint required')
 const socket=createConnection({host,port});socket.on('error',()=>{});socket.setTimeout(timeoutMs,()=>socket.destroy(Error('Wyoming timeout')))
 const abort=()=>socket.destroy(Error('Wyoming cancelled'))
 if(signal?.aborted)abort();else signal?.addEventListener('abort',abort,{once:true})
 const ready=once(socket,'connect');ready.catch(()=>{})
 const close=()=>{signal?.removeEventListener('abort',abort);socket.destroy()}
 return {events:readEvents(socket),close,send:async(...parts)=>{await ready;await new Promise((ok,no)=>socket.write(encodeEvent(...parts),e=>e?no(e):ok()))}}
}
function serverError(e){if(e.type==='error')throw Error('Wyoming service error: '+String(e.data.code||'unknown'))}
async function select(c,name){if(name)await c.send('select-program',{name})}
export function createWyomingVoice(endpoint){
 return {
  async describe({signal}={}){
   const c=link({...endpoint,signal})
   try{await c.send('describe');for await(const e of c.events){serverError(e);if(e.type==='info')return e.data}throw Error('Wyoming info missing')}finally{c.close()}
  },
  // Matches the existing Nemotron session seam: open, push, finish(byteCount), cancel.
  open(_session,{program,model,language,onPartial=()=>{},signal}={}){
   const c=link({...endpoint,signal});let bytes=0,stopped=false,closed=false
   let chain=(async()=>{await select(c,program);await c.send('transcribe',{...(model?{name:model}:{}),...(language?{language}:{})});await c.send('audio-start',{...PCM,timestamp:0})})()
   chain.catch(()=>{})
   const result=(async()=>{
     for await(const e of c.events){
       serverError(e)
       if(e.type==='transcript-chunk'&&typeof e.data.text==='string')onPartial(e.data.text)
       if(e.type==='transcript'&&typeof e.data.text==='string')return e.data.text
     }
     throw Error('Wyoming closed before final transcript')
   })();result.catch(()=>{})
   const close=()=>{closed=true;c.close()}
   return {
    push(pcm){
      if(stopped||closed||!Buffer.isBuffer(pcm)||!pcm.length||pcm.length%2||pcm.length>65536||bytes+pcm.length>MAX_AUDIO)return Promise.reject(Error('Invalid Wyoming ASR audio frame'))
      const timestamp=Math.floor(bytes/32),chunk=Buffer.from(pcm);bytes+=chunk.length
      const p=chain.then(()=>c.send('audio-chunk',{...PCM,timestamp},chunk)).finally(()=>chunk.fill(0));chain=p;chain.catch(()=>{});return p
    },
    async finish(expected=bytes){
      if(stopped||closed||expected!==bytes||!bytes){close();throw Error('Incomplete Wyoming recording')}
      stopped=true
      try{await chain;await c.send('audio-stop',{timestamp:Math.floor(bytes/32)});return await result}finally{close()}
    },
    async cancel(){close()},
    bytes:()=>bytes
   }
  },
  // Stream returned PCM chunks to an explicitly selected consumer; no playback side effect.
  async *synthesize(text,{program,voice,signal}={}){
   if(typeof text!=='string'||!text.trim())throw Error('Text is required')
   const c=link({...endpoint,signal});let f=null,chunks=0
   try{
     await select(c,program);await c.send('synthesize',{text,...(voice?{voice}:{})})
     for await(const e of c.events){
       serverError(e)
       if(e.type==='audio-start'){if(f)throw Error('Duplicate Wyoming audio start');f=format(e.data)}
       else if(e.type==='audio-chunk'){
         const current=format(e.data)
         if(!f||!sameFormat(f,current)||!e.payload.length||e.payload.length%(f.width*f.channels))throw Error('Invalid Wyoming TTS audio chunk')
         chunks++;yield {...f,timestamp:e.data.timestamp??null,pcm:e.payload}
       }else if(e.type==='audio-stop'){if(!f||!chunks)throw Error('Empty Wyoming TTS audio');return}
     }
     throw Error('Wyoming closed before audio-stop')
   }finally{c.close()}
  }
 }
}
