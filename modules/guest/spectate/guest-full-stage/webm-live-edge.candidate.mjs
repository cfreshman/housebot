import {LiveFragmentQueue} from './live-fragment-queue.candidate.mjs'; import {webmIndependentStart} from './fragment-keyframe-metadata.candidate.mjs';
import {spawn} from 'node:child_process';import {randomUUID} from 'node:crypto';
const EBML=0x1a45dfa3,SEG=0x18538067,CLUSTER=0x1f43b675,MAX=8_000_000,CHUNK=1_400_000;
function vint(b,p,id){if(p>=b.length)return null;let first=b[p],mask=0x80,w=1;while(w<=8&&!(first&mask)){mask>>=1;w++}if(w>8||id&&w>4)throw Error('Invalid EBML variable integer');if(p+w>b.length)return null;let value=BigInt(id?first:first&(mask-1));for(let j=1;j<w;j++)value=(value<<8n)|BigInt(b[p+j]);const unknown=!id&&value===((1n<<BigInt(w*7))-1n);if(!unknown&&value>BigInt(Number.MAX_SAFE_INTEGER))throw Error('Oversized EBML value');return {w,value:unknown?null:Number(value)}}
function header(b,p=0){const i=vint(b,p,true);if(!i)return null;const s=vint(b,p+i.w,false);if(!s)return null;return {id:i.value,size:s.value,n:i.w+s.w}}
export class WebmFramer{
 constructor(codec='vp8'){if(!['vp8','vp9','av1'].includes(codec))throw Error('Unsupported WebM codec');this.codec=codec;this.buf=Buffer.alloc(0);this.init=[];this.segment=false;this.sentInit=false}
 push(data){this.buf=Buffer.concat([this.buf,data]);if(this.buf.length>MAX)throw Error('WebM buffer exceeded');const out=[];
 while(this.buf.length){const h=header(this.buf);if(!h)break;
  if(!this.segment){if(h.id===SEG){this.init.push(this.buf.subarray(0,h.n));this.buf=this.buf.subarray(h.n);this.segment=true;continue}if(h.id!==EBML||h.size===null)throw Error('Expected WebM initialization');if(this.buf.length<h.n+h.size)break;this.init.push(this.buf.subarray(0,h.n+h.size));this.buf=this.buf.subarray(h.n+h.size);continue}
  if(h.id!==CLUSTER){if(h.size===null)throw Error('Unsupported unknown-size WebM element');if(this.buf.length<h.n+h.size)break;if(!this.sentInit)this.init.push(this.buf.subarray(0,h.n+h.size));this.buf=this.buf.subarray(h.n+h.size);continue}
  let end=null;if(h.size!==null){end=h.n+h.size;if(this.buf.length<end)break}else{let offset=h.n;while(offset<this.buf.length){const child=header(this.buf,offset);if(!child)break;if(child.id===CLUSTER){end=offset;break}if(child.size===null)throw Error('Unknown nested WebM size');if(offset+child.n+child.size>this.buf.length)break;offset+=child.n+child.size}if(end===null)break}
  if(!this.sentInit){out.push({kind:'init',codec:this.codec,mime:'video/webm; codecs="'+this.codec+'"',bytes:Buffer.concat(this.init)});this.init=[];this.sentInit=true}
  out.push({kind:'media',bytes:Buffer.from(this.buf.subarray(0,end))});this.buf=this.buf.subarray(end);
 }
 return out
 }
}
export function createWebmProvider({ffmpeg,resolveSource,launch=spawn,onQueueStats=()=>{}}){
 const sessions=new Map();
 function close(id){const s=sessions.get(id);if(!s)return {closed:true};sessions.delete(id);clearTimeout(s.timer);s.closed=true;s.wake?.();s.proc.kill();s.queue.units=[];return {closed:true}}
 function touch(s){clearTimeout(s.timer);s.timer=setTimeout(()=>close(s.id),15000);s.timer.unref?.()}
 async function open(source){const r=await resolveSource(source);if(!r||!['vp8','vp9','av1'].includes(r.codec)||!Number.isSafeInteger(r.rtspPort)||!/^[-a-z0-9]+$/.test(r.path))throw Error('WebM source unavailable');const id=randomUUID(),proc=launch(ffmpeg,['-nostdin','-hide_banner','-loglevel','error','-rtsp_transport','tcp','-i','rtsp://127.0.0.1:'+r.rtspPort+'/'+r.path,'-map','0:v:0','-an','-c:v','copy','-live','1','-cluster_time_limit','250','-cluster_size_limit','500000','-flush_packets','1','-f','webm','pipe:1'],{stdio:['ignore','pipe','ignore'],windowsHide:true});const s={id,proc,queue:new LiveFragmentQueue(),source,lastStats:0,framer:new WebmFramer(r.codec),closed:false,timer:null,wake:null};sessions.set(id,s);touch(s);
 proc.stdout.on('data',b=>{try{for(const x of s.framer.push(b)){s.queue.push({...x,independent:x.kind==='media'&&webmIndependentStart(x.bytes)})}if(s.queue.stats().resetNeeded){onQueueStats({source:s.source,reason:'bounded-reset',...s.queue.stats()});close(id);return}s.wake?.()}catch{close(id)}});proc.on('error',()=>close(id));proc.on('exit',()=>close(id));return {id}}
 async function pull(id){const s=sessions.get(id);if(!s)throw Error('Camera session ended');touch(s);if(!s.queue.units.length)await new Promise(resolve=>{const timer=setTimeout(()=>{s.wake=null;resolve()},2500);s.wake=()=>{clearTimeout(timer);s.wake=null;resolve()}});if(s.closed)throw Error('Camera session ended');const x=s.queue.pull();if(Date.now()-s.lastStats>=1000){s.lastStats=Date.now();onQueueStats({source:s.source,reason:'pull',fragmentAgeMs:x.ageMs,...s.queue.stats()})};return x}
 return {open,pull,close,closeAll:()=>{for(const id of [...sessions.keys()])close(id)}}
}

