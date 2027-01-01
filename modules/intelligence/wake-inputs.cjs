/* One instance in each scheduled MCP client. Compare actual delivered inputs.
 * A second prompt can intentionally ask a different question of the same data.
 * Never infer that different hashes are independent events or nonoverlapping.
 */
const digest=value=>typeof value==='string'&&/^[a-f0-9]{64}$/i.test(value);
const clock=value=>typeof value==='string'&&Number.isFinite(Date.parse(value));
function inputLedger(){
 const inputs=new Map();
 let incomplete=0;
 function observe(frame){
  const here=new Set(),reused=new Set();
  function add(type,source,start,end,hash,...detail){
   if(!source||!clock(start)||!clock(end)||!digest(hash)){incomplete++;return}
   const key=JSON.stringify([type,source,start,end,hash,...detail]);
   if(here.has(key))return;
   here.add(key);
   if(inputs.has(key))reused.add(key);
   else inputs.set(key,{type,source,start,end});
  }
  const audio=frame?.audioCoverage;
  if(audio?.actualStartAt&&audio?.actualEndAt){
   add('audio',audio.source,audio.actualStartAt,audio.actualEndAt,audio.sha256,
       audio.sampleCount,audio.sampleRate,audio.channels);
  }
  const views=Array.isArray(frame?.views)?frame.views:(!audio&&frame?[frame]:[]);
  for(const v of views){
   add('image',v?.source,v?.observedAt,v?.observedAt,v?.sha256,v?.region);
  }
  if(!audio&&!views.length)incomplete++;
  const counts={image:0,audio:0},sources=new Set();
  for(const {type,source} of inputs.values()){
   counts[type]++;
   sources.add(source);
  }
  return {distinctImages:counts.image,distinctAudioWindows:counts.audio,sources:[...sources],
      thisResponseIdentified:here.size,alreadyReturnedOnClient:reused.size,
      ...(incomplete?{unidentified:incomplete}:{}),
      basis:'Input counts by source, time and digest on this client. Different crops or windows can overlap. Multiple interpretations can share one input.'};
 }
 function latestImages(){
  const latest=new Map();
  for(const {type,source,end} of inputs.values())if(type==='image'&&(!latest.has(source)||Date.parse(end)>Date.parse(latest.get(source))))latest.set(source,end);
  return latest;
 }
 return {observe,latestImages};
}
module.exports={inputLedger};
