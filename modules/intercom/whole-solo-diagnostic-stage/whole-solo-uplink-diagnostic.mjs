/** User-authorized whole SOLO test call, existing accepted post-gain uplink.
 * No microphone, archive, raw files, other calls, or new recognition engine.
 * Exact pending call ID is armed before acceptance; first forwarded sample
 * binds the accepted session/epoch. Bounded rolling decoder batches.
 */
import {readFileSync,writeFileSync,renameSync,unlinkSync,mkdirSync,openSync,writeSync,closeSync} from 'node:fs';
import {join,dirname} from 'node:path';
const FRAME_BYTES=2560,BATCH_FRAMES=70,MAX_PENDING=2;
const EXPECTED='the blue notebook is on the kitchen table';
const normalize=s=>String(s??'').toLowerCase().replace(/[^a-z\s]/g,' ').trim().replace(/\s+/g,' ');
function valid(x){return x?.version===2&&/^[a-f0-9-]{36}$/i.test(x.nonce)&&typeof x.callId==='string'&&x.callId.length>0&&x.callId.length<=200&&Number.isFinite(x.armedAt)}
function startRecording(lease,receiptFile){
 if(lease.record!==true)return null;
 const dir=join(dirname(receiptFile),'intercom-solo-review');mkdirSync(dir,{recursive:true});
 const file=join(dir,lease.nonce+'-POST-GAIN.wav'),fd=openSync(file,'wx',0o600);writeSync(fd,Buffer.alloc(44));
 return {file,fd,bytes:0,frames:0,gaps:[],chunks:[],failed:false};
}
function flushRecording(r){if(!r||r.failed||!r.chunks.length)return;try{const pcm=Buffer.concat(r.chunks);writeSync(r.fd,pcm);r.bytes+=pcm.length;pcm.fill(0)}catch{r.failed=true}finally{for(const x of r.chunks)x.fill(0);r.chunks=[]}}
function finishRecording(r){if(!r)return null;flushRecording(r);try{const h=Buffer.alloc(44);h.write('RIFF');h.writeUInt32LE(36+r.bytes,4);h.write('WAVEfmt ',8);h.writeUInt32LE(16,16);h.writeUInt16LE(1,20);h.writeUInt16LE(1,22);h.writeUInt32LE(16000,24);h.writeUInt32LE(32000,28);h.writeUInt16LE(2,32);h.writeUInt16LE(16,34);h.write('data',36);h.writeUInt32LE(r.bytes,40);writeSync(r.fd,h,0,44,0);closeSync(r.fd);writeFileSync(r.file+'.json',JSON.stringify({quality:'exact-forwarded-post-gain-pcm',timeline:'received audio with explicitly marked missing-frame silence; unknown generation gaps are not invented',receivedFrames:r.frames,bytes:r.bytes,gaps:r.gaps,complete:!r.failed}));return {file:r.file,bytes:r.bytes,missingIntervals:r.gaps.length,complete:!r.failed}}catch{try{closeSync(r.fd)}catch{}return {complete:false}}}
class Metrics{
 constructor(){this.samples=0;this.peak=0;this.squares=0;this.clips=0;this.hist=Array.from({length:256},()=>({n:0,sum:0,sq:0}));this.windows=0}
 offer(pcm){let sub=0,count=0;for(let i=0;i<pcm.length;i+=2){const v=pcm.readInt16LE(i),abs=Math.abs(v);this.peak=Math.max(this.peak,abs);this.squares+=v*v;this.samples++;if(abs>=32760)this.clips++;sub+=v*v;if(++count===320){const rms=Math.sqrt(sub/count),k=Math.min(255,Math.max(0,Math.floor(Math.log2(Math.max(1,rms))*16))),h=this.hist[k];h.n++;h.sum+=rms;h.sq+=rms*rms;this.windows++;sub=0;count=0}}}
 result(){let noise=0,seen=0;for(const h of this.hist){seen+=h.n;if(seen>=Math.max(1,Math.ceil(this.windows*.2))&&h.n){noise=h.sum/h.n;break}}
 let n=0,sq=0;const threshold=Math.max(100,noise*3);for(const h of this.hist)if(h.n&&h.sum/h.n>=threshold){n+=h.n;sq+=h.sq}
 const active=n?Math.sqrt(sq/n):0,db=x=>x>0?Math.round(200*Math.log10(x/32768))/10:null;
 return {samples:this.samples,peak:this.peak,rms:Math.round(Math.sqrt(this.squares/Math.max(1,this.samples))),noiseRms:Math.round(noise),activeRms:Math.round(active),activeDbfs:db(active),noiseDbfs:db(noise),activeMs:n*20,clippedSamples:this.clips}
 }
}
export function createWholeSoloUplinkDiagnostic({leaseFile,receiptFile,recognize,clock=Date.now}){
 let current=null,cached=null,lastRead=0,closed=false,done=new Set();
 const read=()=>{try{const x=JSON.parse(readFileSync(leaseFile,'utf8'));return valid(x)?x:null}catch{return null}};
 const receipt=x=>{const tmp=receiptFile+'.tmp';try{writeFileSync(tmp,JSON.stringify({at:clock(),...x}));renameSync(tmp,receiptFile)}catch{try{unlinkSync(tmp)}catch{}}};
 const clearLease=x=>{try{if(read()?.nonce===x.nonce)unlinkSync(leaseFile)}catch{}};
 const authorized=c=>!closed&&read()?.nonce===c.lease.nonce;
 function clearBuffers(c){if(c.recording){finishRecording(c.recording);c.recording=null}for(const x of c.chunks)x.fill(0);c.chunks=[];for(const x of c.pending)x.pcm.fill(0);c.pending=[]}
 function queue(c){
  if(!c.chunks.length)return;const pcm=Buffer.concat(c.chunks);for(const x of c.chunks)x.fill(0);c.chunks=[];
  const frames=pcm.length/FRAME_BYTES;
  if(pcm.length<6400||!recognize||c.pending.length>=MAX_PENDING){c.skippedFrames+=frames;pcm.fill(0);return}
  c.pending.push({pcm,frames});void drain(c)
 }
 async function drain(c){
  if(c.busy)return;c.busy=true;
  try{while(c.pending.length){
   const x=c.pending.shift();
   try{
    if(!authorized(c)){c.skippedFrames+=x.frames;continue}
    c.submittedFrames+=x.frames;
    const text=await recognize(x.pcm,{active:()=>authorized(c)});
    c.decodedFrames+=x.frames;
    if(typeof text==='string'&&text.trim()){c.transcript.push(text.trim().slice(0,600))}
   }catch{c.decoderUnavailableBatches++;c.unavailableFrames+=x.frames}
   finally{x.pcm.fill(0)}
  }}finally{c.busy=false;if(c.ended)finalize(c)}
 }
 function finalize(c){
  if(!c.ended||c.busy||c.pending.length||c.chunks.length||c.finalized)return;c.finalized=true;
  current=null;done.add(c.lease.nonce);if(done.size>8)done.delete(done.values().next().value);
  if(!authorized(c)){clearBuffers(c);return}
  const text=c.transcript.join(' ').trim();c.transcript=[];
  receipt({nonce:c.lease.nonce,state:'finished',reason:'call-ended',frames:c.frames,gaps:c.gaps,missingFrames:c.missingFrames,generationChanges:c.generationChanges,quality:'jarvis-pink',...c.metrics.result(),gainMean:c.frames?Math.round(c.gainSum/c.frames*100)/100:null,transcription:{submittedFrames:c.submittedFrames,decodedFrames:c.decodedFrames,skippedFrames:c.skippedFrames,unavailableFrames:c.unavailableFrames,unavailableBatches:c.decoderUnavailableBatches,expectedPhraseMatched:normalize(text).includes(EXPECTED),testSpeech:text},recording:c.recordingResult});
  clearLease(c.lease)
 }
 function offer(admission,f){
  if(closed||admission?.policy!=='all-known'||f?.meta?.micInput!=='jarvis-pink'||!['complete','rain-only'].includes(f.meta.coverage)||!(f.pcm instanceof Uint8Array)||f.pcm.byteLength!==FRAME_BYTES)return;
  const now=clock();if(now-lastRead>=100||cached&&cached.callId!==admission.callId){lastRead=now;cached=read()}
  const l=cached;if(!l||done.has(l.nonce)||l.callId!==admission.callId||now<l.armedAt)return;
  if(!current){current={recording:null,lease:l,startedAt:now,sessionId:admission.sessionId,epoch:admission.epoch,metrics:new Metrics(),chunks:[],pending:[],transcript:[],busy:false,ended:false,finalized:false,last:null,generation:null,frames:0,gaps:0,missingFrames:0,generationChanges:0,gainSum:0,submittedFrames:0,decodedFrames:0,skippedFrames:0,unavailableFrames:0,decoderUnavailableBatches:0};try{current.recording=startRecording(l,receiptFile)}catch{}receipt({nonce:l.nonce,state:'capturing'})}
  const c=current;if(c.ended||c.lease.nonce!==l.nonce||c.sessionId!==admission.sessionId||c.epoch!==admission.epoch)return;
  const gen=f.meta.micGeneration;const r=c.recording;if(r&&!r.failed){if(c.generation!==null&&gen!==c.generation)r.gaps.push({atFrame:r.frames,reason:'generation-change',missingFrames:null});else if(c.last!==null&&f.meta.frameStart!==c.last+1280){const missed=(f.meta.frameStart-c.last)/1280-1;r.gaps.push({atFrame:r.frames,reason:'missing-forwarded-frames',missingFrames:Number.isInteger(missed)&&missed>0?missed:null});if(Number.isInteger(missed)&&missed>0){flushRecording(r);try{const zero=Buffer.alloc(FRAME_BYTES);for(let j=0;j<missed;j++){writeSync(r.fd,zero);r.bytes+=zero.length}}catch{r.failed=true}}}r.chunks.push(Buffer.from(f.pcm));r.frames++;if(r.chunks.length>=25)flushRecording(r)}
  if(c.generation!==null&&gen!==c.generation)c.generationChanges++;
  else if(c.last!==null&&f.meta.frameStart!==c.last+1280){c.gaps++;const missed=(f.meta.frameStart-c.last)/1280-1;if(Number.isInteger(missed)&&missed>0)c.missingFrames+=missed}
  c.generation=gen;c.last=f.meta.frameStart;c.frames++;c.gainSum+=Number.isFinite(f.meta.gain)?f.meta.gain:1;
  const pcm=Buffer.from(f.pcm);c.metrics.offer(pcm);c.chunks.push(pcm);
  if(c.chunks.length>=BATCH_FRAMES)queue(c)
 }
 function end(){const c=current;if(!c||c.ended)return;c.ended=true;c.recordingResult=finishRecording(c.recording);c.recording=null;queue(c);finalize(c)}
 function observe(rows,requestedAt=clock()){
  if(!Array.isArray(rows)||!Number.isFinite(requestedAt))return;
  if(current&&requestedAt>=current.startedAt){
   const row=rows.find(r=>r?.id===current.lease.callId&&r.state==="accepted"&&r.sessionId===current.sessionId&&r.epoch===current.epoch);
   if(!row)end();
  }else if(!current){
   const l=read();if(l&&requestedAt>=l.armedAt&&!rows.some(r=>r?.id===l.callId&&["requested","accepted"].includes(r.state))){receipt({nonce:l.nonce,state:"not-accepted"});clearLease(l)}
  }
 }
 function tick(){if(current&&!authorized(current)){const c=current;c.ended=true;clearBuffers(c);current=null;cached=null;return}if(current&&!current.ended)receipt({nonce:current.lease.nonce,state:'capturing',frames:current.frames,decodedFrames:current.decodedFrames,skippedFrames:current.skippedFrames})}
 return {offer,end,observe,tick,close(){closed=true;if(current){clearBuffers(current);current=null}}}
}
