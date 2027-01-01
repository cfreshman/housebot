import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const src=readFileSync(new URL('../modules/station/experimental/station-housebot.mjs',import.meta.url),'utf8');
const functions=src.slice(src.indexOf('export function packCameraFrames'),src.indexOf('let cameraPackFrame=0')).replaceAll('export function ','function ');
const {packCameraFrames:pack,compactCameraFrames:compact,cameraFramePresentable:presentable,cameraMosaicCorners:corners}=Function(functions+';return {packCameraFrames,compactCameraFrames,cameraFramePresentable,cameraMosaicCorners}')();
const aspects=[16/9,16/9,9/16,4/3,1,16/9,9/16,3/2,4/3,16/9,9/16,1];
function bounds(p,ratios,w,h){assert.equal(p.frames.length,ratios.length);assert(p.height<=h+1e-6);for(let i=0;i<p.frames.length;i++){const f=p.frames[i];assert(f.width>0&&f.height>0);assert(Math.abs(f.width/f.height-ratios[i])<1e-8);assert(f.x>=-1e-6&&f.y>=-1e-6&&f.x+f.width<=w+1e-6&&f.y+f.height<=h+1e-6);for(let j=i+1;j<p.frames.length;j++){const b=p.frames[j];assert(Math.min(f.x+f.width,b.x+b.width)-Math.max(f.x,b.x)<1e-6||Math.min(f.y+f.height,b.y+b.height)-Math.max(f.y,b.y)<1e-6)}}}
for(const n of [1,2,3,4,6,7,12]){const a=aspects.slice(0,n);for(const [w,h] of [[686.828125,922],[365,700],[1000,700]])bounds(pack(a,w,h,0),a,w,h)}
const two=pack(aspects.slice(0,2),686.828125,922,0);assert(Math.abs(two.frames[0].width-686.828125)<1e-6);assert(Math.abs(two.frames[1].y-two.frames[0].height)<1e-6);assert(two.height<922);
const three=pack(aspects.slice(0,3),1000,700,0),[land1,land2,portrait]=three.frames;assert(Math.abs(land1.x-land2.x)<1e-6&&land2.y>land1.y&&portrait.x>land1.x&&Math.abs(portrait.y-land1.y)<1e-6);assert(three.frames.reduce((s,f)=>s+f.width*f.height,0)/(1000*700)>.97);
// Keep the independent former slicing-shape fixture for gravity and notch geometry.
const legacyFunctions=functions.replace('if(!best||minimum>best.minimum+1e-6||Math.abs(minimum-best.minimum)<=1e-6&&(area>best.area+1e-6||Math.abs(area-best.area)<=1e-6&&balance>best.balance))','if(!best||area>best.area+1e-6||Math.abs(area-best.area)<=1e-6&&balance>best.balance)');
assert.notEqual(legacyFunctions,functions);
const legacyPack=Function(legacyFunctions+';return packCameraFrames')();
const five=legacyPack([16/9,16/9,16/9,16/9,9/16],686.828125,922,0),up=compact(five.frames,[true,true,true,false,true],0);assert(up.frames[4].y<five.frames[4].y);assert.equal(up.frames[4].width,five.frames[4].width);assert.equal(up.frames[4].height,five.frames[4].height);assert(up.height<=five.height+1e-6);
const stale={sourceStatus:'stale',video:{hidden:true,readyState:0,videoWidth:0,videoHeight:0},img:{hidden:true,complete:false,naturalWidth:0,naturalHeight:0},freeze:{hidden:true,width:640,height:360}};assert(!presentable(stale));assert(presentable({...stale,freeze:{hidden:false,width:640,height:360}}));assert(presentable({...stale,video:{hidden:false,readyState:2,videoWidth:640,videoHeight:360}}));assert(presentable({...stale,sourceStatus:'live'}));
assert.deepEqual(corners(two.frames,[true,true]),[[true,true,false,false],[false,false,true,true]]);
const notch=corners(up.frames,[true,true,true,false,true]);assert.deepEqual(notch[0],[true,true,false,false]);assert.deepEqual(notch[1],[false,false,false,false]);assert.deepEqual(notch[2],[false,false,true,true]);assert.deepEqual(notch[3],[false,false,false,false]);assert.deepEqual(notch[4],[false,false,true,false]);
console.log('BRIC native-aspect slicing, zero internal gap, bounded one-to-twelve feeds, upward gravity and convex-only video mosaic corners PASS');

const fairnessRatios=[16/9,16/9,16/9,9/16,16/9];
const areaRows=p=>p.frames.map(f=>f.width*f.height);
for(const [w,h] of [[686.828125,922],...Array.from({length:8},(_,i)=>[(.60+.05*i)*922,922])]){
 const old=legacyPack(fairnessRatios,w,h,0),next=pack(fairnessRatios,w,h,0);
 bounds(next,fairnessRatios,w,h);
 assert(Math.min(...areaRows(next))>=Math.min(...areaRows(old))-1e-6);
 const used=areaRows(next).reduce((a,b)=>a+b,0),left=Math.min(...next.frames.map(f=>f.x)),right=Math.max(...next.frames.map(f=>f.x+f.width));
 assert(Math.abs(used-(right-left)*next.height)<1e-3,'slicing rectangle has no internal gap');
}
const oldFair=legacyPack(fairnessRatios,686.828125,922,0),newFair=pack(fairnessRatios,686.828125,922,0);
assert(Math.min(...areaRows(newFair))/Math.min(...areaRows(oldFair))>2);
const aspectSource=src.slice(src.indexOf('function cameraFrameAspect(card)'),src.indexOf('function layoutCameraArea()'));
const aspect=Function(aspectSource+';return cameraFrameAspect')();
const cards=fairnessRatios.map(x=>({sourceStatus:'live',feedAspect:x,video:{hidden:false,videoWidth:x===9/16?720:1280,videoHeight:x===9/16?1280:720},img:{hidden:true,naturalWidth:0,naturalHeight:0},freeze:{hidden:true,width:0,height:0}}));
const before=pack(cards.map(aspect),686.828125,922,0);
for(const i of [2,3,4]){const c=cards[i];c.sourceStatus='stale';c.video.hidden=true;c.video.videoWidth=0;c.video.videoHeight=0;c.feedAspect=1}
assert.deepEqual(pack(cards.map(aspect),686.828125,922,0),before);
console.log('Max-min camera area across nine aspect cases, stale-slot ratio preservation and gap-free packing PASS');
