import {readExternalCameraStream} from './external-camera-preview.mjs'
import {spawn} from 'node:child_process'
import {randomUUID} from 'node:crypto'
const CHUNK=1400000
// ISO BMFF framing: no private image decode or transcode. Each chunk preserves exact byte order.
export class Mp4Framer{
 constructor(){this.buf=Buffer.alloc(0);this.init=[];this.fragment=[];this.gotInit=false}
 push(data){
  this.buf=Buffer.concat([this.buf,data]);const out=[]
  while(this.buf.length>=8){
    let size=this.buf.readUInt32BE(0),header=8;const type=this.buf.toString('ascii',4,8)
    if(size===1){if(this.buf.length<16)break;const n=this.buf.readBigUInt64BE(8);if(n>16000000n)throw Error('MP4 box too large');size=Number(n);header=16}
    if(size<header||size>16000000)throw Error('Invalid MP4 box')
    if(this.buf.length<size)break
    const box=Buffer.from(this.buf.subarray(0,size));this.buf=this.buf.subarray(size)
    if(!this.gotInit){
      this.init.push(box)
      if(type==='moov'){
       const bytes=Buffer.concat(this.init);const i=bytes.indexOf(Buffer.from('avcC'))
       if(i<0||i+8>bytes.length||bytes[i+4]!==1)throw Error('Expected AVC decoder config')
       const codec='avc1.'+bytes.subarray(i+5,i+8).toString('hex');this.gotInit=true;this.init=[]
       out.push({kind:'init',codec,bytes})
      }
    }else{
      if(type==='moof'&&this.fragment.some(b=>b.toString('ascii',4,8)==='moof'))throw Error('Incomplete MP4 fragment')
      if(type==='moof'||this.fragment.length||['styp','sidx','prft'].includes(type))this.fragment.push(box)
      if(type==='mdat'){
       if(!this.fragment.length)throw Error('Missing MP4 fragment');out.push({kind:'media',bytes:Buffer.concat(this.fragment)});this.fragment=[]
      }
    }
  }
  return out
 }
}
export function createCameraStreamProvider({ffmpeg,rtspPort=18554,enabled=false,launch=spawn,externalStream=readExternalCameraStream}={}){
 const sessions=new Map(),allowed=new Set(['living','kitchen'])
 function stop(id){const s=sessions.get(id);if(!s)return;sessions.delete(id);clearTimeout(s.timer);s.closed=true;s.wake?.();if(!s.proc.killed)s.proc.kill();s.queue=[]}
 function touch(s){clearTimeout(s.timer);s.timer=setTimeout(()=>stop(s.id),15000);s.timer.unref?.()}
 function open(camera){
  if(!enabled||!ffmpeg)throw Error('Local encoded camera relay is not enabled')
  if(allowed.has(camera))return openPath(rtspPort,camera);return Promise.resolve(externalStream(camera)).then(external=>{if(!external)throw Error('Unknown camera or native encoded stream not ready');return openPath(external.rtspPort,external.path)})
 }
 function openPath(port,path){
  const id=randomUUID(),proc=launch(ffmpeg,['-nostdin','-hide_banner','-loglevel','error','-rtsp_transport','tcp','-i','rtsp://127.0.0.1:'+port+'/'+path,'-fflags','+genpts','-map','0:v:0','-an','-c:v','copy','-movflags','+frag_keyframe+empty_moov+default_base_moof','-frag_duration','250000','-f','mp4','pipe:1'],{stdio:['ignore','pipe','ignore'],windowsHide:true})
  const s={id,proc,queue:[],bytes:0,closed:false,framer:new Mp4Framer(),timer:null,wake:null};sessions.set(id,s);touch(s)
  proc.stdout.on('data',data=>{if(s.closed)return;try{
    for(const f of s.framer.push(data)){
     for(let i=0;i<f.bytes.length;i+=CHUNK){const bytes=Buffer.from(f.bytes.subarray(i,i+CHUNK));s.bytes+=bytes.length;s.queue.push({kind:f.kind,codec:f.codec,bytes,complete:i+bytes.length===f.bytes.length})}
    }
    if(s.bytes>8000000){stop(id);return}s.wake?.()
   }catch{stop(id)}})
  proc.on('error',()=>stop(id));proc.on('exit',()=>stop(id));return {id}
 }
 async function pull(id){
  const s=sessions.get(id);if(!s)throw Error('Camera session ended');touch(s)
  if(!s.queue.length)await new Promise(resolve=>{const t=setTimeout(()=>{s.wake=null;resolve()},2500);s.wake=()=>{clearTimeout(t);s.wake=null;resolve()}})
  if(s.closed)throw Error('Camera session ended');const item=s.queue.shift();if(!item)return {waiting:true}
  s.bytes-=item.bytes.length;return {kind:item.kind,codec:item.codec,complete:item.complete,bytes:item.bytes}
 }
 return {enabled:!!enabled,open,pull,close:id=>{stop(id);return {closed:true}},closeAll:()=>{for(const id of sessions.keys())stop(id)}}
}
