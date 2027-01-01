// Bounded work-conserving owner dispatch. One FIFO per grant/resource;
// room asset reads cannot block live map or any camera lane.
export function createWorkPool({capacity=8,execute,onError=()=>{}}){
 if(!Number.isInteger(capacity)||capacity<2||capacity>12)throw Error('invalid capacity');
 let active=0;const tails=new Map(),running=new Set();
 function lane(j){if(j.op==='map.live.read')return JSON.stringify([j.grantId,j.resource,j.action==='asset-chunk'||j.action==='asset-manifest'?'asset':'map']);return JSON.stringify([j.grantId,j.resource])}
 function dispatch(j){if(active>=capacity)throw Error('work pool full');const key=lane(j),previous=tails.get(key)||Promise.resolve();active++;
 const task=previous.then(()=>execute(j)).catch(e=>onError(e,j));tails.set(key,task);running.add(task);
 task.finally(()=>{active--;running.delete(task);if(tails.get(key)===task)tails.delete(key)}).catch(()=>{});return task}
 return {get size(){return active},get free(){return capacity-active},dispatch,async changed(){if(running.size)await Promise.race(running)},async drained(){await Promise.allSettled([...running])}}
}

