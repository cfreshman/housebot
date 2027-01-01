'use strict';
// Pure offline analysis of a known *original non-musical* stimulus and owner-provided PCM.
// No devices, paths, network, playback, recording, or geometry writes.
const SPEED_OF_SOUND_MPS=343;
const finite=x=>typeof x==='number'&&Number.isFinite(x);
function sampleRate(rate){if(!Number.isInteger(rate)||rate<8000||rate>192000)throw Error('sampleRateHz must be 8000..192000');return rate}
function boundedPCM(data,max,name){
 if(!data||typeof data.length!=='number'||data.length<1||data.length>max)throw Error(name+' length out of bounds');
 for(let i=0;i<data.length;i++)if(!finite(data[i])||Math.abs(data[i])>1.001)throw Error(name+' must be finite normalized mono PCM');
 return data;
}
function chirp({sampleRateHz=16000,durationMs=45,startHz=900,endHz=6500,amplitude=0.5,reverse=false}={}){
 const rate=sampleRate(sampleRateHz);
 if(!finite(durationMs)||durationMs<8||durationMs>250||!finite(startHz)||!finite(endHz)||startHz<150||endHz<=startHz||endHz>=rate*.45||!finite(amplitude)||amplitude<=0||amplitude>1)throw Error('Invalid chirp duration, band, or amplitude for sample rate');
 const n=Math.round(rate*durationMs/1000),duration=n/rate,taper=Math.max(4,Math.round(n*.12)),samples=new Float32Array(n);
 const f0=reverse?endHz:startHz,k=((reverse?startHz:endHz)-f0)/duration;
 for(let i=0;i<n;i++){
  const t=i/rate,w=Math.min(1,i/taper,(n-1-i)/taper),envelope=.5-.5*Math.cos(Math.PI*w);
  samples[i]=amplitude*envelope*Math.sin(2*Math.PI*(f0*t+.5*k*t*t));
 }
 return {sampleRateHz:rate,durationMs:n/rate*1000,startHz,endHz,amplitude,reverse,bandwidthHz:endHz-startHz,samples};
}
function fft(re,im,inverse=false){
 const n=re.length;
 for(let i=1,j=0;i<n;i++){let bit=n>>1;for(;j&bit;bit>>=1)j^=bit;j^=bit;if(i<j){[re[i],re[j]]=[re[j],re[i]];[im[i],im[j]]=[im[j],im[i]]}}
 for(let len=2;len<=n;len<<=1){
  let angle=(inverse?2:-2)*Math.PI/len,wr=Math.cos(angle),wi=Math.sin(angle);
  for(let i=0;i<n;i+=len){let r=1,m=0;for(let j=0;j<len/2;j++){let a=i+j,b=a+len/2,vr=re[b]*r-im[b]*m,vi=re[b]*m+im[b]*r;re[b]=re[a]-vr;im[b]=im[a]-vi;re[a]+=vr;im[a]+=vi;let rn=r*wr-m*wi;m=r*wi+m*wr;r=rn}}
 }
 if(inverse)for(let i=0;i<n;i++){re[i]/=n;im[i]/=n}
}
function median(values){if(!values.length)return 0;values.sort((a,b)=>a-b);return values[Math.floor(values.length/2)]}
const clip=(x,a,b)=>Math.max(a,Math.min(b,x));
function pair(v){return Array.isArray(v)&&v.length===2&&v.every(finite)&&v[0]<=v[1]&&v[0]>=0}
function calibratedRange(peak,rate,timing,speed){
 // referenceSample maps the *application output event* to nominal capture sample clock.
 // Capture timestamp convention: arrival-to-recording delay adds to measured arrival time.
 if(!timing||timing.clockCalibrated!==true||typeof timing.clockEpoch!=='string'||!timing.clockEpoch.length||!finite(timing.referenceSample)||!finite(timing.clockUncertaintyMs)||timing.clockUncertaintyMs<0||!pair(timing.playbackLatencyMs)||!pair(timing.captureLatencyMs))return null;
 const measuredMs=(peak.sampleIndex-timing.referenceSample)/rate*1000,err=peak.uncertaintyMs+timing.clockUncertaintyMs;
 const low=measuredMs-err-timing.playbackLatencyMs[1]-timing.captureLatencyMs[1],high=measuredMs+err-timing.playbackLatencyMs[0]-timing.captureLatencyMs[0];
 if(high<0)return {status:'inconsistent-timing',measuredMs};
 return {status:'possible-path-length-only',rangeMeters:[Math.max(0,low)*speed/1000,high*speed/1000],measuredMs,clockEpoch:timing.clockEpoch,clockUncertaintyMs:timing.clockUncertaintyMs};
}
function analyze({reference,recorded,sampleRateHz,referenceBandwidthHz,temperatureC=20,timing,sourceId,receiverId,referenceId,transportEpoch,maxPeaks=12,minCorrelation=.12,relativeThreshold=.06}){
 const rate=sampleRate(sampleRateHz),r=boundedPCM(reference,Math.ceil(rate*.5),'reference'),x=boundedPCM(recorded,rate*8,'recorded');
 if(x.length<r.length||!finite(referenceBandwidthHz)||referenceBandwidthHz<100||referenceBandwidthHz>rate*.5||!finite(temperatureC)||temperatureC< -20||temperatureC>60||!Number.isInteger(maxPeaks)||maxPeaks<1||maxPeaks>32||!finite(minCorrelation)||minCorrelation<.04||minCorrelation>1||!finite(relativeThreshold)||relativeThreshold<.03||relativeThreshold>.9)throw Error('Invalid analysis parameters');
 const len=x.length-r.length+1,n=2**Math.ceil(Math.log2(x.length+r.length-1));const ar=new Float64Array(n),ai=new Float64Array(n),br=new Float64Array(n),bi=new Float64Array(n);
 let energy=0;for(let i=0;i<r.length;i++){br[i]=r[r.length-1-i];energy+=r[i]*r[i]}if(energy<1e-9)throw Error('Reference is silent');
 for(let i=0;i<x.length;i++)ar[i]=x[i];
 fft(ar,ai);fft(br,bi);
 for(let i=0;i<n;i++){let rr=ar[i]*br[i]-ai[i]*bi[i];ai[i]=ar[i]*bi[i]+ai[i]*br[i];ar[i]=rr}
 fft(ar,ai,true);
 // Projection amplitude is an unnormalized impulse-response estimate; normalized
 // correlation rejects loud unrelated sound. Robust floor avoids all-silence false hits.
 const gain=new Float64Array(len),corr=new Float64Array(len),noiseSample=[];let local=0;
 for(let i=0;i<r.length;i++)local+=x[i]*x[i];
 let strongest=0;
 for(let i=0;i<len;i++){
  let dot=ar[i+r.length-1],g=dot/energy;gain[i]=g;
  corr[i]=local>energy*1e-10?clip(dot/Math.sqrt(energy*local),-1,1):0;
  if(i%Math.max(1,Math.floor(len/20000))===0)noiseSample.push(Math.abs(g));strongest=Math.max(strongest,Math.abs(g));
  if(i<len-1)local=Math.max(0,local-x[i]*x[i]+x[i+r.length]*x[i+r.length]);
 }
 const floor=median(noiseSample),mad=median(noiseSample.map(v=>Math.abs(v-floor))),sigma=1.4826*mad;
 const threshold=Math.max(floor+8*sigma,strongest*relativeThreshold,1e-5);
 let candidates=[];
 for(let i=0;i<len;i++){
  const a=Math.abs(gain[i]);
  if(a<threshold||Math.abs(corr[i])<minCorrelation||(i>0&&Math.abs(gain[i-1])>a)||(i+1<len&&Math.abs(gain[i+1])>=a))continue;
  candidates.push(i);
 }
 // Retain resolvable maxima only. Chirp bandwidth sets nominal range resolution.
 const guard=Math.max(2,Math.ceil(rate*2/referenceBandwidthHz));let selected=[];
 candidates.sort((a,b)=>Math.abs(gain[b])-Math.abs(gain[a]));
 for(const i of candidates){if(selected.every(j=>Math.abs(i-j)>guard))selected.push(i);if(selected.length>=maxPeaks)break}
 selected.sort((a,b)=>a-b);
 const speed=temperatureC===20?SPEED_OF_SOUND_MPS:331.3+.606*temperatureC;let first=null;
 const peaks=selected.map((i,j)=>{
   const a=Math.abs(gain[i]),l=i>0?Math.abs(gain[i-1]):a,h=i+1<len?Math.abs(gain[i+1]):a,den=l-2*a+h;
   const delta=i>0&&i+1<len&&den<0?clip(.5*(l-h)/den,-.5,.5):0;
   const sampleIndex=i+delta,half=a/Math.sqrt(2);let lo=i,hi=i;
   while(lo>0&&Math.abs(gain[lo-1])>=half&&i-lo<guard)lo--;
   while(hi+1<len&&Math.abs(gain[hi+1])>=half&&hi-i<guard)hi++;
   const uncertaintyMs=Math.max(1/rate,1/referenceBandwidthHz,(hi-lo+1)/rate/2)*1000;
   const p={sampleIndex,arrivalOffsetMs:sampleIndex/rate*1000,uncertaintyMs,correlation:corr[i],projectionGain:gain[i],snrEstimateDb:20*Math.log10(a/Math.max(sigma,1e-6)),candidate:j===0?'earliest-detected-arrival':'later-arrival'};
   if(!first)first=p;
   const excess=(sampleIndex-first.sampleIndex)/rate*1000,err=uncertaintyMs+first.uncertaintyMs;
   p.excessDelayMs=excess;p.excessPathMeters=[Math.max(0,excess-err)*speed/1000,(excess+err)*speed/1000];
   return p;
 });
 const calibration=first?calibratedRange(first,rate,timing,speed):null;
 return {
  version:'acoustic-ranging-v1',sourceId:sourceId||null,receiverId:receiverId||null,referenceId:referenceId||null,transportEpoch:transportEpoch||null,sampleRateHz:rate,referenceBandwidthHz,soundSpeedMps:speed,amplitudeThreshold:threshold,robustNoiseGainSigma:sigma,status:peaks.length?'arrivals-detected':'no-reliable-arrival',peaks,
  earliestPath:calibration||{status:'absolute-distance-unavailable'},
  note:'Earliest detected peak is only a direct-path candidate; occlusion, weak paths, sidelobes, clipping or unrelated sounds can mislead. Later arrivals are candidate multipath, not identified surfaces. Excess path length cancels a common capture/playback offset; no absolute position or wall geometry follows from one receiver.'
 };
}
function compareArrivals(previous,current){
 const a=previous?.peaks?.[0],b=current?.peaks?.[0];
 if(!a||!b||!previous.sourceId||previous.sourceId!==current.sourceId||!previous.receiverId||previous.receiverId!==current.receiverId||!previous.referenceId||previous.referenceId!==current.referenceId)
  return {status:'not-comparable'};
 const deltaMs=b.arrivalOffsetMs-a.arrivalOffsetMs,uncertaintyMs=a.uncertaintyMs+b.uncertaintyMs;
 const sameEpoch=!!previous.transportEpoch&&previous.transportEpoch===current.transportEpoch;
 return {status:'arrival-offset-comparison',deltaMs,uncertaintyMs,sameTransportEpoch:sameEpoch,
  note:'Raw offset may reflect changed capture alignment, clock, Bluetooth/HDMI buffering, speaker/microphone motion or a changed direct/reflected arrival. It is not a motion or distance measurement. Compare excess-delay profiles and calibrated repeated measurements.'};
}
module.exports={chirp,analyze,compareArrivals};
