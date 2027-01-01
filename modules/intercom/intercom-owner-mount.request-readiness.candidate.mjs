// Mount within the existing local paired publisher, not a new public service.
// Inject the current paired PC credential and owner authority at runtime.
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {createIntercomHostBridge} from './intercom-host-bridge.integrated-candidate.mjs';
import {createKioskHostSession} from './intercom-kiosk-host-session.mjs';
import {createOwnerIntercomProvider} from './intercom-owner-provider.candidate.mjs';
export async function mountOwnerIntercom({instanceRoot,origin,peer,desk,authority,config,fetchImpl=fetch,onIncoming,activeOwner=()=>peer.code}){
 const ic=config??JSON.parse(readFileSync(join(instanceRoot,'intercom-host.json'),'utf8'));
 if(ic.enabled!==true||typeof ic.tokenFile!=='string'||typeof ic.endpoint!=='string'||!peer?.paired||!peer.code||!desk?.token)throw Error('Explicit paired resident intercom activation required');
 const ownerRpc=async(path,data)=>{const r=await fetchImpl(origin+'/v1/housebot-guest/'+path,{method:'POST',headers:{'Content-Type':'application/json',Origin:origin,'x-th-key':desk.token},body:JSON.stringify({...data,device:peer.code}),signal:AbortSignal.timeout(7000),redirect:'error'});if(!r.ok)throw Error('Intercom owner RPC unavailable');const x=await r.json();if(!x.ok)throw Error('Intercom owner request rejected');return x.result};
 const selectMic=async id=>{const m=JSON.parse(readFileSync(join(instanceRoot,'intercom-host-mic-status.json'),'utf8'));if(!m.ready||Date.now()-m.at>2500||id!==null&&id!==m.id||!Number.isSafeInteger(m.generation))throw Error('Current room microphone unavailable');return {id:m.id,generation:m.generation,label:m.label}};
 const authorizeViewer=async ctx=>{if(ctx?.active?.()!==true||activeOwner()!==peer.code)return null;if(ctx.viewerId!==undefined&&ctx.viewerId!==null){const grant=await authority.lookup(ctx.viewerId);if(!grant||grant.owner!==peer.code||grant.scope!=='housebot-app')return null}return peer.code};
 const bridge=createIntercomHostBridge({endpoint:ic.endpoint,token:readFileSync(ic.tokenFile,'utf8').trim(),authorizeOwner:async id=>id===peer.code,verifyAdmission:async(id,a)=>(await ownerRpc('owner-real-intercom-list',{})).some(x=>x.state==='accepted'&&x.sessionId===a.sessionId&&x.epoch===a.epoch)});
 await bridge.listen();const policy=new Map();const output=ic.kioskOutput;let kiosk=null;if(output?.destinationId&&output?.referenceSourceId){kiosk=createKioskHostSession({endpoint:ic.kioskPipe,token:readFileSync(ic.kioskTokenFile,'utf8').trim(),destinationId:output.destinationId,referenceSourceId:output.referenceSourceId,owner:peer.code,ownerRpc,selectMic,bridge,policyFor:s=>policy.get(s)});await kiosk.listen()}
 const provider=createOwnerIntercomProvider({bridge,ownerRpc,selectMic,authorizeViewer,consoleOutput:ctx=>kiosk?{...output,controlOnly:true}:ic.consoleOutputs?.[ctx.viewerId??'original-owner']??null,onIncoming,onDecision:(r,c)=>{if(r.state==='accepted'&&r.sessionId)policy.set(r.sessionId,c);void kiosk?.refresh()},hostStatus:()=>kiosk?.status()??null});
 let closed=false,checking=false;const heartbeat=async()=>{if(closed||checking)return;checking=true;try{await provider.reconcile();let ready=false;try{ready=bridge.connected()&&(kiosk?kiosk.ready():provider.consoleReady())&&!!await selectMic(null)}catch{};await ownerRpc('owner-real-intercom-readiness',{ready})}catch{}finally{checking=false}};const monitor=setInterval(()=>void heartbeat(),1500);monitor.unref?.();
 return {provide:provider.provide,async close(){if(closed)return;closed=true;clearInterval(monitor);provider.close();await kiosk?.close();await bridge.close();try{await ownerRpc('owner-real-intercom-readiness',{ready:false})}catch{}}};
}
