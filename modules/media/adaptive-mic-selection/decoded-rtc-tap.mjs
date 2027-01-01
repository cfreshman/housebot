// Reuse existing sensor PCM tap worklet (fast=true). Input is the already
// decoded RTC MediaStreamTrack, not a device, and all output is zero.
export async function openDecodedRtcTap({track,onBlock,workletUrl,AudioContextImpl=globalThis.AudioContext,AudioWorkletNodeImpl=globalThis.AudioWorkletNode,MediaStreamImpl=globalThis.MediaStream,mono=()=>performance.now()}){
 if(track?.kind!=='audio'||track.readyState!=='live'||typeof onBlock!=='function')throw Error('actual decoded track required');
 const ctx=new AudioContextImpl({sampleRate:48000});let source,worklet,mute,closed=false,seq=0,generation=0,first=null,next=null;
 const close=async()=>{if(closed)return;closed=true;try{source?.disconnect();worklet?.disconnect();mute?.disconnect()}catch{}try{await ctx.close()}catch{}};
 try{await ctx.resume();await ctx.audioWorklet.addModule(workletUrl);if(ctx.state!=='running')throw Error('decoded context suspended');source=ctx.createMediaStreamSource(new MediaStreamImpl([track]));worklet=new AudioWorkletNodeImpl(ctx,'housebot-pcm-tap',{numberOfInputs:1,numberOfOutputs:1,channelCountMode:'max',outputChannelCount:[1],processorOptions:{fast:true}});mute=ctx.createGain();mute.gain.value=0;source.connect(worklet);worklet.connect(mute).connect(ctx.destination);
 worklet.port.onmessage=e=>{if(closed)return;const x=e.data;if(!Number.isSafeInteger(x.sampleTime)||!Number.isSafeInteger(x.sampleCount)||x.sampleCount<1||x.sampleCount>Math.ceil(x.sampleRate*.035)||!(x.pcm instanceof ArrayBuffer)||x.pcm.byteLength!==x.sampleCount*x.channels*4)return;
  if(first===null||next!==null&&x.sampleTime!==next){generation++;first=x.sampleTime;seq=0}
  next=x.sampleTime+x.sampleCount;onBlock({receiverGeneration:generation,sequence:seq++,sampleTime:x.sampleTime-first,sampleCount:x.sampleCount,sampleRate:x.sampleRate,channels:x.channels,format:'f32le',decodedMonotonicMs:mono(),pcm:new Uint8Array(x.pcm)});
 };
 return {close};
 }catch(e){await close();throw e}
}

