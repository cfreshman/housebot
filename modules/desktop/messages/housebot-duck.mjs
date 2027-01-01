import {readFileSync,writeFileSync,renameSync} from 'node:fs'
import {randomUUID} from 'node:crypto'
const phases=new Set(['conversation-idle','listening','thinking','speaking'])
// Numeric owner-local lease, renewed only while the actual Jarvis conversation
// owns capture/response. Unclean process exit naturally releases via expiry.
export function createDuckingLease({path,active=()=>true,clock=Date.now,write,heartbeatMs=1000,ttlMs=2600}){
 const id=randomUUID();let held=false,timer=null,phase='waiting'
 const persist=write??(value=>{const tmp=path+'.'+id+'.tmp';writeFileSync(tmp,JSON.stringify(value));renameSync(tmp,path)})
 function publish(enabled){
   const at=clock();try{persist({schema:1,id,active:enabled,phase:enabled?phase:'waiting',at,expiresAt:enabled?at+ttlMs:at})}catch{}
 }
 function release(){clearInterval(timer);timer=null;if(held){held=false;phase='waiting';publish(false)}}
 function update(value){
   if(!active()||value?.active!==true||!phases.has(value.phase)){release();return}
   phase=value.phase
   if(!held){held=true;publish(true);timer=setInterval(()=>{if(!active())release();else publish(true)},heartbeatMs);timer.unref?.()}
   else publish(true)
 }
 return {update,close:release}
}
export function readDuckingLease(path,now=Date.now()){
 try{const r=JSON.parse(readFileSync(path,'utf8'))
   return r.schema===1&&r.active===true&&phases.has(r.phase)&&Number.isSafeInteger(r.at)&&Number.isSafeInteger(r.expiresAt)&&
      r.at<=now+1000&&r.expiresAt>now&&r.expiresAt-r.at<=3000
 }catch{return false}
}
// Apply this envelope to PROGRAM stem only, before adding typed VOICE.
export class ProgramDuckingEnvelope {
 constructor({rate=48000,duckDb=-12,attackMs=75,releaseMs=250}={}){
  this.rate=rate;this.low=10**(duckDb/20);this.attack=Math.round(rate*attackMs/1000);this.release=Math.round(rate*releaseMs/1000)
  this.gain=1;this.target=1;this.left=0;this.step=0
 }
 set(active){
  const target=active?this.low:1;if(target===this.target)return
  this.target=target;this.left=Math.max(1,active?this.attack:this.release);this.step=(target-this.gain)/this.left
 }
 sample(){
  if(this.left>0){this.gain+=this.step;if(--this.left===0)this.gain=this.target}
  return this.gain
 }
 apply(stereo){
  if(!(stereo instanceof Float32Array)||stereo.length%2)throw Error('stereo program PCM required')
  for(let i=0;i<stereo.length;i+=2){const gain=this.sample();stereo[i]*=gain;stereo[i+1]*=gain}
  return stereo
 }
}
