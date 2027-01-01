// Existing PC publisher -> existing selected kiosk controller. Local private
// IPC only, no new microphone receiver or public endpoint. One room host.
import net from 'node:net';
import {timingSafeEqual} from 'node:crypto';
export function createKioskHostSession({endpoint,token,destinationId,referenceSourceId,owner,ownerRpc,selectMic,bridge,policyFor=()=>({policy:'call-only',denoise:false})}){
 if(!/^\\\\\.\\pipe\\housebot-intercom-kiosk-/.test(endpoint)||typeof token!=='string'||token.length<32||!destinationId||!referenceSourceId)throw Error('Exact private kiosk host capability required');
 let socket=null,server=null,call=null,busy=false,closed=false,ready=false,phase='offline',lastState=0;const sockets=new Set();
 const send=(s,m)=>{if(!s||s.destroyed)return false;if(s.writableLength>32768)return false;s.write(JSON.stringify(m)+'\n');return true};
 const equal=(a,b)=>a&&b&&a.sessionId===b.sessionId&&a.epoch===b.epoch;
 const active=()=>call?.admission;
 async function clear(){const c=call;call=null;if(c){c.off?.();bridge.end(owner);send(socket,{type:'end',sessionId:c.admission.sessionId,epoch:c.admission.epoch})}phase=socket?'idle':'offline'}
 async function refresh(){
  if(closed||busy)return;busy=true;
  try{
   if(!socket||!ready){await clear();return}
   const rows=await ownerRpc('owner-real-intercom-list',{}),r=rows.find(x=>x.state==='accepted'&&x.sessionId&&Number.isSafeInteger(x.epoch));
   if(!r){await clear();return}if(equal(active(),r))return;
   await clear();const grant=await ownerRpc('owner-real-intercom-grant',{callId:r.id});if(!grant?.accepted||grant.role!=='resident'||!equal(grant,r))throw Error('Accepted host grant unavailable');
   const mic=await selectMic(null),choice=policyFor(r.sessionId)||{};const a={sessionId:r.sessionId,epoch:r.epoch,callId:r.id,micId:mic.id,micGeneration:mic.generation,policy:choice.policy==='all-known'?'all-known':'call-only',denoise:choice.denoise===true};
   const x={admission:a,off:null};call=x;await bridge.activate(owner,a);x.off=await bridge.subscribe(owner,a,f=>{if(call!==x||!socket)return;send(socket,{type:'pcm',meta:f.meta,pcm:Buffer.from(f.pcm).toString('base64')})});
   if(!send(socket,{type:'call',grant,admission:a,destinationId,referenceSourceId})){await clear();return}phase='accepted';
  }catch{await clear();phase='unavailable'}finally{busy=false}
 }
 async function handle(s,m){
  if(socket!==s){const a=Buffer.from(typeof m?.token==='string'?m.token:''),b=Buffer.from(token);if(socket||m?.type!=='hello'||m.destinationId!==destinationId||a.length!==b.length||!timingSafeEqual(a,b)){s.destroy();return}socket=s;ready=true;lastState=Date.now();phase='idle';send(s,{type:'ready',destinationId,referenceSourceId});void refresh();return}
  if(m.type==='state'){lastState=Date.now();if(m.ready===false){ready=false;await clear()}else ready=true;if(call&&equal(m,call.admission)&&['connected','waiting-gesture','unavailable'].includes(m.phase))phase=m.phase;return}
  const a=active(),h=m.meta;if(m.type!=='reference'||!a||!equal(h,a)||h.destinationId!==destinationId||h.referenceSourceId!==referenceSourceId||h.sourceClass!=='intercom'||h.referenceRole!=='call-managed-graph'||h.format!=='f32le-interleaved'||h.rate!==48000||h.channels!==2||!Number.isSafeInteger(h.frames)||h.frames<1||h.frames>2048||!Number.isSafeInteger(h.startFrame)||typeof m.pcm!=='string'||m.pcm.length>22000)return;
  const pcm=Buffer.from(m.pcm,'base64');if(pcm.length!==h.frames*8)return;
  for(let i=0;i<h.frames;i+=512){const n=Math.min(512,h.frames-i);await bridge.reference(owner,a,{...h,format:'f32le',frames:n,startFrame:h.startFrame+i,sequence:Math.floor((h.startFrame+i)/512),outputEstimateUtcMs:Number.isFinite(h.outputEstimateUtcMs)?h.outputEstimateUtcMs+i/48:null,discontinuityFrames:i===0?h.discontinuityFrames??0:0},pcm.subarray(i*8,(i+n)*8))}
 }
 const timer=setInterval(()=>{if(socket&&Date.now()-lastState>5000){socket.destroy();ready=false}void refresh()},750);timer.unref?.();
 return {async listen(){server=net.createServer(s=>{sockets.add(s);let buf='',serial=Promise.resolve();s.setEncoding('utf8');s.on('data',chunk=>{buf+=chunk;if(buf.length>65536){s.destroy();return}let i;while((i=buf.indexOf('\n'))>=0){const line=buf.slice(0,i);buf=buf.slice(i+1);serial=serial.then(()=>handle(s,JSON.parse(line))).catch(()=>s.destroy())}});s.on('error',()=>{});s.on('close',()=>{sockets.delete(s);if(socket===s){socket=null;ready=false;void clear()}})});await new Promise((r,j)=>{server.once('error',j);server.listen(endpoint,r)})},refresh,ready:()=>!!socket&&ready&&Date.now()-lastState<5000,status:()=>({destinationId,phase,ready:!!socket&&ready,sessionId:active()?.sessionId??null,epoch:active()?.epoch??null}),async close(){closed=true;clearInterval(timer);await clear();for(const s of sockets)s.destroy();if(server)await new Promise(r=>server.close(r))}};
}
