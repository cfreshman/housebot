// Use the existing authenticated owner Home music request. No separate player or transport.
const sourceKey=s=>s.source==='spotify'?s.id:s.source==='webcast'?s.stationId:s.source==='radio'?s.radioUrl:null;
const snapshot=s=>({generation:s?.generation,source:s?.source,key:s&&sourceKey(s),volume:s?.volume,position:s?.source==='spotify'?s.position:null,repeat:s?.repeat,shuffle:s?.shuffle});
const same=(a,b)=>Object.keys(a).every(k=>Object.is(a[k],b[k]));
const sameMedia=(a,b)=>a?.source===b?.source&&sourceKey(a)===sourceKey(b)&&a.volume===b.volume;
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
export function createCaptureMusicLease(request,{wait=delay,attempts=16}={}){
 let held=null,pending=null;
 const status=()=>request('home.music',{action:'status'});
 async function confirm(ack,before,want){
  let state=ack;
  for(let i=0;i<=attempts;i++){
   if(state?.state===want&&sameMedia(state,before))return state;
   if(state?.source&&state.source!==before.source||state?.volume!=null&&state.volume!==before.volume||state?.state!=='loading'&&state&&sourceKey(state)&&sourceKey(state)!==sourceKey(before))return null;
   if(i===attempts)break;await wait(400);state=await status();
  }
  return null;
 }
 return {
  async pause(acoustic){
   if(!acoustic)return {state:'not-needed'};
   if(held||pending)return {state:'already-owned'};
   if(typeof request!=='function')return {state:'unavailable'};
   pending=(async()=>{const before=await status();if(['paused','stopped'].includes(before?.state))return {state:'already-quiet'};
    if(before?.state!=='playing'||!before.controls?.pause||!sourceKey(before))return {state:'unavailable'};
    const ack=await request('home.music',{action:'pause',source:before.source});
    const paused=await confirm(ack,before,'paused');if(!paused)return {state:'unconfirmed'};
    held=snapshot(paused);return {state:'paused'};
   })();try{return await pending}catch{return {state:'unavailable'}}finally{pending=null}
  },
  async restore(){
   if(pending)await pending.catch(()=>{});
   const token=held;held=null;if(!token)return {state:'not-owned'};
   try{const now=await status();if(now?.state!=='paused'||!same(token,snapshot(now)))return {state:'user-changed'};
    if(!now.controls?.play)return {state:'unavailable'};
    const ack=await request('home.music',{action:'play'}),resumed=await confirm(ack,now,'playing');return {state:resumed?'restored':'unconfirmed'};
   }catch{return {state:'unavailable'}}
  }
 };
}
