import {SpeakerOutputGain} from './speaker-output-gain.mjs';
// Counterfactual decomposition after the exact one-pass output gain and
// nonlinear limiter. The true render waveform is unchanged from existing gain.
export class SelectiveOutputGain extends SpeakerOutputGain {
 applyPair(samples,withoutCall){
  if(samples.length!==withoutCall.length||samples.length%2)throw Error('same stereo lattice required');
  const target=this.targetMuted?0:10**(this.targetDb/20);
  if(target===1&&this.current===1)return {output:samples,counterfactual:withoutCall};
  const output=new Float32Array(samples.length),counterfactual=new Float32Array(samples.length),alpha=1-Math.exp(-1/4800);let gain=this.current;
  const limit=x=>Math.abs(x)>.95?Math.sign(x)*(.95+.05*Math.tanh((Math.abs(x)-.95)/.05)):x;
  for(let i=0;i<samples.length;i+=2){
   gain+=(target-gain)*alpha;if(Math.abs(target-gain)<1e-7)gain=target;
   for(let ch=0;ch<2;ch++){const j=i+ch,input=samples[j],raw=input*gain;this.maxInputPeak=Math.max(this.maxInputPeak,Math.abs(input));if(Math.abs(raw)>.95)this.peakLimited++;output[j]=limit(raw);counterfactual[j]=limit(withoutCall[j]*gain);this.maxOutputPeak=Math.max(this.maxOutputPeak,Math.abs(output[j]));}
  }
  this.current=gain;return {output,counterfactual};
 }
}
export function selectiveIntercomRender({frame,deviceId,callSession,accepted,include,gain}){
 if(!frame?.stems||typeof deviceId!=='string'||typeof include!=='function')throw Error('exact routed stems required');
 const total=new Float32Array(frame.samples.length),other=new Float32Array(total.length);let found=false;
 for(const stem of frame.stems){if(!include(stem,deviceId))continue;if(stem.pcm.length!==total.length)throw Error('stem lattice changed');
  const call=accepted===true&&typeof callSession==='string'&&stem.sourceClass==='intercom'&&stem.callSession===callSession;
  if(call)found=true;
  for(let i=0;i<total.length;i++){total[i]+=stem.pcm[i];if(!call)other[i]+=stem.pcm[i]}
 }
 for(let i=0;i<total.length;i++){total[i]=Math.max(-1,Math.min(1,total[i]));other[i]=Math.max(-1,Math.min(1,other[i]))}
 const {output,counterfactual}=gain?gain.applyPair(total,other):{output:total,counterfactual:other};
 const callReference=found?Float32Array.from(output,(v,i)=>v-counterfactual[i]):null;
 // This is a scheduled digital reference, not an acoustic receipt. Exact output
 // clock + current room microphone acoustic phase is needed for subtraction.
 return {output,callReference,counterfactual,sourceClass:found?'intercom':null,callSession:found?callSession:null,deviceId,physicalVerified:false,referenceRole:'postgain-counterfactual-call-contribution'};
}
