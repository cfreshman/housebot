import {createPairedBrowserDisplayProof} from './paired-browser-display-proof.mjs';
import {createPairedDisplayDelegation,startPairedDisplayIpc,DISPLAY_TYPES} from './paired-display-delegation.mjs';
import {createOwnedBrowserSourceLookup} from './paired-sensor-owned-source.candidate.mjs';
import {createPairedSourceFastDispatch} from './paired-sensor-livekit-dispatch.candidate.mjs';
import {createOwnedPairedMicLookup} from './owned-paired-microphone-source.mjs';
import {createOwnerDirectAudioControl,DIRECT_AUDIO_TYPES} from './owner-direct-audio-control.pcm-safe-candidate.mjs';import {createPairedSensorAudioControl,AUDIO_SOURCE_TYPES} from './paired-sensor-audio-control.mjs';
// Existing sensor-publisher supplies authenticated owner request and validated
// enrolled-source authority. The latter must bind the remote server to the
// exact owner-local paired source proof; not a default allow or browser claim.
export async function createOwnerPairedSensorRuntime({config,ownerRequest,localDisplay=null,localAudio=null}){
 if(config?.enabled!==true||!Array.isArray(config.sourceIds)&&config.autoPairedCameras!==true||typeof ownerRequest!=='function')throw Error('Explicit staged owner sensor authority required');
 const selected=new Set(config.sourceIds??[]),ownsSelected=id=>selected.has(id)||config.autoPairedCameras===true&&/^browser-[a-f0-9]{24}$/.test(id);
 const lookupOwnedSource=createOwnedBrowserSourceLookup({database:config.sourceDatabase,state:config.state});
 const nativeEnabled=config.nativeIngestEnabled===true;const receiver=nativeEnabled?(await import('./owner-browser-sdk-receiver.candidate.mjs')).createOwnerBrowserSdkReceiver({executable:config.executable,dllDirs:config.dllDirs,origin:config.origin}):null;
 async function authorized(input){
  const local=await lookupOwnedSource(input.viewerId,input.sourceId);
  if(!local||local.sourceEpoch!==input.sourceEpoch||!ownsSelected(local.sourceId))throw Error('Source ownership or epoch changed');
  return local.observedAt;
 }
 const control=nativeEnabled?(await import('./paired-sensor-livekit-control.candidate.mjs')).createPairedSensorLiveKitControl({origin:config.origin,lookupOwnedSource,configured:async id=>ownsSelected(id),...receiver,
  issue:async m=>ownerRequest('owner-sensor-video-epoch-open',{...m,sourceObservedAt:await authorized(m)}),
  renewEpoch:async m=>ownerRequest('owner-sensor-video-epoch-lease',{...m,sourceObservedAt:await authorized(m)}),
  closeEpoch:m=>ownerRequest('owner-sensor-video-epoch-close',m)}):null;
 let ipc=null,display=null,proof=null;try{if(config.guestDisplayEnabled===true&&localDisplay){proof=createPairedBrowserDisplayProof({lookupOwnedSource,configured:async id=>ownsSelected(id),ownerRequest});display=createPairedDisplayDelegation({lookupSource:proof.localSource,origin:config.origin});ipc=await startPairedDisplayIpc({...localDisplay,bridge:display})}}catch{display=null;ipc=null;await proof?.close();proof=null};
 const audio=config.audioEnabled===true&&localAudio&&Array.isArray(config.audioSourceIds)?createPairedSensorAudioControl({lookup:createOwnedPairedMicLookup({database:config.sourceDatabase,state:config.state}),configured:async(v,s)=>config.audioSourceIds.includes(s),ownerRequest,receiver:localAudio}):null;
 const direct=config.audioEnabled===true&&localAudio&&typeof localAudio.answer==='function'&&Array.isArray(config.audioSourceIds)?createOwnerDirectAudioControl({lookup:createOwnedPairedMicLookup({database:config.sourceDatabase,state:config.state}),configured:async(v,s)=>config.audioSourceIds.includes(s),receiver:localAudio}):null;
 const denied=()=>{throw Object.assign(Error('Paired display unavailable'),{authorityDenied:true})};
 const merged={async execute(viewerId,m,b){if(DIRECT_AUDIO_TYPES.has(m?.type)){if(!direct)denied();return direct.execute(viewerId,m,b)}if(AUDIO_SOURCE_TYPES.has(m?.type)){if(!audio){if(m.type==='audio-livekit-capabilities')return{ok:true,type:m.type,sourceId:m.sourceId,available:false,serverLease:false};return denied()}return audio.execute(viewerId,m,b)}if(m?.type==='video-livekit-capabilities'){const x=await lookupOwnedSource(viewerId,m.sourceId),selected=ownsSelected(m.sourceId)&&x?.sourceId===m.sourceId&&x.kind==='camera';if(!selected)return{ok:true,type:m.type,sourceId:m.sourceId,available:false,displayAvailable:false,ownerNative:false};const n=control?await control.execute(viewerId,m,b):{ok:true,type:m.type,sourceId:m.sourceId,available:false,ownerNative:false};return{...n,displayAvailable:!!display,serverLease:!!display||n.serverLease===true}}
 if(m?.type==='video-livekit-display-proof-stop'){if(!proof)return{closed:true};return proof.stop(viewerId,m)}
 if(DISPLAY_TYPES.has(m?.type)){if(!display||!proof)denied();if(m.type==='video-livekit-display-command')await proof.heartbeat(viewerId,m);return display.execute(viewerId,m,b)}
 if(!control)return denied();return control.execute(viewerId,m,b)},async close(){display?.close();await ipc?.close();await proof?.close();await control?.close();await audio?.close();await direct?.close()}};return {control,fastControl:createPairedSourceFastDispatch(merged)};
}


