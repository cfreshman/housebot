/** Native standalone filter-chain config, no activation. Exact physical endpoint only. */
import {amplitude,percent} from './output-ceiling.mjs';
const safe=x=>typeof x==='string'&&/^[A-Za-z0-9_.:-]+$/.test(x);
export const FINAL='housebot_final_output',PROGRAM='housebot_program_duck';
function filter(name,target,gain,rate){
 return `{ name = libpipewire-module-filter-chain args = {
 node.description = "${name}"
 filter.graph = { nodes = [
 { type = builtin name = left label = linear control = { Mult = ${gain} Add = 0.0 } }
 { type = builtin name = right label = linear control = { Mult = ${gain} Add = 0.0 } }
 ] inputs = [ "left:In" "right:In" ] outputs = [ "left:Out" "right:Out" ] }
 audio.rate = ${rate} audio.channels = 2 audio.position = [ FL FR ]
 capture.props = { media.class = Audio/Sink node.name = "${name}" }
 playback.props = { node.name = "${name}.render" target.object = "${target}" node.passive = true node.dont-fallback = true node.dont-reconnect = true }
 } }`;
}
export function nativeFinalConfig({physicalUID,ceilingPercent,rate=44100}){
 if(!safe(physicalUID)||[FINAL,PROGRAM,'housebot_origin','housebot_voice'].includes(physicalUID)||![44100,48000].includes(rate))throw Error('exact enrolled physical endpoint required');
 percent(ceilingPercent);
 return `# Owner-only standalone native filter; no ALSA/BlueZ driver enumeration.
context.properties = { log.level = 2 }
context.spa-libs = { audio.convert.* = audioconvert/libspa-audioconvert support.* = support/libspa-support }
context.modules = [
 { name = libpipewire-module-protocol-native }
 { name = libpipewire-module-client-node }
 { name = libpipewire-module-adapter }
 ${filter(FINAL,physicalUID,amplitude(ceilingPercent),rate)}
 ${filter(PROGRAM,FINAL,1,rate)}
]
`;
}
