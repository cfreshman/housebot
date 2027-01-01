/** Reacquire only a failed accepted base source; retain room authorization.
 * No queued/replayed PCM. Failed/backpressured frames are dropped; new
 * source gets only the next fresh offered frame.
 */
export async function createRecoveringBaseVoice({active,open,receipt=()=>{},clock=Date.now,retryMs=750}){
 if(typeof active!=='function'||typeof open!=='function'||!active())throw Error('Accepted active base voice required');
 let source=null,pending=null,ended=false,lastRetry=-Infinity;
 async function connect(){
  const next=await open();
  if(!active()||ended){next.end();throw Error('Accepted base voice ended')}
  source=next;
 }
 await connect();
 function recover(){
  if(ended||!active()||pending||clock()-lastRetry<retryMs)return;
  lastRetry=clock();receipt('base-native-recovering',{reason:source?.failure?.()??'unavailable'});
  source?.end();source=null;
  pending=connect().then(()=>{if(active()&&!ended)receipt('base-native-recovered')}).catch(()=>{if(active()&&!ended)receipt('base-native-retry')}).finally(()=>{pending=null});
 }
 return {offer(meta,pcm){
  if(ended||!active())return false;
  if(!source?.active()){recover();return false}
  const accepted=source.offer(meta,pcm);
  if(!accepted&&!source.active())recover();
  return accepted;
 },end(){if(ended)return;ended=true;source?.end();source=null},status:()=>({active:!!source?.active(),recovering:!!pending,ended})}
}
