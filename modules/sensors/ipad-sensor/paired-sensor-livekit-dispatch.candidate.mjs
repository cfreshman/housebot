import {DISPLAY_TYPES} from './paired-display-delegation.mjs';
import {AUDIO_SOURCE_TYPES} from './paired-sensor-audio-control.mjs';
import {DIRECT_AUDIO_TYPES} from './owner-direct-audio-control.pcm-safe-candidate.mjs';
const LIVEKIT_SOURCE_TYPES=new Set(['video-livekit-capabilities','video-livekit-open','video-livekit-lease','video-livekit-status','video-livekit-stop']);
// Only already-authenticated/decrypted control metadata may use this bounded
// independent queue; archive/JPEG/PCM order and callbacks never change.
export function createPairedSourceFastDispatch(control,{maxTotal=16,maxPerViewer=4,typeFilter=null}={}){
 const type=t=>typeFilter?typeFilter(t):DIRECT_AUDIO_TYPES.has(t)||AUDIO_SOURCE_TYPES.has(t)||LIVEKIT_SOURCE_TYPES.has(t)||DISPLAY_TYPES.has(t)||t==='video-livekit-display-proof-stop';const pending=new Map();let total=0,closed=false;
 return {handles:req=>type(req?.meta?.type),async submit(req){
  if(closed||!type(req?.meta?.type)||req?.body?.byteLength!==0||typeof req.viewerId!=='string')throw Error('Invalid paired source control');
  const n=pending.get(req.viewerId)||0;
  if(total>=maxTotal||n>=maxPerViewer)throw Error('Paired source control busy');
  total++;pending.set(req.viewerId,n+1);
  try{return await control.execute(req.viewerId,req.meta,req.body)}catch(e){if(e?.authorityDenied===true&&['video-livekit-lease','video-livekit-display-lease','audio-livekit-lease','audio-direct-lease','data-direct-lease'].includes(req.meta.type))return {ok:false,allowed:false,reason:'authority-denied',sourceId:req.meta.sourceId,sourceEpoch:req.meta.sourceEpoch,epoch:req.meta.epoch};throw e}finally{total--;const left=(pending.get(req.viewerId)||1)-1;if(left)pending.set(req.viewerId,left);else pending.delete(req.viewerId)}
 },close(){closed=true;return control.close()}};
}

