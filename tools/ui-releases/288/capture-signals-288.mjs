import {paint,markerId} from './camera-sync.mjs?v=2026.12.28.240-handsfree2'
// A reference chirp is synthesized once and identified in the timeline. This is a calibration signal only.
export const sweep={sampleRate:48000,fromHz:900,toHz:3700,seconds:.15,peak:.50,intervalMs:6000}
export function makeSweep(){
 const {sampleRate:r,fromHz:a,toHz:b,seconds:d,peak}=sweep,n=r*d
 const buf=new ArrayBuffer(44+n*2),v=new DataView(buf)
 const word=(i,s)=>[...s].forEach((c,j)=>v.setUint8(i+j,c.charCodeAt(0)))
 word(0,'RIFF');word(8,'WAVEfmt ');word(36,'data')
 for(const [i,x] of [[4,36+2*n],[16,16],[24,r],[28,2*r],[40,2*n]])v.setUint32(i,x,true)
 for(const [i,x] of [[20,1],[22,1],[32,2],[34,16]])v.setUint16(i,x,true)
 for(let j=0;j<n;j++){
  const t=j/r,amp=peak*Math.sin(Math.PI*j/n)**2
  v.setInt16(44+j*2,Math.round(32767*amp*Math.sin(2*Math.PI*(a*t+(b-a)*t*t/(2*d)))),true)
 }
 return new Blob([buf],{type:'audio/wav'})
}
export function signals({canvas,light,sound,log,onBlocked}){
 const tag=crypto.getRandomValues(new Uint32Array(1))[0]%100000
 const colors=['#168b99','#b7614a','#606eb9','#519161']
 let live=false,seq=0,frame,last=-Infinity,lastSound=-Infinity,stopped=false,url,player
 const blocked=()=>{if(stopped)return;log('cue-unavailable');onBlocked()}
 if(sound){
   player=document.createElement('audio');url=URL.createObjectURL(makeSweep());player.src=url;player.preload='auto'
   for(const k of ['playing','ended','error'])player.addEventListener(k,()=>{if(live)log('cue-'+k,{at:player.currentTime})})
   // Exercise the same user-activated element silently. Never emit a cue before MediaRecorder starts.
   player.muted=true
   try{Promise.resolve(player.play()).then(()=>{if(!live&&!stopped){player.pause();player.currentTime=0}}).catch(()=>{})}catch{}
 }
 function tick(now){
   if(!live)return
   if(light&&now-last>=500){
     const color=colors[seq%colors.length];last=now;seq++
     canvas.hidden=false;canvas.style.borderColor=color
     paint(canvas.getContext('2d'),tag,seq)
     log('screen',{tag,seq,id:markerId(tag,seq),color,raf:now})
   }
   if(sound&&now-lastSound>=sweep.intervalMs){
     lastSound=now;log('cue-request',{seq,raf:now})
     try{player.currentTime=0;player.muted=false;Promise.resolve(player.play()).catch(blocked)}catch{blocked()}
   }
   if(light||sound)frame=requestAnimationFrame(tick)
 }
 return {start(){live=true;log('signals',{light,sound,sweep:sound?sweep:null,tag:light?tag:null});if(light||sound)frame=requestAnimationFrame(tick)},
 stop(){stopped=true;live=false;cancelAnimationFrame(frame);canvas.hidden=true;if(player){player.pause();player.removeAttribute('src');player.load();URL.revokeObjectURL(url)}}}
}
