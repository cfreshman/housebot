const ID=/^browser-[a-f0-9]{24}$/;
const kinds=new Set(['live','stale','registered-no-media']);
const deny=()=>{throw Object.assign(Error('Invalid registered camera catalog'),{status:403})};
// Trusted complete snapshots, supplied only by the existing authenticated owner.
// Static native/map/kiosk capabilities remain fixed. No invitation/grant mutation.
export function createRegisteredCameraCatalog(staticCaps,{clock=Date.now}={}){
 const fixed=staticCaps.filter(c=>!(c.op==='camera.live.read'&&ID.test(c.resource))).map(c=>Object.freeze({...c}));
 const byOwner=new Map();
 function replace(owner,rows){
  if(typeof owner!=='string'||!owner||!Array.isArray(rows)||rows.length+fixed.length>64)deny();
  const seen=new Set(),next=[];
  for(const row of rows){
   if(!row||Object.keys(row).some(k=>!['resource','label','status','observedAt'].includes(k))||!ID.test(row.resource)||seen.has(row.resource)||typeof row.label!=='string'||!row.label.trim()||row.label.length>120||!kinds.has(row.status)||row.observedAt!==null&&(!Number.isFinite(row.observedAt)||row.observedAt>clock()+1000))deny();
   seen.add(row.resource);next.push(Object.freeze({op:'camera.live.read',resource:row.resource,label:row.label,status:row.status,observedAt:row.observedAt}));
  }
  byOwner.set(owner,next);
 }
 function capabilities(owner){return [...fixed,...(byOwner.get(owner)||[])].map(({op,resource,label})=>({op,resource,label}))}
 function status(owner){return (byOwner.get(owner)||[]).map(row=>({...row,status:row.status==='live'&&(row.observedAt===null||clock()-row.observedAt>5000)?'stale':row.status}))}
 return {replace,capabilities,status,has:(owner,op,resource)=>capabilities(owner).some(c=>c.op===op&&c.resource===resource)};
}