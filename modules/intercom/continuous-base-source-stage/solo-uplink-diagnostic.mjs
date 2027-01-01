/** One expressly authorized solo test of actual accepted outgoing PCM.
 * No independent microphone, archive, ongoing recording, network, or raw
 * output. Exact phrase result only; unmatched private words never persisted.
 */
import {readFileSync,writeFileSync,renameSync,unlinkSync} from 'node:fs';
const EXPECTED='The blue notebook is on the kitchen table';
const FRAME_BYTES=2560,FRAME_MS=80,MAX_BYTES=192000;
const same=(a,b)=>a?.sessionId===b?.sessionId&&a?.epoch===b?.epoch;
const words=s=>String(s??'').toLowerCase().replace(/[^a-z\s]/g,' ').trim().split(/\s+/).filter(Boolean);
function valid(x,now){return x?.version===1&&/^[a-f0-9-]{36}$/i.test(x.nonce)&&typeof x.sessionId==='string'&&x.sessionId.length<=160&&Number.isSafeInteger(x.epoch)&&Number.isFinite(x.startAt)&&Number.isFinite(x.endAt)&&x.endAt>x.startAt&&x.endAt-x.startAt<=6000&&x.startAt-now<=10000&&now<=x.endAt+30000}
function metrics(pcm){
 let peak=0,squares=0,clips=0,n=0;const windows=[];let sub=0,count=0;
 for(let i=0;i<pcm.length;i+=2){const v=pcm.readInt16LE(i),abs=Math.abs(v);peak=Math.max(peak,abs);squares+=v*v;n++;if(abs>=32760)clips++;sub+=v*v;if(++count===320){windows.push(Math.sqrt(sub/count));sub=0;count=0}}
 if(count)windows.push(Math.sqrt(sub/count));const sorted=[...windows].sort((a,b)=>a-b),noise=sorted[Math.floor((sorted.length-1)*.2)]??0;
 const voiced=windows.filter(x=>x>=Math.max(100,noise*3)),activeRms=voiced.length?Math.sqrt(voiced.reduce((s,x)=>s+x*x,0)/voiced.length):0;
 const db=x=>x>0?Math.round(20*Math.log10(x/32768)*10)/10:null;
 return {samples:n,peak,rms:Math.round(Math.sqrt(squares/Math.max(1,n))),noiseRms:Math.round(noise),activeRms:Math.round(activeRms),activeDbfs:db(activeRms),noiseDbfs:db(noise),activeMs:voiced.length*20,clippedSamples:clips}
}
export function createSoloUplinkDiagnostic({leaseFile,receiptFile,recognize,clock=Date.now}){
 let current=null,done=new Set(),lastRead=0,cached=null,closed=false;
 const read=()=>{try{const x=JSON.parse(readFileSync(leaseFile,'utf8'));return valid(x,clock())?x:null}catch{return null}};
 const receipt=x=>{const tmp=receiptFile+'.tmp';try{writeFileSync(tmp,JSON.stringify({at:clock(),...x}));renameSync(tmp,receiptFile)}catch{try{unlinkSync(tmp)}catch{}}};
 const clearLease=x=>{try{if(read()?.nonce===x.nonce)unlinkSync(leaseFile)}catch{}};
 async function finish(reason){
  const c=current;if(!c)return;current=null;done.add(c.lease.nonce);if(done.size>8)done.delete(done.values().next().value);
  const pcm=Buffer.concat(c.chunks);for(const x of c.chunks)x.fill(0);c.chunks=[];
  const summary={nonce:c.lease.nonce,state:'finished',reason,frames:c.frames,gaps:c.gaps,quality:'jarvis-pink',...metrics(pcm),gainMean:c.frames?Math.round(c.gainSum/c.frames*100)/100:null};
  try{
   if(pcm.length>=6400&&pcm.length<=MAX_BYTES&&typeof recognize==='function'){
    const active=()=>!closed&&read()?.nonce===c.lease.nonce&&clock()<=c.lease.endAt+30000;
    if(active()){
     const text=await recognize(pcm,{active});
     const a=words(text),b=words(EXPECTED);
     let matched=0;for(let i=0;i<Math.min(a.length,b.length);i++)if(a[i]===b[i])matched++;
     summary.transcription={exact:matched===b.length&&a.length===b.length,matchedWords:matched,expectedWords:b.length};
     if(summary.transcription.exact)summary.transcription.phrase=EXPECTED
    }else summary.transcription={unavailable:true};
   }else summary.transcription={unavailable:true};
  }catch{summary.transcription={unavailable:true}}finally{pcm.fill(0);receipt(summary);clearLease(c.lease)}
 }
 function offer(admission,f){
  const now=clock();if(closed||admission?.policy!=='all-known'||f?.meta?.micInput!=='jarvis-pink'||!['complete','rain-only'].includes(f.meta.coverage)||!(f.pcm instanceof Uint8Array)||f.pcm.byteLength!==FRAME_BYTES)return;
  if(now-lastRead>=100||cached&&!same(cached,admission)){lastRead=now;cached=read()}
  const l=cached;if(!l||done.has(l.nonce)||!same(l,admission)||now<l.startAt||now>l.endAt)return;
  if(!Number.isFinite(f.meta.frameEndMs)||f.meta.frameEndMs-FRAME_MS<l.startAt||f.meta.frameEndMs>l.endAt)return;
  if(current&&current.lease.nonce!==l.nonce)return;
  if(!current){current={lease:l,chunks:[],frames:0,gaps:0,last:null,gainSum:0};receipt({nonce:l.nonce,state:'capturing'})}
  const c=current;if(c.frames*FRAME_BYTES+FRAME_BYTES>MAX_BYTES)return;
  if(c.last!==null&&f.meta.frameStart!==c.last+1280)c.gaps++;
  c.last=f.meta.frameStart;c.frames++;c.gainSum+=Number.isFinite(f.meta.gain)?f.meta.gain:1;c.chunks.push(Buffer.from(f.pcm))
 }
 function tick(){if(current&&read()?.nonce!==current.lease.nonce){for(const x of current.chunks)x.fill(0);current=null;cached=null;return}if(current&&clock()>=current.lease.endAt)void finish('window-ended')}
 return {offer,tick,end(){if(current)void finish('call-ended')},close(){closed=true;if(current){for(const x of current.chunks)x.fill(0);current=null}}}
}
