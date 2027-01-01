// Separate opt-in Web Audio tap. No routing to a physical speaker.
class HousebotPcmTap extends AudioWorkletProcessor {
 constructor(options){super();this.buffers=[];this.frames=0;this.first=0;this.channels=0;this.limit=Math.round(sampleRate*(options?.processorOptions?.fast===true ? .02 : .1))}
 process(inputs,outputs){for(const bus of outputs)for(const c of bus)c.fill(0);const input=inputs[0];if(!input?.length)return true;const n=input[0].length;if(!n)return true;
  if(this.frames&&(this.channels!==input.length||currentFrame!==this.first+this.frames))this.flush();if(!this.frames){this.first=currentFrame;this.channels=input.length}
  const b=new Float32Array(n*input.length);for(let i=0;i<n;i++)for(let c=0;c<input.length;c++)b[i*input.length+c]=input[c][i];this.buffers.push(b);this.frames+=n;if(this.frames>=this.limit)this.flush();return true;
 }
 flush(){if(!this.frames)return;const pcm=new Float32Array(this.frames*this.channels);let offset=0;for(const b of this.buffers){pcm.set(b,offset);offset+=b.length}this.port.postMessage({sampleRate,channels:this.channels,sampleTime:this.first,sampleCount:this.frames,pcm:pcm.buffer},[pcm.buffer]);this.frames=0;this.buffers=[]}
}
registerProcessor('housebot-owner-mic-pcm-tap',HousebotPcmTap);

