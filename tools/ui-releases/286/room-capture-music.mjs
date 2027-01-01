// Use the existing authenticated owner Home music request. No separate player or transport.
const sourceKey=s=>s.source==='spotify'?s.id:s.source==='webcast'?s.stationId:s.source==='radio'?s.radioUrl:null;
const snapshot=s=>({generation:s?.generation,source:s?.source,key:s&&sourceKey(s),volume:s?.volume,position:s?.source==='spotify'?s.position:null,repeat:s?.repeat,shuffle:s?.shuffle});
const same=(a,b)=>Object.keys(a).every(k=>Object.is(a[k],b[k]));
export function createCaptureMusicLease(request){
 let held=null,pending=null;
 const status=()=>request('home.music',{action:'status'});
 return {
  async pause(acoustic){
   if(!acoustic)return {state:'not-needed'};
   if(held||pending)return {state:'already-owned'};
   if(typeof request!=='function')return {state:'unavailable'};
   pending=(async()=>{const before=await status();if(before?.state!=='playing')return {state:'already-quiet'};
    if(!before.controls?.pause||!before.controls?.play||!sourceKey(before))return {state:'unavailable'};
    const paused=await request('home.music',{action:'pause',source:before.source});
    if(paused?.state!=='paused'||paused.source!==before.source||sourceKey(paused)!==sourceKey(before))return {state:'unconfirmed'};
    held=snapshot(paused);return {state:'paused'};
   })();try{return await pending}catch{return {state:'unavailable'}}finally{pending=null}
  },
  async restore(){
   if(pending)await pending.catch(()=>{});
   const token=held;held=null;if(!token)return {state:'not-owned'};
   try{const now=await status();if(now?.state!=='paused'||!same(token,snapshot(now)))return {state:'user-changed'};
    if(!now.controls?.play)return {state:'unavailable'};
    const resumed=await request('home.music',{action:'play'});return {state:resumed?.state==='playing'&&resumed.source===token.source&&sourceKey(resumed)===token.key?'restored':'unconfirmed'};
   }catch{return {state:'unavailable'}}
  }
 };
}
