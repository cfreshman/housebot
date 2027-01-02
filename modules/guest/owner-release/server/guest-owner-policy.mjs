// Presets are selected exclusively from actual currently mounted capability handlers.
const ID=/^[A-Za-z0-9._:-]{1,128}$/;
const READ=new Set(['map.live.read','camera.live.read','kiosk.live.read']);
const CONTROL=new Set(['display.present','speaker.play','speaker.volume','music.now-playing.read','music.playback','music.source.select']);
const INTERCOM=new Set(['intercom.audio.request','intercom.video.request']);
const REAL_HOME='owner-test-full-home';
const deny=m=>{throw Object.assign(Error(m),{status:403})};
function exact(list,allowed){if(!Array.isArray(list))deny('Capability registry unavailable');return list.map(c=>{if(!c||!allowed.has(c.op)||!ID.test(c.resource)||typeof c.label!=='string'||!c.label.trim()||c.label.length>120)deny('Invalid real capability registry');return {op:c.op,resource:c.resource,label:c.label}})}
const key=c=>JSON.stringify([c.op,c.resource]);
export function createGuestOwnerPolicy({realReadCaps,realControlCaps=()=>[],readyIntercomCaps=()=>[]}){
 const registry=async()=>{const read=exact(typeof realReadCaps==='function'?await realReadCaps():realReadCaps,READ),control=exact(await realControlCaps(),CONTROL),intercom=exact(await readyIntercomCaps(),INTERCOM),caps=[...read,...control,...intercom];if(!caps.length||caps.length>64||new Set(caps.map(key)).size!==caps.length)deny('Capability registry unavailable');return {read,intercom,caps}};
 const descriptor=(id,label,capabilities)=>({id,label,homeId:REAL_HOME,capabilities,available:capabilities.length>0,intercomAvailable:capabilities.some(c=>INTERCOM.has(c.op)),roomAudio:'accepted-intercom-only',defaultRedeemWindowMs:900000,defaultAccessDurationMs:86400000});
 const describe=async()=>{const r=await registry(),audio=r.intercom.filter(c=>c.op==='intercom.audio.request'),video=r.intercom.filter(c=>c.op==='intercom.video.request'),callReady=audio.length>0&&video.length>0;return [descriptor('full-trust','Full Trust',r.caps),{...descriptor('full-caller','Full Caller',[...r.read,...r.intercom]),available:callReady,readPolicy:'accepted-call-only'},{...descriptor('audio-caller','Audio Caller',audio),available:audio.length>0,readPolicy:'none'},{...descriptor('video-caller','Video Caller',[...r.read,...video]),available:video.length>0,readPolicy:'accepted-call-only'}]};
 return {list:describe,async select(preset,requested){if(requested!==undefined)deny('Unexpected permissions');const x=(await describe()).find(p=>p.id===preset);if(!x||!x.available)deny('Permission preset unavailable');return x}};
}