// Owner-local IPC only. No public HTTP, no recording, no new audio capture.
import net from 'node:net';
import {timingSafeEqual} from 'node:crypto';
export function createIntercomHostBridge({endpoint,token,authorizeOwner,verifyAdmission}){
 if(typeof endpoint!=='string'||!/^\\\\\.\\pipe\\housebot-intercom-/.test(endpoint)||typeof token!=='string'||token.length<32)throw Error('Local private IPC configuration required');
 let control=null,peer=null,current=null,listener=null,server=null;const peers=new Set();
 const same=(a,b)=>!!a&&!!b&&a.sessionId===b.sessionId&&a.epoch===b.epoch&&a.micId===b.micId&&a.micGeneration===b.micGeneration&&a.policy===b.policy&&a.denoise===b.denoise;
 const write=(s,m,{reference=false}={})=>{if(!s||s.destroyed)return false;const line=JSON.stringify(m)+'\n',bytes=Buffer.byteLength(line);if(reference&&s.writableLength+bytes>32768)return false;if(!reference&&s.writableLength+bytes>65536){s.destroy();return false}s.write(line);return true};
 const refError=code=>Object.assign(Error('Call reference unavailable'),{code});
 const publishState=()=>write(control,{type:'admission',admission:current?.admission??null});
 function authorized(s){if(peer===s)peer=null;if(control===s)control=null;peers.delete(s)}
 function handle(s,m){
  if(peer!==s){const a=Buffer.from(typeof m?.token==='string'?m.token:'');const b=Buffer.from(token);if(m?.type!=='hello'||a.length!==b.length||!timingSafeEqual(a,b)||!['control','pcm'].includes(m.role)){s.destroy();return}if(m.role==='control'){if(control){s.destroy();return}control=s;publishState()}else{if(peer){s.destroy();return}peer=s}return}
  if(m?.type!=='pcm'||!control||!current||!listener||!same(current.admission,m.admission))return;
  const meta=m.meta,a=current.admission;
  if(meta?.policy!==a.policy||meta?.sampleRate!==16000||meta?.channels!==1||meta?.microphonePublished!==true||!Number.isSafeInteger(meta.frameStart)||!Number.isFinite(meta.frameEndMs)||typeof m.pcm!=='string'||m.pcm.length!==3416)return;
  const pcm=Buffer.from(m.pcm,'base64');if(pcm.length!==2560)return;
  // Caller of subscribe checks selected owner channel, not an arbitrary browser.
  listener({meta:{...meta,sessionId:a.sessionId,epoch:a.epoch,micId:a.micId,micGeneration:a.micGeneration},pcm:new Uint8Array(pcm)});
 }
 return {
  async listen(){server=net.createServer(s=>{peers.add(s);let buf='';s.setEncoding('utf8');s.on('data',chunk=>{buf+=chunk;if(buf.length>16384){s.destroy();return}let i;while((i=buf.indexOf('\n'))>=0){const line=buf.slice(0,i);buf=buf.slice(i+1);try{handle(s,JSON.parse(line))}catch{s.destroy();return}}});s.on('close',()=>authorized(s));s.on('error',()=>{})});await new Promise((r,j)=>{server.once('error',j);server.listen(endpoint,r)})},
  async activate(owner,a){if(!await authorizeOwner(owner)||!await verifyAdmission(owner,a)||!a?.sessionId||!Number.isSafeInteger(a.epoch)||!a.micId||!Number.isSafeInteger(a.micGeneration)||!['call-only','all-known'].includes(a.policy))throw Error('Accepted owner-local admission required');listener=null;current={owner,admission:{sessionId:a.sessionId,epoch:a.epoch,micId:a.micId,micGeneration:a.micGeneration,policy:a.policy,denoise:a.denoise===true}};publishState()},
  async subscribe(owner,a,receive){if(!await authorizeOwner(owner)||!current||current.owner!==owner||!same(a,current.admission)||typeof receive!=='function')throw Error('Exact accepted owner PCM subscription required');listener=receive;return()=>{if(listener===receive)listener=null}},
  async reference(owner,a,meta,pcm){if(!await authorizeOwner(owner))throw refError("owner-unavailable");if(!current||current.owner!==owner||!same(a,current.admission))throw refError("admission-mismatch");if(!control||control.destroyed)throw refError("control-offline");if(meta?.sessionId!==a.sessionId||meta?.epoch!==a.epoch||meta?.sourceClass!=="intercom"||meta?.referenceRole!=="call-managed-graph"||!(pcm instanceof Uint8Array)||pcm.length>4096)throw refError("invalid-reference");if(!write(control,{type:"reference",meta,pcm:Buffer.from(pcm).toString("base64")},{reference:true}))throw refError("reference-backpressure");return {accepted:true}},
  end(owner){if(current?.owner===owner){current=null;listener=null;publishState()}},
  isActive:()=>!!current,connected:()=>!!control,
  async close(){current=null;listener=null;publishState();for(const s of peers)s.destroy();await new Promise(r=>server?server.close(r):r())}
 };
}

