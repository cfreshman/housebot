import {createHash} from 'node:crypto';
const digest=s=>createHash('sha256').update(s).digest('hex');
const one=(s,a,b)=>{if(s.split(a).length!==2)throw Error('Review exact camera recovery point '+a.slice(0,60));return s.replace(a,()=>b)};
const check=(s,expected)=>{if(digest(s)!==expected)throw Error('Review exact release252 camera preimage');return s.replaceAll('\r\n','\n')};
export function recoverNativeVideo(s){
 s=check(s,'541b8c08979e625aa6db5dbee76e153b82451e4af97a71610060ca0f537b293a');
 s=one(s,'Video disconnected|Video recovery needed|Video startup unavailable','Video disconnected|Video recovery needed|Video startup unavailable|Video live-edge recovery needed');
 s=one(s,"if(lateFrames>=2){try{onClearFrame()}catch{}void close('Video live-edge recovery needed');return}","if(lateFrames>=2){void close('Video live-edge recovery needed');return}");
 return one(s,'const validTrack=()=>!stopped&&active()','const validTrack=()=>!stopped&&!reconnecting&&active()');
}
export function recoverSharedVideo(s,next='2027.01.01.253'){
 s=check(s,'59cc8067e3a9cc18a3546357bd5e732725157399c61d159aef78c2d0074c67e4');
 s=one(s,'/housebot/native-camera-playback-249.mjs','/housebot/native-camera-playback-'+next.split('.').at(-1)+'.mjs');
 s=one(s,'||Date.now()-e.at>8000','');s=one(s,'&&Date.now()-t.frameAt<=8000','');
 s=one(s,"if(text==='Video connected'){played();return}","if(text==='Video connected'){return} /* Only the authenticated presented-frame callback can mark native video live. */");
 s=one(s,"onFreeze:()=>{if(current()){rememberFrame(t);markTile(t,'Reconnecting')}}","onFreeze:()=>{if(current())markTile(t,'Reconnecting')}");
 s=one(s,"if(holder.transport!=='native')rememberFrame(t);markTile(t,'Reconnecting secure camera')","markTile(t,'Reconnecting secure camera')");
 return one(s,"style.href='/housebot/shared-room-camera.css?v=2027.01.01.251'","style.href='/housebot/shared-room-camera.css?v="+next+"'");
}
export function recoverVideoCSS(s){
 s=check(s,'dc30fc99e6e678489b7763d25c9c7fa53b1a09cd34207db28da6b99142f9f39f');
 return one(s,':host .camera-media canvas[data-stale] {animation:hb-camera-hold 3s ease-in 5s both}',':host .camera-media canvas[data-stale] {animation:none;opacity:1}');
}
export function recoveryImport(s,next='2027.01.01.253'){return one(s,'shared-room-camera.mjs?v=2027.01.01.251','shared-room-camera.mjs?v='+next)}
export function recoveryEntry(s,asset,next='2027.01.01.253'){return one(s,asset+'?v=2027.01.01.251',asset+'?v='+next)}
