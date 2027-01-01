'use strict';
// Source discovery only. No sensor traffic or playback. Read from the same
// capability provider as source authorization. Do not infer device identity
// from a display name, a similar signal or the number of exposed channels.
const {createHash}=require('node:crypto');
const {audioCapability}=require('./agent-availability.cjs');
const list=x=>Array.isArray(x)?x:[];
function inventory(state){
 const audio=audioCapability(state);
 const rows=list(audio.sources).filter(s=>s?.source&&s.status==='capture-report');
 const sources=rows.map(s=>{
   const x=s.native;
   const native=x&&Number.isFinite(x.sampleRate)&&Number.isInteger(x.channels)?
     {sampleRate:x.sampleRate,channels:x.channels,sampleFormat:x.sampleFormat,
       layout:x.layout,lastObservedAt:x.lastObservedAt}:undefined;
   return {source:s.source,kind:s.kind,status:s.status,callbackEndAt:s.callbackEndAt,
      callbackAgeMs:s.callbackAgeMs,nominalRetentionSeconds:s.nominalRetentionSeconds,
      ...(native?{native}:{}),clockTransformStatus:s.clockTransform?.status||'unknown'};
 });
 const result={sources,source:sources.some(s=>s.source===audio.source)?audio.source:undefined,
    ...(audio.archive?.nominalRetentionSeconds?{archive:{nominalRetentionSeconds:audio.archive.nominalRetentionSeconds,
       reportedAt:audio.archive.reportedAt}}:{}),
    basis:'Capture reports only. Check sense_history coverage for each requested interval. Native channels and processed versions can share an input. UTC delivery time does not synchronize capture.'};
 return {audio,result};
}
function relevant(tool,args,result){
 const audio=result?.frame?.audioCoverage;
 if(audio?.source&&audio.actualStartAt&&audio.actualEndAt)
   return {startAt:audio.actualStartAt,endAt:audio.actualEndAt};
 if(tool==='sense_history'&&!args.offset&&['sound-changes','sounds-like','native-samples'].includes(args.kind)){
   const interval=result?.window;
   if(interval?.startAt&&interval.endAt)return interval;
 }
}
function options(state,capabilities,tool,args,result){
 if(!capabilities.includes('sense_audio')||!capabilities.includes('sense_history'))return;
 const span=relevant(tool,args,result);
 if(!span||!(Date.parse(span.startAt)<Date.parse(span.endAt)))return;
 const {sources}=inventory(state).result;
 if(sources.length<2)return;
 const channels=sources.map(x=>({source:x.source,kind:x.kind,
   ...(x.native?{nativeRateHz:x.native.sampleRate,nativeChannels:x.native.channels}:{}),
   clockTransformStatus:x.clockTransformStatus})).sort((a,b)=>a.source.localeCompare(b.source));
 const id=createHash('sha256').update(JSON.stringify(['recording-options',channels])).digest('hex');
 // A capability stays addressable for historical queries even during a gap.
 // Changing report times cannot renew a stable source-set notice.
 const keys=channels.map(x=>x.source);
 const display=channels.map(x=>{
   const lastReportAt=sources.find(s=>s.source===x.source)?.callbackEndAt;
   return {...x,lastReportAt,...(Date.parse(lastReportAt)<Date.parse(span.startAt)?
      {reportEndsBeforeInterval:true}:{})};
 });
 return {kind:'opportunity',id,version:1,sources:keys,channels:display,
   summary:'If another recording could distinguish explanations, check coverage first. Report times are separate from stored coverage. A processed track can share a microphone with the original. Check gaps, sample lineage and clock uncertainty before linking events.',
   actions:[{tool:'sense_history',args:{kind:'coverage',sources:keys,timeRange:{startAt:span.startAt,endAt:span.endAt},
       ...(args.knownAt?{knownAt:args.knownAt}:{})}}]};
}
module.exports={inventory,options};
