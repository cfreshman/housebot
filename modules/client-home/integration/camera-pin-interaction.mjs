// Shared owner/guest map pin taps. The visual overlay remains pointer-transparent so
// the established orbit/zoom controls receive all pointer input normally.
export function bindCameraPinTaps(container,{overlay,eligible,open,tolerance=9,hitPadding=12}){
 const active=new Set();let press=null,disposed=false;
 const hit=(x,y)=>{let best=null,score=Infinity;for(const pin of overlay.querySelectorAll('[data-camera-pin]')){const id=pin.getAttribute('data-camera-pin');if(!id||!eligible(id))continue;for(const target of pin.querySelectorAll('[data-camera-pin-target]')){const r=target.getBoundingClientRect();if(!r.width||!r.height)continue;const dx=Math.max(r.left-x,0,x-r.right),dy=Math.max(r.top-y,0,y-r.bottom),dist=Math.hypot(dx,dy);if(dist>hitPadding)continue;const s=dist+Math.hypot(x-(r.left+r.right)/2,y-(r.top+r.bottom)/2)*.001;if(s<score){score=s;best=id}}}return best};
 const down=e=>{if(disposed)return;active.add(e.pointerId);if(active.size!==1||e.button!==0||e.isPrimary===false){press=null;return}const id=hit(e.clientX,e.clientY);press=id?{id,pointerId:e.pointerId,x:e.clientX,y:e.clientY,at:performance.now()}:null};
 const move=e=>{if(press?.pointerId===e.pointerId&&Math.hypot(e.clientX-press.x,e.clientY-press.y)>tolerance)press=null};
 const cancel=e=>{active.delete(e.pointerId);if(press?.pointerId===e.pointerId)press=null};
 const up=e=>{const p=press;cancel(e);if(!p||p.pointerId!==e.pointerId||active.size||performance.now()-p.at>800||Math.hypot(e.clientX-p.x,e.clientY-p.y)>tolerance||!eligible(p.id)||hit(e.clientX,e.clientY)!==p.id)return;queueMicrotask(()=>{if(!disposed&&eligible(p.id)&&container.isConnected!==false)open(p.id)})};
 const handlers={pointerdown:down,pointermove:move,pointerup:up,pointercancel:cancel,lostpointercapture:cancel};for(const [name,fn] of Object.entries(handlers))container.addEventListener(name,fn,{capture:true});
 return ()=>{disposed=true;press=null;active.clear();for(const [name,fn] of Object.entries(handlers))container.removeEventListener(name,fn,{capture:true})};
}