// Neutral portable contract checks; historical deployed replay is separately hash-checked.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const root=new URL('../',import.meta.url),read=f=>readFileSync(new URL(f,root),'utf8');
for(const file of ['modules/client-browser/public/housebot/shared-room-camera.mjs.in','modules/client-home/integration/shared-room-camera.mjs.in']){
 const source=read(file),match=source.match(/playOverlay=(button\('Tap for video',\(\)=>\{retryAllNativeVideos\(\)\},'camera-play-overlay camera-row-activate'\));/);assert(match);
 let invoked=0;const overlay=vm.runInNewContext(match[1],{button:(text,activate,classes)=>({text,activate,classes}),retryAllNativeVideos:()=>invoked++});assert.equal(overlay.text,'Tap for video');assert.equal(overlay.classes,'camera-play-overlay camera-row-activate');overlay.activate();assert.equal(invoked,1);
 const logic=source.match(/function updateCameraOverlay\(\)\{[^\n]+\}/)?.[0];assert(logic);
 for(const [tiles,shown] of [[[{intentionallyOff:false,publishing:true,playBlocked:true,handle:{transport:'native'},video:{paused:true}}],true],[[{intentionallyOff:true,publishing:true,playBlocked:true,handle:{transport:'native'},video:{paused:true}}],false],[[{intentionallyOff:false,publishing:true,playBlocked:false,handle:{transport:'native'},video:{paused:false}}],false],[[{intentionallyOff:false,publishing:true,playBlocked:true,handle:{transport:'sampled'},video:{paused:true}}],false]]){const target={hidden:false};vm.runInNewContext(logic+';updateCameraOverlay()',{panels:{cameras:{querySelector:()=>target}},tiles});assert.equal(!target.hidden,shown)}
}
const css=read('modules/client-browser/public/housebot/shared-room-camera.css');assert.match(css,/camera-row-activate:not\(\[hidden\]\)\{position:absolute;inset:0;width:100%;height:100%;display:flex/);assert.match(css,/camera-row-activate\[hidden\]\{display:none!important\}/);assert.match(css,/camera-grid \.camera>\.caption\{order:-1/);
for(const v of [302,303])for(const group of ['hub','guest']){const rows=JSON.parse(read(`tools/ui-releases/${v}/${group}-ui.json`));assert.equal(Object.keys(rows).length,group==='hub'?13:4);for(const row of Object.values(rows)){assert.match(row.before,/^[a-f0-9]{64}$/);assert.match(row.after,/^[a-f0-9]{64}$/);assert(row.patches.length>0);}}
console.log('PASS portable single row action, actual blocked vs off/sampled and header-first contract; exact replay manifests scoped.');
