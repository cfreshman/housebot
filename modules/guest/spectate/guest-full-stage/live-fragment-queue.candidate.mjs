// Encoded live queue, metadata-only; never parse video pixels or drop partial units.
// Producer supplies complete units and independent-start witness from container flags.
export class LiveFragmentQueue {
 constructor({now=()=>performance.now(),maxBytes=8_000_000,maxAgeMs=1200,chunkBytes=1_400_000}={}){
  this.now=now;this.maxBytes=maxBytes;this.maxAgeMs=maxAgeMs;this.chunkBytes=chunkBytes;this.units=[];this.bytes=0;this.offset=0;this.skippedUnits=0;this.skippedBytes=0;this.resetNeeded=false
 }
 push(unit){
  if(!unit?.bytes?.length||!['init','media'].includes(unit.kind))throw Error('Invalid complete fragment');
  const x={...unit,at:this.now(),independent:unit.kind==='media'&&unit.independent===true};this.units.push(x);this.bytes+=x.bytes.length;
  this.trim();if(this.bytes>this.maxBytes)this.resetNeeded=true;
 }
 trim(){
  // An already partly served unit MUST finish. Initialization must always be kept.
  const first=this.units.findIndex((x,i)=>x.kind==='media'&&!(i===0&&this.offset));
  if(first<0)return;const age=this.now()-this.units[first].at;if(age<=this.maxAgeMs&&this.bytes<=this.maxBytes)return;
  let restart=-1;for(let i=first+1;i<this.units.length;i++)if(this.units[i].kind==='media'&&this.units[i].independent)restart=i;
  if(restart<0)return;
  const discarded=this.units.splice(first,restart-first);for(const u of discarded){this.bytes-=u.bytes.length;this.skippedUnits++;this.skippedBytes+=u.bytes.length}
 }
 pull(){
  this.trim();const x=this.units[0];if(!x)return {waiting:true};const end=Math.min(x.bytes.length,this.offset+this.chunkBytes),bytes=x.bytes.subarray(this.offset,end),complete=end===x.bytes.length;this.offset=end;this.bytes-=bytes.length;if(complete){this.units.shift();this.offset=0}
  return {kind:x.kind,codec:x.codec,mime:x.mime,bytes,complete,ageMs:this.now()-x.at}
 }
 stats(){const oldest=this.units.find(u=>u.kind==='media');return {queuedUnits:this.units.length,queuedBytes:this.bytes,oldestMediaAgeMs:oldest?this.now()-oldest.at:0,skippedUnits:this.skippedUnits,skippedBytes:this.skippedBytes,resetNeeded:this.resetNeeded}}
}

