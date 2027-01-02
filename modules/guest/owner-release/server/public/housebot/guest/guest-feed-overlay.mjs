import * as THREE from '/housebot/vendor/three.module.min.js';
// Transparent viewport-only virtual prop, never part of measured map geometry.
const inside=(r,x,y)=>r&&x>=r.left&&x<=r.right&&y>=r.top&&y<=r.bottom;
export function createShakeGesture({threshold}){
 let direction=0,anchor=null,turns=0,done=false;
 return {move(y,over){
  if(done)return false;
  if(!over){anchor=null;direction=turns=0;return false}
  if(anchor===null){anchor=y;return false}
  const delta=y-anchor;if(Math.abs(delta)<threshold)return false;
  const sign=Math.sign(delta);anchor=y;
  if(direction&&sign!==direction)turns++;
  direction=sign;
  if(turns<2)return false;done=true;return true;
 }};
}
export function mountGuestFeed({room,feed,active}){
 if(!room||typeof feed!=='function'||typeof active!=='function')return null;
 const layer=document.createElement('div'),button=document.createElement('button'),status=document.createElement('span');
 layer.className='guest-feed-overlay';layer.style.cssText='position:fixed;inset:0;z-index:25;pointer-events:none';
 button.type='button';button.className='guest-feed-grab';button.setAttribute('aria-label','Pick up fish food and shake it over the room');button.style.cssText='position:absolute;width:70px;height:96px;transform:translate(-50%,-50%);background:transparent;border:0;padding:0;pointer-events:auto;touch-action:none;color:transparent;cursor:grab';
 status.setAttribute('role','status');status.style.cssText='position:absolute;left:50%;bottom:12%;transform:translateX(-50%);background:#000c;color:white;border-radius:8px;padding:6px 10px;display:none';
 let renderer;
 try{renderer=new THREE.WebGLRenderer({alpha:true,antialias:true,powerPreference:'low-power'})}catch{return null}
 const canvas=renderer.domElement;canvas.style.cssText='position:absolute;inset:0;width:100%;height:100%;pointer-events:none';renderer.setClearColor(0,0);renderer.setPixelRatio(window.devicePixelRatio||1);
 layer.append(canvas,button,status);document.body.append(layer);
 const scene=new THREE.Scene(),camera=new THREE.OrthographicCamera(0,1,0,-1,.1,2000);camera.position.z=500;
 scene.add(new THREE.HemisphereLight(0xffffff,0x56637a,2.2));const light=new THREE.DirectionalLight(0xffffff,2.6);light.position.set(-80,120,150);scene.add(light);
 const jar=new THREE.Group(),cap=new THREE.Group();scene.add(jar);jar.add(cap);
 const material=(color,extra={})=>new THREE.MeshStandardMaterial({color,roughness:.42,...extra});
 function cylinder(r1,r2,h,y,mat,parent=jar){const mesh=new THREE.Mesh(new THREE.CylinderGeometry(r1,r2,h,32),mat);mesh.position.y=y;parent.add(mesh);return mesh}
 cylinder(22,20,54,-5,material(0x1a5cac));const neck=new THREE.Mesh(new THREE.CylinderGeometry(22.5,22.5,5,32,1,true),material(0xe6eef5));neck.position.y=24;jar.add(neck);cylinder(24,24,13,33,material(0xffc836),cap);
 const rim=new THREE.Mesh(new THREE.RingGeometry(15.5,22.5,32),material(0xe6eef5));rim.rotation.x=-Math.PI/2;rim.position.y=26.5;jar.add(rim);
 const interiorWall=new THREE.Mesh(new THREE.CylinderGeometry(15.5,15.5,3.9,32,1,true),material(0x3b4650,{side:THREE.DoubleSide,roughness:.82}));interiorWall.position.y=24.55;jar.add(interiorWall);
 const opening=new THREE.Mesh(new THREE.CircleGeometry(15.5,32),material(0x18212a,{roughness:.82}));opening.rotation.x=-Math.PI/2;opening.position.y=22.6;jar.add(opening);
 cylinder(21,20,4,-34,material(0x17355f));
 const label=document.createElement('canvas');label.width=1024;label.height=256;const ctx=label.getContext('2d');ctx.fillStyle='#f8f1dd';ctx.fillRect(0,0,1024,256);ctx.fillStyle='#0a397e';ctx.fillRect(0,0,1024,45);ctx.fillRect(0,211,1024,45);ctx.save();ctx.translate(256,0);ctx.fillStyle='#143965';ctx.font='bold 51px sans-serif';ctx.textAlign='center';ctx.fillText('FISH FOOD',256,100);ctx.fillStyle='#f49732';ctx.beginPath();ctx.ellipse(256,151,65,25,0,0,Math.PI*2);ctx.fill();ctx.beginPath();ctx.moveTo(196,151);ctx.lineTo(155,124);ctx.lineTo(155,178);ctx.closePath();ctx.fill();ctx.fillStyle='#17355f';ctx.beginPath();ctx.arc(287,145,5,0,Math.PI*2);ctx.fill();ctx.font='22px sans-serif';ctx.fillText('VIRTUAL FLAKES',256,197);ctx.restore();
 const texture=new THREE.CanvasTexture(label);texture.colorSpace=THREE.SRGBColorSpace;
 // One actual cylindrical UV surface. The seam is on the rear, artwork occupies the front half.
 const wrapGeometry=new THREE.CylinderGeometry(22.3,20.8,44,48,1,false,Math.PI);
 const labelWrap=new THREE.Mesh(wrapGeometry,[material(0xffffff,{map:texture}),material(0xf8f1dd),material(0xf8f1dd)]);labelWrap.position.y=-5;jar.add(labelWrap);
 for(let i=0;i<24;i++){const rib=new THREE.Mesh(new THREE.BoxGeometry(1.4,10,1.5),material(0xdca623));const a=i/24*Math.PI*2;rib.position.set(Math.cos(a)*24,33,Math.sin(a)*24);rib.rotation.y=-a;cap.add(rib)}
 const flakes=[],flakeGeo=new THREE.BoxGeometry(3,1,4),flakeMats=[0xe2a35e,0xf9d17b,0xb87337].map(c=>material(c));
 // A shallow, physically recessed handful of the same flakes, hidden by the seated lid.
 for(let i=0;i<23;i++){const angle=i*2.399963229728653,r=Math.sqrt((i+.5)/23)*12.4;const piece=new THREE.Mesh(flakeGeo,flakeMats[i%3]);piece.position.set(Math.cos(angle)*r,23.6+(i%3)*.36,Math.sin(angle)*r);piece.rotation.set((i%3-1)*.13,angle,.11*((i%5)-2));piece.scale.setScalar(.86+(i%4)*.08);jar.add(piece);}
 let closed=false,held=null,rest=null,frame=0,feedbackTimer=0,w=0,h=0,gesture=null,burst=null;
 const visibleRoom=()=>{if(!active()||!room.isConnected||!room.getClientRects().length||room.closest('[hidden]')||getComputedStyle(room).visibility!=='visible'||document.hidden)return null;const r=room.getBoundingClientRect(),left=Math.max(0,r.left),top=Math.max(0,r.top),right=Math.min(innerWidth,r.right),bottom=Math.min(innerHeight,r.bottom);return right>left&&bottom>top?{left,top,right,bottom}:null};
 const heldTilt=1.85,heldBounds=new THREE.Box3(),mouthLocal=new THREE.Vector3(0,26.8,0);
 jar.remove(cap);jar.rotation.set(.14,.35,heldTilt);jar.updateMatrixWorld(true);heldBounds.setFromObject(jar,true);const gripOffset={x:heldBounds.max.x,y:heldBounds.min.y};jar.add(cap);
 function place(x,y,tilt){jar.position.set(x,-y,0);jar.rotation.set(.14, .35,tilt);button.style.left=x+'px';button.style.top=y+'px';jar.visible=true;}
 function placeHeld(x,y){if(cap.parent===jar)jar.remove(cap);place(x-gripOffset.x,y+gripOffset.y,heldTilt);const mouth=mouthLocal.clone().applyEuler(jar.rotation).add(jar.position);return {x:mouth.x,y:-mouth.y};}
 function render(){if(closed)return;renderer.render(scene,camera)}
 function layout(){if(closed)return;if(w!==innerWidth||h!==innerHeight){w=innerWidth;h=innerHeight;renderer.setSize(w,h,false);camera.right=w;camera.bottom=-h;camera.updateProjectionMatrix()}
  const r=visibleRoom();if(!r){if(held)release();layer.hidden=true;return}layer.hidden=false;rest={x:r.right-44,y:r.bottom-54};if(!held)place(rest.x,rest.y,0);render();
 }
 const showRoomStatus=text=>room.dispatchEvent(new CustomEvent('housebot-room-status-override',{detail:text}));
 function flash(text){clearTimeout(feedbackTimer);status.textContent=text;status.style.display='block';feedbackTimer=setTimeout(()=>status.style.display='none',1500)}
 function particles(pt,r){for(let i=0;i<18;i++){const mesh=new THREE.Mesh(flakeGeo,flakeMats[i%3]);mesh.position.set(pt.x,-pt.y,4);scene.add(mesh);flakes.push({mesh,x:pt.x,y:pt.y,vx:-18-Math.random()*45,vy:Math.random()*25+30,age:0,bounds:r})}
  if(!frame){let last=performance.now();const animate=now=>{frame=0;const dt=Math.min((now-last)/1000,.05);last=now;for(let i=flakes.length-1;i>=0;i--){const f=flakes[i];f.age+=dt;f.x+=f.vx*dt;f.y+=f.vy*dt;f.vy+=100*dt;f.mesh.rotation.x+=dt*4;f.mesh.rotation.z+=dt*3;f.mesh.position.set(f.x,-f.y,4);if(f.age>1.1||!inside(f.bounds,f.x,f.y)){scene.remove(f.mesh);flakes.splice(i,1)}}render();if(flakes.length&&!closed)frame=requestAnimationFrame(animate)};frame=requestAnimationFrame(animate)}
 }
 async function dispense(pt,r,record){if(record.sent||!active())return;record.sent=true;try{const result=await feed();if(closed||!active())return;if(result?.fed===true){particles(pt,r);clearTimeout(feedbackTimer);status.textContent='';status.style.display='none';if(held!==null&&burst===record)showRoomStatus('Feeding complete')}else flash('Feed unavailable')}catch{if(!closed)flash('Feed unavailable')}}
 function release(){if(held!==null){try{button.releasePointerCapture(held)}catch{}}held=null;gesture=null;burst=null;showRoomStatus(null);button.style.cursor='grab';if(cap.parent!==jar)jar.add(cap);if(rest)place(rest.x,rest.y,0);render()}
 button.addEventListener('pointerdown',e=>{if(held!==null||!visibleRoom())return;e.preventDefault();held=e.pointerId;button.setPointerCapture(held);button.style.cursor='grabbing';gesture=createShakeGesture({threshold:14});burst={sent:false};showRoomStatus('Shake the flakes');placeHeld(e.clientX,e.clientY);render()});
 button.addEventListener('pointermove',e=>{if(held!==e.pointerId)return;const r=visibleRoom();if(!r){release();return}const mouth=placeHeld(e.clientX,e.clientY);if(gesture.move(e.clientY,inside(r,e.clientX,e.clientY)&&inside(r,mouth.x,mouth.y)))void dispense(mouth,r,burst);render()});
 for(const type of ['pointerup','pointercancel','lostpointercapture'])button.addEventListener(type,e=>{if(held===e.pointerId)release()});
 button.addEventListener('keydown',e=>{if(!['Enter',' '].includes(e.key)||e.repeat||held!==null)return;const r=visibleRoom();if(!r||!rest||!inside(r,rest.x,rest.y-26.8))return;e.preventDefault();void dispense({x:rest.x,y:rest.y-26.8},r,{sent:false})});
 const observer=new ResizeObserver(layout);observer.observe(room);window.addEventListener('resize',layout);window.addEventListener('scroll',layout,true);document.addEventListener('visibilitychange',layout);layout();
 return{layout,close(){if(closed)return;release();closed=true;observer.disconnect();window.removeEventListener('resize',layout);window.removeEventListener('scroll',layout,true);document.removeEventListener('visibilitychange',layout);cancelAnimationFrame(frame);clearTimeout(feedbackTimer);scene.traverse(o=>{o.geometry?.dispose();if(Array.isArray(o.material)){for(const m of o.material)m.dispose()}else o.material?.dispose()});flakeGeo.dispose();flakeMats.forEach(m=>m.dispose());texture.dispose();renderer.dispose();renderer.forceContextLoss();layer.remove()}};
}
