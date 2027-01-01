/** A dedicated postgain intercom-only graph. References represent digital samples
 * before hardware volume/mixing; never claim the actual acoustic output. */
class IntercomStem extends AudioWorkletProcessor {
 constructor(options){super();this.batch=1024;this.recordingOnly=options?.processorOptions?.recordingOnly===true;this.n=0;this.sequence=0;this.rate=sampleRate;this.pcm=new Float32Array(this.batch*2);this.start=0;this.enabled=true;this.port.onmessage=e=>{if(e.data?.type==='stop'){
    this.enabled=false;this.n=0;
   }else if(e.data?.type==='finish-recording'&&this.recordingOnly&&this.enabled){
    this.enabled=false;
    if(this.n)this.emit();
    this.port.postMessage({type:'recording-finished',nextSequence:this.sequence});
   }}}
 emit(){
  const frames=this.n,pcm=frames===this.batch?this.pcm:this.pcm.slice(0,frames*2);
  this.port.postMessage({startFrame:this.start,sequence:this.sequence++,frames,rate:this.rate,channels:2,pcm:pcm.buffer},[pcm.buffer]);
  this.pcm=new Float32Array(this.batch*2);this.n=0;
 }
 process(inputs,outputs){const chans=inputs[0]??[],out=outputs[0]??[];if(!out.length)return true;
  const n=out[0].length;
  for(let i=0;i<n;i++){
   let a=this.enabled?(chans[0]?.[i]??0):0,b=this.enabled?(chans[1]?.[i]??a):0;
   a=Math.max(-1,Math.min(1,a));b=Math.max(-1,Math.min(1,b));
   out[0][i]=a;if(out[1])out[1][i]=b;
   if(this.enabled){
    if(this.n===0)this.start=currentFrame+i;
    this.pcm[this.n*2]=a;this.pcm[this.n*2+1]=b;
    if(++this.n===this.batch)this.emit();
   }
  }return true
 }
}
registerProcessor('hb-intercom-stem',IntercomStem);
