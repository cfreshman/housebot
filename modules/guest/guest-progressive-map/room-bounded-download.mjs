/** One per-room semaphore, limit two total including preview. Existing authorization is per chunk. */
export function createRoomRequestBudget(limit=2){
 if(!Number.isInteger(limit)||limit<1||limit>2)throw Error('Invalid room download budget')
 let active=0;const wait=[];let closed=false
 const drain=()=>{while(!closed&&active<limit&&wait.length){active++;wait.shift().resolve()}}
 return {async run(fn){if(closed)throw Error('Room closed');await new Promise((resolve,reject)=>{wait.push({resolve,reject});drain()});try{if(closed)throw Error('Room closed');return await fn()}finally{active--;drain()}},close(){closed=true;while(wait.length)wait.shift().reject(Error('Room closed'))},get active(){return active}}
}
/** No unbounded promises or prefetch; fixed two workers filling only the exact manifest output. */
export async function orderedRoomDownload({asset,workers=2,request,onProgress=()=>{},active=()=>true}){
 if(!Number.isSafeInteger(asset.size)||asset.size<=0||!Number.isSafeInteger(asset.chunkBytes)||asset.chunkBytes<=0||workers<1||workers>2)throw Error('Manifest invalid')
 const bytes=new Uint8Array(asset.size);let next=0,done=0,failed=null
 const work=async()=>{while(active()&&!failed){const offset=next;next+=asset.chunkBytes;if(offset>=asset.size)return;try{const b=await request(offset);if(!active())throw Error('Room cancelled');if(!(b instanceof Uint8Array)||b.length!==Math.min(asset.chunkBytes,asset.size-offset))throw Error('Range incomplete');bytes.set(b,offset);done+=b.length;onProgress(done,asset.size)}catch(e){failed=e;throw e}}}
 const result=await Promise.allSettled(Array.from({length:workers},work));if(failed)throw failed;if(!active()||done!==asset.size||result.some(x=>x.status==='rejected'))throw Error('Room download incomplete');return bytes
}
