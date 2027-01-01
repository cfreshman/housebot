class Capture extends AudioWorkletProcessor {
 constructor(){
  super();this.data=new Float32Array(960*2);this.pos=0;this.first=null;this.next=null;this.pending=new Set();this.failed=false;this.finished=false
  this.port.onmessage=({data:m})=>{
   if(m?.type==='ack')this.pending.delete(m.firstFrame)
   if(m?.type==='flush'&&!this.finished){this.emit();this.finished=true;this.port.postMessage({type:'flushed'})}
  }
 }
 emit(){
  if(!this.pos||this.failed)return
  if(this.pending.size>=25){this.failed=true;this.port.postMessage({type:'overflow',firstFrame:this.first,reason:'worklet-outstanding-limit'});return}
  this.pending.add(this.first)
  const samples=this.pos===960?this.data.buffer:this.data.slice(0,this.pos*2).buffer
  this.port.postMessage({type:'pcm',firstFrame:this.first,samples},[samples]);this.data=new Float32Array(960*2);this.pos=0;this.first=null
 }
 process(inputs,outputs){
  for(const bus of outputs)for(const channel of bus)channel.fill(0)
  if(this.failed||this.finished)return true
  const channel=inputs[0]||[],left=channel[0],right=channel[1]||left
  if(!left){this.emit();this.next=null;return true}
  if(this.next!==null&&currentFrame!==this.next)this.emit()
  this.next=currentFrame+left.length
  for(let i=0;i<left.length&&!this.failed;i++){
   if(this.first===null)this.first=currentFrame+i
   this.data[this.pos*2]=left[i];this.data[this.pos*2+1]=right[i];this.pos++
   if(this.pos===960)this.emit()
  }
  return true
 }
}
registerProcessor('housebot-kiosk-capture',Capture)
