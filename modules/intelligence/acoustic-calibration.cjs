'use strict';
// Artifact-only adapter. Its reader is supplied by the privileged sensory workspace;
// no caller filesystem paths, network, device controls, or capture commands.
const {createHash}=require('node:crypto');
const {chirp,analyze}=require('./acoustic-ranging.cjs');
const digest=b=>createHash('sha256').update(b).digest('hex');
const id=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const source=x=>typeof x==='string'&&x.length>0&&x.length<=160;
const fail=m=>Object.assign(Error(m),{code:'ACOUSTIC_CALIBRATION_INPUT'});
const finite=x=>typeof x==='number'&&Number.isFinite(x);
const epoch=x=>typeof x==='string'&&x.length>0&&x.length<=256;
function f32Bytes(x){const b=Buffer.alloc(x.length*4);for(let i=0;i<x.length;i++)b.writeFloatLE(x[i],i*4);return b}
function planCalibration({speakerId,outputSampleRateHz,microphones,stimulus={}}){
 if(!source(speakerId)||!Number.isInteger(outputSampleRateHz)||!Array.isArray(microphones)||!microphones.length||microphones.length>16)throw fail('Select one identified output and 1..16 identified microphone capabilities.');
 const refs=microphones.map(m=>{
  if(!source(m.sourceId)||!Number.isInteger(m.sampleRateHz)||m.sampleRateHz<8000||m.sampleRateHz>192000||!Number.isInteger(m.channel)||m.channel<0||m.channel>31)throw fail('Require native microphone sample rate and explicit zero-based channel.');
  return {sourceId:m.sourceId,sampleRateHz:m.sampleRateHz,channel:m.channel};
 });
 if(new Set(refs.map(m=>m.sourceId+':'+m.channel)).size!==refs.length)throw fail('Duplicate microphone/channel.');
 const commonRate=Math.min(outputSampleRateHz,...refs.map(m=>m.sampleRateHz));
 const options={sampleRateHz:outputSampleRateHz,durationMs:stimulus.durationMs??45,startHz:stimulus.startHz??900,endHz:stimulus.endHz??Math.min(6500,Math.floor(commonRate*.4)),amplitude:stimulus.amplitude??.25,reverse:stimulus.reverse??false};
 if(options.endHz>=commonRate*.45)throw fail('Use a chirp within all selected native sample rates.');
 const ref=chirp(options),payload=f32Bytes(ref.samples),sha256=digest(payload);
 // The sensory workspace stores opaque IDs; IDs are not presumed equal to PCM SHA.
 return {status:'plan-only-no-output',speakerId,microphones:refs,stimulusArtifact:{kind:'acoustic-reference',metadata:{sourceId:speakerId,sha256,sampleRate:ref.sampleRateHz,channels:1,sampleCount:ref.samples.length,sampleFormat:'f32le',layout:'planar',startHz:ref.startHz,endHz:ref.endHz,bandwidthHz:ref.bandwidthHz,durationMs:ref.durationMs,amplitude:ref.amplitude,reverse:ref.reverse},payload},
 requestTemplate:{version:'acoustic-calibration-v1',speakerId,microphones:refs,chirpArtifactId:null},note:'Plan and artifact bytes only; no speaker or microphone action.'};
}
function decodePCM(a,channel){
 const m=a.metadata||{},r=m.sampleRate,n=m.sampleCount,c=m.channels,fmt=m.sampleFormat,layout=m.layout;
 if(!Number.isInteger(r)||r<8000||r>192000||!Number.isInteger(n)||n<=0||n>8*r||!Number.isInteger(c)||c<1||c>32||channel<0||channel>=c||!['f32le','s16le'].includes(fmt)||!['planar','interleaved'].includes(layout))throw fail('Unsupported or unbounded PCM artifact metadata.');
 const b=Buffer.isBuffer(a.payload)?a.payload:Buffer.from(a.payload||[]),size=fmt==='f32le'?4:2;
 if(b.length!==n*c*size||!id(m.sha256)||digest(b)!==m.sha256)throw fail('PCM payload integrity or length mismatch.');
 const x=new Float32Array(n);
 for(let i=0;i<n;i++){
  const j=(layout==='planar'?channel*n+i:i*c+channel)*size;
  const v=fmt==='f32le'?b.readFloatLE(j):b.readInt16LE(j)/32768;
  if(!finite(v)||Math.abs(v)>1.001)throw fail('PCM is not finite normalized audio.');x[i]=v;
 }
 return {samples:x,rate:r};
}
// Windowed-sinc resampling of the exact stored output waveform. No interpolation
// can recover energy beyond the microphone Nyquist limit: plan uses common band.
function resample(x,from,to){
 if(from===to)return x;
 const ratio=to/from,cutoff=.45*Math.min(1,ratio),half=32,out=new Float32Array(Math.round(x.length*ratio));
 const sinc=v=>Math.abs(v)<1e-12?1:Math.sin(Math.PI*v)/(Math.PI*v);
 for(let i=0;i<out.length;i++){
  const pos=i/ratio,j0=Math.floor(pos);let sum=0,weight=0;
  for(let j=j0-half+1;j<=j0+half;j++){
   const d=pos-j;if(Math.abs(d)>=half)continue;
   const w=(.5+.5*Math.cos(Math.PI*d/half))*2*cutoff*sinc(2*cutoff*d);
   weight+=w;if(j>=0&&j<x.length)sum+=x[j]*w;
  }
  out[i]=Math.max(-1,Math.min(1,sum/(weight||1)));
 }
 return out;
}
async function analysis({calibrationRequestId,playbackReceiptId,captures},{readArtifact,authorizedSpeakerIds,authorizedMicrophoneIds}){
 if(!id(calibrationRequestId)||!id(playbackReceiptId)||!Array.isArray(captures)||!captures.length||captures.length>16||typeof readArtifact!=='function'||!Array.isArray(authorizedSpeakerIds)||!Array.isArray(authorizedMicrophoneIds))throw fail('Require request and playback receipt IDs, bounded capture references and an authorized artifact resolver.');
 async function get(artifactId,kind,expectedSource){
  if(!id(artifactId))throw fail('Use opaque artifact IDs only.');
  const a=await readArtifact({artifactId,kind,sourceId:expectedSource,calibrationRequestId});
  if(!a||a.artifactId!==artifactId||a.kind!==kind||!a.metadata||expectedSource&&a.metadata.sourceId!==expectedSource)
   throw fail('Artifact missing or mismatched source/kind.');
  return a;
 }
 const req=(await get(calibrationRequestId,'acoustic-calibration-request')).metadata;
 if(req.version!=='acoustic-calibration-v1'||!source(req.speakerId)||!authorizedSpeakerIds.includes(req.speakerId)||!Array.isArray(req.microphones)||!req.microphones.length||req.microphones.length>16||!id(req.chirpArtifactId))throw fail('Calibration request is invalid or output is outside the authorized capabilities.');
 for(const m of req.microphones)if(!authorizedMicrophoneIds.includes(m.sourceId)||!Number.isInteger(m.channel)||m.channel<0||m.channel>31)throw fail('A microphone in the request is no longer authorized.');
 const playback=(await get(playbackReceiptId,'acoustic-playback-receipt',req.speakerId)).metadata;
 if(playback.calibrationRequestId!==calibrationRequestId||playback.chirpArtifactId!==req.chirpArtifactId||!epoch(playback.transportEpoch)||!['submitted','renderer-complete'].includes(playback.status))throw fail('Playback receipt is not a successful recorded submission for this exact calibration.');
 const ref=await get(req.chirpArtifactId,'acoustic-reference',req.speakerId),r=decodePCM(ref,0),rm=ref.metadata;
 if(rm.channels!==1||!finite(rm.startHz)||!finite(rm.endHz)||!finite(rm.bandwidthHz)||rm.endHz<=rm.startHz||rm.endHz>=r.rate*.45||rm.bandwidthHz!==rm.endHz-rm.startHz||!id(playback.referenceSha256)||playback.referenceSha256!==rm.sha256)throw fail('Reference waveform mismatch or invalid band.');
 const results=[],seen=new Set(),aligned=[];let totalCaptureSamples=0;
 for(const c of captures){
  if(!source(c.sourceId)||!authorizedMicrophoneIds.includes(c.sourceId)||!Number.isInteger(c.channel)||!Array.isArray(c.artifactIds)||!c.artifactIds.length||c.artifactIds.length>32||!req.microphones.some(m=>m.sourceId===c.sourceId&&m.channel===c.channel))throw fail('Select recorded, authorized microphone channel(s) from the request.');
  const key=c.sourceId+':'+c.channel;if(seen.has(key))throw fail('Duplicate microphone/channel.');seen.add(key);
  const parts=[],records=[];let rate=null,clock=null,previous=null,total=0;
  for(const artifactId of c.artifactIds){
   const kind=c.kind??'audio-native';if(!['audio-native','audio-pcm'].includes(kind))throw fail('Choose a recorded PCM artifact kind.');
   const a=await get(artifactId,kind,c.sourceId),m=a.metadata,p=decodePCM(a,c.channel),cc=m.captureClock||{};
   if(!epoch(cc.streamEpoch)||!Number.isSafeInteger(cc.sequence)||cc.sequence<0)throw fail('Capture lacks explicit stream epoch and sequence; request precise recorded evidence.');
   if(rate!==null&&(p.rate!==rate||cc.streamEpoch!==clock||cc.sequence!==previous.captureClock.sequence+1||
       !Number.isSafeInteger(cc.sampleTime)||!Number.isSafeInteger(previous.captureClock.sampleTime)||cc.sampleTime!==previous.captureClock.sampleTime+previous.sampleCount))throw fail('Capture chunks are not contiguous in one native sample clock. No replacement or stitching across gaps.');
   if(rm.endHz>=p.rate*.45)throw fail('Reference band exceeds the capture Nyquist safety margin.');
   rate=p.rate;clock=cc.streamEpoch;previous=m;parts.push(p.samples);records.push({artifactId,sourceId:c.sourceId,sequence:cc.sequence,startAt:m.startAt??null,endAt:m.endAt??null,sampleCount:m.sampleCount,sampleTime:cc.sampleTime??null,hostTime:cc.hostTime??null,receivedUtcNs:cc.receivedUtcNs??null});total+=p.samples.length;totalCaptureSamples+=p.samples.length;
   if(total>8*rate||totalCaptureSamples>4_000_000)throw fail('Capture analysis exceeds the bounded PCM window.');
  }
  const x=new Float32Array(total);let pos=0;for(const p of parts){x.set(p,pos);pos+=p.length}
  let timing=null;
  if(c.timingArtifactId!==undefined){
   const t=(await get(c.timingArtifactId,'acoustic-clock-calibration',c.sourceId)).metadata;
   if(t.calibrationRequestId!==calibrationRequestId||t.playbackReceiptId!==playbackReceiptId||t.referenceArtifactId!==req.chirpArtifactId||t.captureStartArtifactId!==records[0].artifactId||t.captureStreamEpoch!==clock||t.transportEpoch!==playback.transportEpoch||t.sampleRate!==rate||t.clockCalibrated!==true)throw fail('Timing calibration is not tied to these exact playback and capture epochs.');
   timing={clockCalibrated:true,clockEpoch:t.clockEpoch,referenceSample:t.referenceSample,clockUncertaintyMs:t.clockUncertaintyMs,playbackLatencyMs:t.playbackLatencyMs,captureLatencyMs:t.captureLatencyMs};
  }
  if(req.microphones.find(m=>m.sourceId===c.sourceId&&m.channel===c.channel).sampleRateHz!==rate)throw fail('Observed sample rate differs from planned microphone capability. Replan with the actual metadata.');
  const rr=resample(r.samples,r.rate,rate),result=analyze({reference:rr,recorded:x,sampleRateHz:rate,referenceBandwidthHz:rm.bandwidthHz,sourceId:req.speakerId,receiverId:c.sourceId,referenceId:req.chirpArtifactId,transportEpoch:playback.transportEpoch,timing});
  results.push({sourceId:c.sourceId,channel:c.channel,streamEpoch:clock,sampleRateHz:rate,referenceResampledFromHz:r.rate,clockBasis:timing?'explicit-calibration-receipt':'capture-local-sample-clock-only',timingArtifactId:c.timingArtifactId??null,captures:records,measurement:result});
  const first=result.peaks[0],latency=timing?.captureLatencyMs;
  if(timing&&first&&epoch(timing.clockEpoch)&&finite(timing.referenceSample)&&finite(timing.clockUncertaintyMs)&&timing.clockUncertaintyMs>=0&&Array.isArray(latency)&&latency.length===2&&latency.every(finite)&&latency[0]>=0&&latency[0]<=latency[1]){
   const offset=(first.sampleIndex-timing.referenceSample)/rate*1000,err=first.uncertaintyMs+timing.clockUncertaintyMs;
   aligned.push({sourceId:c.sourceId,channel:c.channel,clockEpoch:timing.clockEpoch,intervalMs:[offset-latency[1]-err,offset-latency[0]+err]});
  }
 }
 const relativeArrivalDifferences=[];
 for(let a=0;a<aligned.length;a++)for(let b=a+1;b<aligned.length;b++){
  const x=aligned[a],y=aligned[b];if(x.clockEpoch!==y.clockEpoch)continue;
  const dt=[y.intervalMs[0]-x.intervalMs[1],y.intervalMs[1]-x.intervalMs[0]];
  relativeArrivalDifferences.push({from:{sourceId:x.sourceId,channel:x.channel},to:{sourceId:y.sourceId,channel:y.channel},clockEpoch:x.clockEpoch,deltaMs:dt,pathLengthDifferenceMeters:dt.map(ms=>ms*343/1000),note:'Positive means the detected path to receiver B is longer. Shared output latency cancels; independent capture delays and clock uncertainty are bounded. Direct paths and 3-D location remain unverified.'});
 }
 const rawClock=playback.clock;
 const receiptClock=rawClock&&typeof rawClock==='object'?Object.fromEntries(Object.entries(rawClock).filter(([k,v])=>['basis','epoch'].includes(k)?epoch(v):k==='synced'?typeof v==='boolean':['hub','local','slope','uncertaintyMs'].includes(k)&&finite(v))):null;
 return {version:'acoustic-calibration-receipt-v1',status:'analysis-only',calibrationRequestId,playbackReceiptId,speakerId:req.speakerId,chirpArtifactId:req.chirpArtifactId,referenceSha256:rm.sha256,playback:{status:playback.status,transportEpoch:playback.transportEpoch,clock:receiptClock,requestedAt:playback.requestedAt??null,rendererAt:playback.rendererAt??null},results,relativeArrivalDifferences,note:'Existing artifact analysis only. Playback submission does not prove acoustic emission. Independent capture clocks and route delays are not assumed aligned. No absolute geometry or automatic map write.'};
}
function definition(z){
 const aid=z.string().regex(/^[a-f0-9]{64}$/),sid=z.string().min(1).max(160);
 return {name:'sense_acoustic_calibration',description:'Analyze exact, previously captured calibration artifacts. Supply a calibration request, actual output renderer receipt and captured mic artifact IDs. Returns candidate direct/echo path delays, calibrated relative arrivals when available, and uncertainty. No new playback, capture, location assertion or map write. A renderer receipt is not proof of acoustic emission. Do not invent missing artifacts or time calibration.',schema:{calibrationRequestId:aid,playbackReceiptId:aid,captures:z.array(z.object({sourceId:sid,channel:z.number().int().min(0).max(31),artifactIds:z.array(aid).min(1).max(32),kind:z.enum(['audio-native','audio-pcm']).optional(),timingArtifactId:aid.optional()}).strict()).min(1).max(16)}};
}
module.exports={planCalibration,analysis,decodePCM,resample,definition};
