import {createHash} from 'node:crypto';
function stablePhysicalId(hostId,uid){return 'speaker-'+createHash('sha256').update(JSON.stringify([hostId,uid])).digest('hex').slice(0,24)}
export function reconcileSpeakerDevices(previous,host,outputs){
 if(!host?.id||!Array.isArray(outputs))throw Error('invalid discovered host');
 const next=previous.map(d=>d.hostId===host.id?{...d,online:false,ready:false}:d);
 const seen=new Set();
 for(const output of outputs){
   if(!output.uid||typeof output.uid!=='string'||seen.has(output.uid)||!Number.isInteger(output.channels)||output.channels<1)continue;
   seen.add(output.uid);
   const id=stablePhysicalId(host.id,output.uid);
   const entry={id,hostId:host.id,outputUid:output.uid,label:output.name||output.uid,transport:output.transport??null,channels:output.channels,nominalRate:output.nominalRate??null,reportedLatencyMs:Number.isFinite(output.reportedLatencyMs)?output.reportedLatencyMs:null,defaultOutput:!!output.defaultOutput,playback:true,online:true,ready:false,originCapture:host.originCapture===true&&output.defaultOutput===true};
   const at=next.findIndex(d=>d.id===id);
   if(at>=0)next[at]={...next[at],...entry};else next.push(entry);
 }
 return next
}
export function discoveredDefault(registry,hostId){return registry.find(d=>d.hostId===hostId&&d.online&&d.defaultOutput)??null}
