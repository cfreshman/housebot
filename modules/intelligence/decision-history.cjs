'use strict';
// A decision's interpretation is inseparable from the question and selection.
// Compress repetition of acquisition and calibration metadata only. Keep the
// complete authenticated page, including all clips and clocks, in this client.
const size=x=>Buffer.byteLength(JSON.stringify(x));
function describeFrame(frame){
 if(!frame||typeof frame!=='object')return;
 const {source,mode,sha256,parentSha256,observedAt,height,width,lensEpoch,
   sourceFrameWidth,sourceFrameHeight,annotated,presentationMode,timeBasis,sources}=frame;
 const objectBearing=require('./object-bearing.cjs').bearing(frame);
 const region=frame.region;
 const t=frame.audioCoverage;
 const views=frame.views;
 const sequence=Array.isArray(views)&&views.length>0;
 const video=sequence&&(frame.videoCoverage||source==='local-clip'||views.some(v=>v.frameIndex!==undefined));
 let coverage;
 if(video){
   const bySource=new Map();
   for(const v of views){
     if(!v?.source||!v.observedAt)return;
     const c=bySource.get(v.source)||{source:v.source,frames:0,firstAt:v.observedAt,lastAt:v.observedAt};
     c.frames++;
     if(Date.parse(v.observedAt)<Date.parse(c.firstAt))c.firstAt=v.observedAt;
     if(Date.parse(v.observedAt)>Date.parse(c.lastAt))c.lastAt=v.observedAt;
     bySource.set(v.source,c);
   }
   coverage=[...bySource.values()];
 }
 return {source,sources,mode,presentationMode,observedAt,timeBasis,width,height,sha256,parentSha256,sourceFrameWidth,sourceFrameHeight,
   ...(region?{region:region.normalized??region}:{}),lensEpoch,annotated,
   ...(objectBearing?{alignment:objectBearing.status==='optically-aligned-image'?'registered':'unresolved',objectBearing}:{}),
   ...(video?{sampledVideo:coverage}:sequence?{views:views.map(describeFrame)}:{}),
   ...(t?{sampledAudio:{source:t.source,startAt:t.actualStartAt,endAt:t.actualEndAt,sampleCount:t.sampleCount,sha256:t.sha256}}:{})};
}
function project(view,pages,bound,authorized,args){
 if(!pages?.keep||view?.status!=='ok'||!view.observations?.length)return;
 const required=new Set(bound);
 const inputs=[],index=new Map();
 const observations=[];
 for(const obs of view.observations){
   const {frame,answer,observedAt,receivedAt,question,id,kind,model,wireQuestionSha256,citedBy}=obs;
   if(!id||!frame||!question||!answer)return;
   const components=frame.views?.length?frame.views:[frame];
   const scope=new Set(components.map(v=>v.source));
   if(frame.audioCoverage?.source)scope.add(frame.audioCoverage.source);
   for(const camera of frame.sources||[])scope.add(camera);
   if(!scope.size||[...scope].some(s=>!s||!authorized.includes(s)))return;
   for(const s of scope)required.add(s);
   // Only identical frame documents share an input number. Matching words
   // or pixel coordinates cannot combine separate exposures or crops.
   const key=JSON.stringify(frame);
   if(!index.has(key)){
     const info=describeFrame(frame);
     if(!info)return;
     index.set(key,inputs.length);inputs.push(info);
   }
   observations.push({id,inputIndex:index.get(key),observedAt,receivedAt,kind,model,
     question,answer,wireQuestionSha256,citedBy});
 }
 const compact={...view,detail:'brief',inputs,observations,
   interpretation:'inputIndex selects a historical input above. Video entries give sample spans with possible gaps. Use get_knowledge with fullRead for this exact response including clocks, frame selections, geometry and acquisition details.'};
 if(size(compact)+160>=size(view))return;
 const sources=[...required];
 compact.fullRead=pages.keep('get_knowledge',JSON.stringify(view),sources,args&&pages.reopen?.('get_knowledge',args,view));
 return {compact,sources};
}
module.exports={project};
