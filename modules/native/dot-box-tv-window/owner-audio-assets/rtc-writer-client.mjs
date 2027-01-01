// Node side of the already authorized owner controller. No listener.
// Uses exact per-epoch capability on existing browser-fast pipe; not call PCM.
import net from 'node:net';
export function createRtcWriterClient({pipe,capability,connect=net.createConnection,timeoutMs=150}){
 if(!/^\\\\\.\\pipe\\housebot-browser-fast-audio-v1$/.test(pipe)||!/^[a-f0-9]{64}$/.test(capability))throw Error('exact existing local writer capability required');
 let socket=null,ready=false,closed=false,buffer='',pending=new Map();
 const fail=()=>{ready=false;for(const p of pending.values()){clearTimeout(p.timer);p.resolve({accepted:false,reason:'writer-offline'})}pending.clear()};
 async function start(){if(socket)throw Error('already connected');socket=connect(pipe);socket.setEncoding('utf8');await new Promise((resolve,reject)=>{
 const timer=setTimeout(()=>{socket.destroy();reject(Error('writer auth timeout'))},1000);
 socket.on('connect',()=>socket.write('rtc '+capability+'\n'));socket.on('error',()=>{clearTimeout(timer);fail();reject(Error('writer unavailable'))});
 socket.on('close',()=>{clearTimeout(timer);fail();if(!ready)reject(Error('writer closed'))});
 socket.on('data',chunk=>{buffer+=chunk;if(buffer.length>65536){socket.destroy();return}let i;while((i=buffer.indexOf('\n'))>=0){let m;try{m=JSON.parse(buffer.slice(0,i))}catch{socket.destroy();return}buffer=buffer.slice(i+1);if(!ready){if(m.type!=='owner-rtc-writer-authenticated'){socket.destroy();return}ready=true;clearTimeout(timer);resolve();continue}const p=pending.get(m.receiverGeneration+":"+m.sequence);if(p){pending.delete(m.receiverGeneration+":"+m.sequence);clearTimeout(p.timer);p.resolve(m)}}});
 });}
 function offer(meta,pcm){
  if(closed||!ready||!socket||socket.destroyed||pending.size>=3||socket.writableLength>32768||pending.has(meta.receiverGeneration+":"+meta.sequence))return Promise.resolve({accepted:false,reason:'writer-backpressure'});
  const body=Buffer.from(pcm);if(body.length!==meta.sampleCount*meta.channels*4||body.length>32768)return Promise.resolve({accepted:false,reason:'frame-size'});
  return new Promise(resolve=>{const timer=setTimeout(()=>{pending.delete(meta.receiverGeneration+":"+meta.sequence);resolve({accepted:false,reason:'writer-ack-expired'})},timeoutMs);pending.set(meta.receiverGeneration+":"+meta.sequence,{resolve,timer});socket.write(JSON.stringify({type:'owner-rtc-decoded',meta,pcm:body.toString('base64')})+'\n');body.fill(0)});
 }
 return {start,offer,close(){closed=true;fail();socket?.destroy()}};
}
// Existing controller's dedicated receiver page only; never bind the visible TV
// page or a remote origin. The caller owns the already-authorized page lifecycle.
export async function bindOwnerDecodedPage({page,exactOrigin,writer,grant}){
 if(!page||typeof exactOrigin!=='string'||!exactOrigin.startsWith('http://127.0.0.1:'))throw Error('exact local owner page required');
 await page.exposeBinding('housebotOwnerDecodedPcm',async ({page:sourcePage,frame},m)=>{
  if(sourcePage!==page||frame!==page.mainFrame()||new URL(frame.url()).origin!==exactOrigin)return{accepted:false,reason:'wrong-page'};
  if(m.sourceId!==grant.sourceId||m.sourceEpoch!==grant.sourceEpoch||m.rtcEpoch!==grant.epoch||m.publisherIdentity!==grant.publisherIdentity||!Array.isArray(m.pcm)||m.pcm.length>32768||m.pcm.some(n=>!Number.isInteger(n)||n<0||n>255))return{accepted:false,reason:'wrong-epoch-or-frame'};
  const {pcm,...meta}=m;return writer.offer(meta,Uint8Array.from(pcm));
 });
}


