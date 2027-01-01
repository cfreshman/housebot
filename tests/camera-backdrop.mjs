import assert from 'node:assert/strict';import fs from 'node:fs';import vm from 'node:vm';
for(const file of ['modules/client-browser/public/housebot/shared-room-camera.mjs.in','modules/client-home/integration/shared-room-camera.mjs.in']){
 const source=fs.readFileSync(new URL('../'+file,import.meta.url),'utf8'),start=source.indexOf('let backdropPress=false;'),end=source.indexOf("shadow.querySelector('#closeDetail').onclick",start);assert(start>=0&&end>start);const handler=source.slice(start,end);assert(source.slice(end).includes('backdropPress=false;'));
 function fixture(){const listeners=new Map();let closeCount=0;const detail={open:true,getBoundingClientRect:()=>({left:0,right:393,top:200,bottom:600}),addEventListener:(k,f)=>listeners.set(k,f),close(){this.open=false;closeCount++}};vm.runInNewContext(handler,{detail});return {detail,emit:(k,target,x,y)=>listeners.get(k)?.({target,clientX:x,clientY:y}),count:()=>closeCount};}
 for(const [x,y] of [[10,20],[390,700]]){const f=fixture();f.emit('pointerdown',f.detail,x,y);f.emit('click',f.detail,x,y);assert.equal(f.count(),1)}
 {const f=fixture();f.emit('pointerdown',f.detail,100,300);f.emit('click',f.detail,100,300);assert.equal(f.count(),0)}
 {const f=fixture();f.emit('pointerdown',{},100,300);f.emit('click',f.detail,100,100);assert.equal(f.count(),0)}
 {const f=fixture();f.emit('pointerdown',f.detail,100,100);f.emit('pointercancel',f.detail,100,100);f.emit('click',f.detail,100,100);assert.equal(f.count(),0)}
}
console.log('PASS mapped shared camera backdrop handlers: outside closes, content and drag/cancel stay open');
