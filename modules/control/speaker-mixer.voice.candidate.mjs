const RATE=48000, BLOCK=480, BLOCK_MS=10;
// All endpoints receive one identical group mix per 10ms, placed on a hub monotonic time grid.
// Native agents must map their capture sample clocks to hub time before ingress.
import {ProgramDuckingEnvelope} from "../messages/housebot-duck.mjs";
export class SpeakerMixer {
 constructor({startMs,bufferMs=350,maxBufferMs=1500,preserveOrdered=false,rebufferLeadMs=0,duckActive=()=>false}={}){
   if(!Number.isFinite(startMs))throw Error('missing hub timeline');
   this.startMs=startMs;this.bufferMs=bufferMs;this.maxBufferMs=maxBufferMs;
   this.duckActive=duckActive;this.duck=new ProgramDuckingEnvelope();this.pending=new Map();this.sourceEnds=new Map();this.preserveOrdered=preserveOrdered;this.rebufferLeadMs=rebufferLeadMs;this.sourceShiftFrames=0;this.commonShiftMs=0;this.next=0;this.accepted=0;this.dropped=0;
 }
 index(hubMs){return Math.round((hubMs-this.startMs)*RATE/1000)}
 push({kind,sourceId,streamId,epoch,sequence,captureTimeMs,samples,rate,sourceClass="program",routeKey=streamId},nowMs){
   if(!['program','voice'].includes(sourceClass)||kind!=='local-origin'||typeof sourceId!=='string'||!sourceId||typeof streamId!=='string'||!streamId||!Number.isSafeInteger(sequence)||sequence<0||!Number.isSafeInteger(epoch)||!(samples instanceof Float32Array)||samples.length<2||samples.length%2||samples.length>48000||!Number.isFinite(rate)||rate<8000||rate>192000||!Number.isFinite(captureTimeMs))throw Error('invalid source block');
   if(!samples.every(Number.isFinite))throw Error('nonfinite source PCM');
   // Rate here is the actual source sample rate in hub-clock seconds, including measured drift.
   let start=this.index(captureTimeMs+this.bufferMs);
   const frames=samples.length/2,n=Math.max(1,Math.round(frames*RATE/rate));
   const sourceKey=JSON.stringify([sourceId,streamId,epoch]);
   if(this.preserveOrdered){const prior=this.sourceEnds.get(sourceKey);if(prior&&sequence<=prior.sequence)return true;const ideal=start;start=Math.max(start,this.next*BLOCK,prior?.end??0);this.sourceShiftFrames=Math.max(this.sourceShiftFrames,start-ideal);}
   const first=Math.max(start,this.next*BLOCK),last=start+n,limit=this.index(nowMs+this.maxBufferMs);
   if(first>=last||last>limit){this.dropped++;return false;}
   if(this.preserveOrdered)this.sourceEnds.set(sourceKey,{sequence,end:last});
   for(let i=first;i<last;i++){
      const block=Math.floor(i/BLOCK),offset=(i%BLOCK)*2;
      let state=this.pending.get(block);
      if(!state){state=new Map();this.pending.set(block,state)}
      // Retried or duplicated source blocks replace their same contribution rather than doubling it.
      let track=state.get(sourceKey);
      if(!track){track={sourceClass,routeKey,sourceId,pcm:new Float32Array(BLOCK*2),seq:new Float64Array(BLOCK).fill(-1)};state.set(sourceKey,track)}
      const q=(i-start)*rate/RATE,k=Math.min(frames-1,Math.floor(q)),f=q-k,k1=Math.min(frames-1,k+1);
      if(sequence<track.seq[offset/2])continue;track.seq[offset/2]=sequence;track.pcm[offset]=samples[2*k]*(1-f)+samples[2*k1]*f;
      track.pcm[offset+1]=samples[2*k+1]*(1-f)+samples[2*k1+1]*f;
   }
   this.accepted++;return true
 }
 take(nowMs){
   let groupTimeMs=this.startMs+this.next*BLOCK_MS;
   if(nowMs>groupTimeMs){if(!this.preserveOrdered)throw Error('renderer skipped schedule: reset epoch');const shift=nowMs+this.rebufferLeadMs-groupTimeMs;this.startMs+=shift;this.commonShiftMs+=shift;groupTimeMs+=shift;}
   if(groupTimeMs-nowMs>this.maxBufferMs)return null;
   const output=new Float32Array(BLOCK*2),state=this.pending.get(this.next);
   this.duck.set(this.duckActive());const envelope=new Float32Array(BLOCK);for(let i=0;i<BLOCK;i++)envelope[i]=this.duck.sample();const stems=[];
   if(state)for(const track of state.values()){const pcm=new Float32Array(track.pcm);if(track.sourceClass==='program')for(let i=0;i<BLOCK;i++){pcm[i*2]*=envelope[i];pcm[i*2+1]*=envelope[i]}
    stems.push({sourceId:track.sourceId,routeKey:track.routeKey,sourceClass:track.sourceClass,pcm});for(let i=0;i<output.length;i++)output[i]+=pcm[i];}
   let clippedSamples=0;
   for(let i=0;i<output.length;i++)if(Math.abs(output[i])>1){output[i]=Math.sign(output[i]);clippedSamples++}
   this.pending.delete(this.next++);
   return {kind:'render-only',groupTimeMs,rate:RATE,samples:output,stems,clippedSamples};
 }
}

