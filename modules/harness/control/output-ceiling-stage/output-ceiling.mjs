import { readFile, writeFile, rename } from 'node:fs/promises';
import { randomUUID, createHash } from 'node:crypto';
export const DEFAULT=Object.freeze({version:1,defaultPercent:75,outputs:{}});
export function percent(v){if(!Number.isInteger(v)||v<0||v>100)throw new Error('percent must be integer 0..100');return v;}
export function amplitude(p){return (percent(p)/100)**3;}
export function parseConfig(c){
 if(!c||c.version!==1||!c.outputs||Array.isArray(c.outputs)||typeof c.outputs!=='object'||Object.keys(c).some(k=>!['version','defaultPercent','outputs'].includes(k)))throw Error('invalid output ceiling config');
 const d=percent(c.defaultPercent),outputs=Object.create(null);
 for(const [id,n] of Object.entries(c.outputs)){if(!/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$/.test(id)||['constructor','prototype','__proto__'].includes(id))throw Error('invalid endpoint id');if(percent(n)>d)throw Error('output ceiling exceeds global maximum');outputs[id]=n;}
 return {version:1,defaultPercent:d,outputs};
}
export function plan(c,endpoint){
 c=parseConfig(c);const p=c.outputs[endpoint.id]??c.defaultPercent,gain=amplitude(p);
 const base={id:endpoint.id,percent:p,requestedGain:gain,hardwareVolumeUnchanged:true,sourceVolumeUnchanged:true};
 if(endpoint.kind==='pipewire-final'&&endpoint.physicalUID&&endpoint.postGainMonitorVerified===true)return {...base,adapter:'pipewire-linear',appliedGain:.421875*(Math.floor(p*65536/75)/65536)**3,postGainReference:endpoint.physicalUID+'.monitor'};
 if(endpoint.kind==='windows-endpoint'&&endpoint.physicalUID&&endpoint.referenceUID&&endpoint.hardwareVolume===false&&endpoint.sharedModeVerified===true&&endpoint.postGainMonitorVerified===true){
   const {minDb,maxDb,stepDb}=endpoint;
   if(![minDb,maxDb,stepDb].every(Number.isFinite)||stepDb<=0||minDb>=maxDb||maxDb!==0)throw Error('invalid dB range');
   if(p===0)return {...base,adapter:null,reason:'true software silence not proven'};
   const wanted=60*Math.log10(p/100),db=Math.floor((wanted+1e-10)/stepDb)*stepDb;
   if(db<minDb)return {...base,adapter:null,reason:'software attenuation range insufficient'};
   return {...base,adapter:'windows-shared-endpoint-db',db,appliedGain:10**(db/20),postGainReference:endpoint.referenceUID};
 }
 if(endpoint.kind==='managed-renderer'&&endpoint.physicalUID&&endpoint.referenceUID&&endpoint.postGainMonitorVerified===true&&endpoint.allManagedRoutesVerified===true)return {...base,adapter:'managed-pcm-final',appliedGain:gain,postGainReference:endpoint.referenceUID,scope:'managed-only'};
 return {...base,adapter:null,reason:'complete software final-stage and postgain reference not proven'};
}
export function pulseFilter({sinkName,physicalUID,percent:p,rate=44100}){
 if(!/^[a-zA-Z0-9_.-]+$/.test(sinkName)||!/^[a-zA-Z0-9_.:-]+$/.test(physicalUID)||![44100,48000].includes(rate))throw Error('invalid exact endpoint');
 if(sinkName===physicalUID)throw Error('feedback route');
 const q=JSON.stringify;
 return `context.modules = [ { name = libpipewire-module-filter-chain args = {
 node.description = ${q('Housebot final output')}
 filter.graph = { nodes = [
 { type = builtin name = left label = linear control = { Mult = ${amplitude(p)} Add = 0.0 } }
 { type = builtin name = right label = linear control = { Mult = ${amplitude(p)} Add = 0.0 } }
 ] inputs = [ "left:In" "right:In" ] outputs = [ "left:Out" "right:Out" ] }
 audio.rate = ${rate} audio.channels = 2 audio.position = [ FL FR ]
 capture.props = { media.class = Audio/Sink node.name = ${q(sinkName)} }
 playback.props = { node.name = ${q(sinkName+'.render')} target.object = ${q(physicalUID)} node.passive = true node.dont-reconnect = true }
 } } ]`;
}
export const digest=x=>createHash('sha256').update(x).digest('hex');
// Admin-only local CLI stages desired config, never sets hardware or source volume. No Jarvis/guest registration.
// Deployment applies config only after adapter verification and rollback transaction; desired != applied.
export async function updateConfig(path,expected,edit){
 const old=await readFile(path);if(digest(old)!==expected)throw Error('configuration preimage changed');
 const c=parseConfig(JSON.parse(old));const next=parseConfig(edit(c));const bytes=JSON.stringify(next,null,2)+'\n';
 const tmp=path+'.stage-'+randomUUID();await writeFile(tmp,bytes,{flag:'wx',mode:0o600});
 if(digest(await readFile(path))!==expected)throw Error('configuration preimage changed');
 await rename(tmp,path);return {desired:next,sha256:digest(bytes),applied:false};
}

/** Exact after-mix/limiter PCM final gain, never applied to OS/native paths already capped. */
export function applyManagedFinal(samples,configured,route){
 if(configured.adapter!=='managed-pcm-final'||route!== 'managed-prefinal')throw Error('wrong or already capped audio route');
 const out=new Float32Array(samples.length);
 const g=configured.appliedGain;if(!Number.isFinite(g)||g<0||g>1)throw Error('invalid final gain');
 for(let i=0;i<out.length;i++)out[i]=samples[i]*g;
 return out;
}
export function verifyApplied(config,endpoint,receipt,configSha256){
 const desired=plan(config,endpoint);
 if(!desired.adapter||!receipt||receipt.id!==desired.id||receipt.physicalUID!==endpoint.physicalUID||
 receipt.configSha256!==configSha256||receipt.adapter!==desired.adapter||receipt.appliedPercent!==desired.percent||
 receipt.postGainReference!==desired.postGainReference||typeof receipt.epoch!=='string'||!receipt.epoch||
 !Number.isFinite(receipt.appliedGain)||Math.abs(receipt.appliedGain-desired.appliedGain)>1e-6)
 return {desired,applied:null,verified:false};
 return {desired,applied:{gain:receipt.appliedGain,epoch:receipt.epoch,physicalUID:receipt.physicalUID,adapter:receipt.adapter,postGainReference:receipt.postGainReference},verified:true};
}



