export const installed=matchMedia('(display-mode: standalone)').matches||navigator.standalone===true;
// Pure geometry helper allows regression tests for a retained undersized
// standalone viewport, keyboard, pinch, ordinary Safari and split-screen iPad.
export function ownerViewportGeometry({innerHeight:ih,innerWidth:iw,layoutHeight:lh,visualHeight:vh,visualTop:vt=0,scale=1,screenWidth:sw,screenHeight:sh,standalone=false,phone=false,editing=false,nativeTop=0}){
 const valid=(x)=>Number.isFinite(x)&&x>0;
 const layout=Math.max(...[ih,lh].filter(valid),0),visual=valid(vh)?vh:layout,top=Number.isFinite(vt)?Math.max(0,vt):0,visualBottom=top+visual;
 const normalScale=Math.abs(scale-1)<.02,keyboard=editing&&layout-visualBottom>80,fullPhone=standalone&&phone&&normalScale&&!keyboard&&valid(sw)&&valid(sh)&&Math.abs(iw-sw)<3;
 if(fullPhone){const missing=Math.max(0,sh-visualBottom);const letterbox=nativeTop>0&&Math.abs(missing-nativeTop)<4;return {top,height:visual,bottomOverlap:Math.max(0,layout-visualBottom,letterbox?missing:0),fullPhone:true,letterbox}}
 return {top,height:visual,bottomOverlap:Math.max(0,layout-visualBottom),fullPhone:false};
}
let viewportInstalled=false;
export function installOwnerViewport(){
 if(viewportInstalled)return;viewportInstalled=true;const root=document.documentElement,vv=window.visualViewport,phone=/iPhone|iPod/.test(navigator.userAgent);
 const sync=()=>{const e=document.activeElement,editing=!!e&&(e.isContentEditable||e.matches?.('input,textarea,select'));const g=ownerViewportGeometry({innerHeight:window.innerHeight,innerWidth:window.innerWidth,layoutHeight:root.clientHeight,visualHeight:vv?.height,visualTop:vv?.offsetTop,scale:vv?.scale??1,screenWidth:window.screen.width,screenHeight:window.screen.height,standalone:installed,phone,editing,nativeTop:parseFloat(getComputedStyle(root).getPropertyValue('--hb-native-safe-top'))||0});
 if(g.height>0){root.style.setProperty('--hb-viewport-top',g.top+'px');root.style.setProperty('--hb-viewport-height',g.height+'px');root.style.setProperty('--hb-viewport-bottom','auto');root.style.setProperty('--hb-viewport-bottom-overlap',g.bottomOverlap+'px');root.dataset.hbStandalonePhone=String(g.fullPhone)}};
 const later=()=>{sync();requestAnimationFrame(sync);setTimeout(sync,250)};
 for(const name of ['resize','orientationchange','pageshow','focusin','focusout'])window.addEventListener(name,later,{passive:true});
 vv?.addEventListener('resize',sync,{passive:true});vv?.addEventListener('scroll',sync,{passive:true});document.addEventListener('visibilitychange',()=>{if(!document.hidden)later()});later();
}
export function installShell(){const help=document.getElementById('installHousebot');if(help)help.hidden=installed||!(/iPhone|iPad|iPod/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1));installOwnerViewport();if('serviceWorker' in navigator)navigator.serviceWorker.register('/housebot/worker.js?v=2026.12.30.history1',{scope:'/housebot/',updateViaCache:'none'}).then(r=>r.update()).catch(()=>{})}
export function initialView(){const requested=new URLSearchParams(location.search).get('view'),valid=['room','cameras','stats','knowledge','history','settings','world','hooks','research','ipad'];if(valid.includes(requested))return requested;try{const remembered=localStorage.getItem('housebot:view');if(valid.includes(remembered))return remembered}catch{}return 'room'}
export function rememberView(view){try{localStorage.setItem('housebot:view',view)}catch{}}

