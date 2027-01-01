import {spawn} from 'node:child_process'
import {fileURLToPath} from 'node:url'
export function stationSource({script=fileURLToPath(new URL('./station-capture.ps1',import.meta.url)),now=Date.now}={}){
 let child=null,buffer=Buffer.alloc(0),latest=null,seq=0,lease=0,lastStart=0,timer=null
 function stop(){clearInterval(timer);timer=null;lease=0;latest=null;buffer=Buffer.alloc(0);const c=child;child=null;c?.kill()}
 function demand(){
  lease=now()+3000
  if(!timer){timer=setInterval(()=>{if(now()>lease)stop()},500);timer.unref?.()}
  if(child||now()-lastStart<1000)return
  lastStart=now()
  const c=spawn('powershell.exe',['-NoProfile','-NonInteractive','-File',script],{windowsHide:true,stdio:['ignore','pipe','ignore']})
  child=c;buffer=Buffer.alloc(0)
  c.stdout.on('data',part=>{
   if(child!==c||now()>lease)return
   buffer=Buffer.concat([buffer,part])
   while(buffer.length>=12){
    const n=buffer.readUInt32BE(0),at=Number(buffer.readBigUInt64BE(4))
    if(n<4||n>650000){stop();break}
    if(buffer.length<12+n)break
    const b=Buffer.from(buffer.subarray(12,12+n));buffer=buffer.subarray(12+n)
    if(b[0]===255&&b[1]===216&&b[2]===255&&b.at(-2)===255&&b.at(-1)===217&&Math.abs(now()-at)<3000)latest={bytes:b,at,seq:++seq}
   }
  })
  function ended(){if(child!==c)return;child=null;buffer=Buffer.alloc(0);latest=null}
  c.once('error',ended);c.once('close',ended)
 }
 return {async demand(){demand()},async stop(){stop()},async frame(){return lease>now()&&latest&&now()-latest.at<1500?latest:null}}
}
