// Build Full Trust only from mounted, real handlers. No client-selected capabilities.
const ID=/^[A-Za-z0-9._:-]{1,128}$/;
const READ=new Set(['map.live.read','camera.live.read','kiosk.live.read']);
const CONTROL=new Set(['display.present','speaker.play','speaker.volume','music.now-playing.read','music.playback','music.source.select']);
const INTERCOM=new Set(['intercom.audio.request','intercom.video.request']);
const REAL_HOME='owner-test-full-home'; // Existing real broker's full-room route, not fixture.
const deny=m=>{throw Object.assign(Error(m),{status:403})};
function exact(list,allowed){if(!Array.isArray(list))deny('Capability registry unavailable');return list.map(c=>{if(!c||!allowed.has(c.op)||!ID.test(c.resource)||typeof c.label!=='string'||!c.label.trim()||c.label.length>120)deny('Invalid real capability registry');return {op:c.op,resource:c.resource,label:c.label}})}
export function createGuestOwnerPolicy({realReadCaps,realControlCaps=()=>[],readyIntercomCaps=()=>[]}){
 const describe=async()=>{const caps=[...exact(realReadCaps,READ),...exact(await realControlCaps(),CONTROL),...exact(await readyIntercomCaps(),INTERCOM)];if(!caps.length||caps.length>64||new Set(caps.map(c=>c.op+'|'+c.resource)).size!==caps.length)deny('Capability registry unavailable');return {id:'full-trust',label:'Full Trust',homeId:REAL_HOME,capabilities:caps,intercomAvailable:caps.some(c=>INTERCOM.has(c.op)),roomAudio:'accepted-intercom-only',defaultRedeemWindowMs:900000,defaultAccessDurationMs:86400000}};
 return {async list(){return [await describe()]},async select(preset){if(preset!=='full-trust')deny('Unknown permission preset');return describe()}};
}
