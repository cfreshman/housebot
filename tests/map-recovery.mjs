// Regression: actual public loader; neutral manifest, transport and renderer fixtures.
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFile} from 'node:fs/promises';
import {webcrypto} from 'node:crypto';
const source=await readFile(new URL('../modules/client-home/integration/guest/guest-media.mjs',import.meta.url),'utf8');
const wait=ms=>new Promise(r=>setTimeout(r,ms));
const eventually=async(f,ms=5000)=>{const until=Date.now()+ms;while(!f()&&Date.now()<until)await wait(10);assert(f(),'condition timed out')};
const asset=(key)=>({key,version:'fixture-v1',size:16,chunkBytes:16});
const m={format:'hybrid-ply',bounds:{min:[-1,-1,-1],max:[1,1,1]},floor:{normal_display:[0,1,0]},architecture:{coordinateFrame:'station-display',segments:[]},transform:null,levels:[{name:'low',assets:[asset('low.splat')]},{name:'full',assets:[asset('full.splat')]}]};
const compact={...m,format:'hybrid-preview',preview:{...asset('preview.points'),format:'station-display-f32-rgba8-v1',size:65536,chunkBytes:65536}};
function makeHarness({failManifest=false,failFull=false,denyFull=false}={}){
 let previewChange;let manifestCalls=0,fullCalls=0,active=0,peak=0,closed=0,previewDisposed=0,initCount=0,viewerDisposed=0,ready=0,best='low',view={direction:[1,1,1],target:[0,0,0],zoomFactor:1},pview={direction:[1,1,1],target:[0,0,0],zoomFactor:1},state=[];
 const document=new EventTarget();document.hidden=false;
 function controls(){return {camera:{clone:()=>({zoom:1,copy(){},updateProjectionMatrix(){}})},viewState(){return {...view}},restoreView(s){view={...s}},setView(x){view.direction=x},zoom(z){view.zoomFactor*=z},pan(){},requestRender(){},beginNavigation(){},endNavigation(){},project(){},stats(){return {bestLodLevel:best}},async addDetailLevel(x){assert.equal(x.name,'full');best='full';return true},dispose(){viewerDisposed++}}}
 const ctx=vm.createContext({document,AbortController,performance,crypto:webcrypto,Uint8Array,ArrayBuffer,atob,setTimeout,clearTimeout,setInterval,clearInterval,Math,console,ResizeObserver:class{observe(){} disconnect(){}},requestAnimationFrame:fn=>setTimeout(fn,0)});
 class Vector3{constructor(...v){this.v=v}sub(){return this}setFromMatrixColumn(){return this}dot(){return 0}}
 class OrbitControls{constructor(){this.target={set(){}}}listenToKeyEvents(){} update(){} addEventListener(){} removeEventListener(){} dispose(){}}
 const stub=(exports)=>new vm.SyntheticModule(Object.keys(exports),function(){for(const[k,v]of Object.entries(exports))this.setExport(k,v)},{context:ctx});
 const preview={...controls(),camera:{...controls().camera},viewState:()=>({...pview}),stats:()=>({preview:true}),addPointChunk(){},dispose(){previewDisposed++}}
 const native=stub({createRoomSplatViewer:async(_,opts)=>{initCount++;const v=controls();v.camera.top=1;v.camera.matrixWorld={};opts.onFrame({project(){}});return v}});
 const stubs={'./orbit-controls-r180.mjs?v=190e03bd':stub({OrbitControls}),'/housebot/vendor/three.module.min.js':stub({Vector3}),'./progressive-room-preview.mjs?v=roomfit257':stub({createProgressiveRoomPreview:(_,opts)=>{previewChange=opts.onViewChange;return preview}})};
 const mod=new vm.SourceTextModule(source,{context:ctx,importModuleDynamically:async(spec)=>{assert.equal(spec,'/housebot/room-viewer.mjs?v=roomfit257');if(native.status==='unlinked'){await native.link(()=>{});await native.evaluate()}return native}});
 const client={async request(op,input){active++;peak=Math.max(peak,active);try{if(op==='room.asset.manifest'){if(input.variant==='hybrid-preview')return compact;manifestCalls++;if(failManifest&&manifestCalls===1)throw Error('Connection timed out');return m;}const len=input.key==='preview.points'?65536:16;if(input.key==='full.splat'){fullCalls++;if(denyFull)throw Error('Capability not granted');if(failFull&&fullCalls===1)throw Error('Disconnected')}const bytes=new Uint8Array(len),sha256=Buffer.from(await webcrypto.subtle.digest('SHA-256',bytes)).toString('hex');return {...input,bytes,sha256}}finally{active--}},close(){closed++}}
 const container={clientWidth:500,clientHeight:400,getAttribute:()=>null,setAttribute(){},removeAttribute(){}};
 return {async start(){await native.link(()=>{});await native.evaluate();await mod.link(s=>stubs[s]);await mod.evaluate();this.handle=mod.namespace.attachMeasuredRoom(container,client,x=>state.push(x),{onPreview:()=>{},onReady:()=>{ready++}})},stats:()=>({manifestCalls,fullCalls,peak,closed,previewDisposed,initCount,viewerDisposed,ready,best,view,state}),changeView:()=>{view.direction=[0,1,1];view.zoomFactor=1.7},changePreview:()=>{pview.direction=[0,1,1];pview.zoomFactor=1.7;previewChange({...pview})},hide:()=>{document.hidden=true;document.dispatchEvent(new Event('visibilitychange'))},show:()=>{document.hidden=false;document.dispatchEvent(new Event('visibilitychange'))}}
}
const a=makeHarness({failManifest:true});await a.start();await eventually(()=>a.stats().state.some(x=>x.includes('retrying detail')));a.changePreview();await eventually(()=>a.stats().best==='full');assert.equal(a.stats().ready,1);assert.equal(a.stats().previewDisposed,1);assert.equal(a.stats().initCount,1);assert.equal(a.stats().view.zoomFactor,1.7);assert.equal(a.stats().view.direction[0],0);assert.equal(a.stats().manifestCalls,2);a.handle.close();
const b=makeHarness({failFull:true});await b.start();await eventually(()=>b.stats().state.some(x=>x.includes('retrying detail')));b.changeView();b.hide();await wait(1300);assert.equal(b.stats().fullCalls,1);assert.equal(b.stats().best,'low');b.show();await eventually(()=>b.stats().best==='full');assert.equal(b.stats().initCount,1);assert.equal(b.stats().ready,1);assert.equal(b.stats().view.zoomFactor,1.7);assert.equal(b.stats().view.direction[0],0);assert.equal(b.stats().viewerDisposed,0);assert.equal(b.stats().fullCalls,2);b.handle.close();
const c=makeHarness({failFull:true});await c.start();await eventually(()=>c.stats().state.some(x=>x.includes('retrying detail')));c.handle.close();await wait(1200);assert.equal(c.stats().manifestCalls,1);assert.equal(c.stats().closed,1);assert.equal(c.stats().viewerDisposed,1);
const d=makeHarness({denyFull:true});await d.start();await eventually(()=>d.stats().closed===1);await wait(1200);assert.equal(d.stats().manifestCalls,1);assert.equal(d.stats().fullCalls,1);assert.equal(d.stats().viewerDisposed,1);
// User-facing status literals are stable across the retry path and release encoding.
assert(a.stats().state.includes('Room wireframe ready \u00b7 loading points'));
assert(a.stats().state.includes('Room preview ready \u2013 retrying detail'));
assert(b.stats().state.includes('Room ready \u00b7 refining detail'));
assert(b.stats().state.includes('Room ready \u2013 retrying detail'));
console.log(JSON.stringify({previewToFull:a.stats(),coarseToFull:b.stats(),closed:c.stats(),revoked:d.stats()},null,2));





