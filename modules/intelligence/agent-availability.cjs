/* Read only the authenticated installation's capture status. A buffer report is
 * not an interpretation and cannot establish coverage of any selected clip.
 * Keep microphone sources out of the list used to authorize camera arguments.
 */
const {readFileSync}=require('node:fs');
const {join}=require('node:path');

function readAudioCapability(state,file){
 const base={tool:'sense_audio',status:'metadata-unavailable',
    basis:'Capture timing only. No sound has been analyzed by this request. A returned clip gives its actual sample bounds and coverage.'};
 try{
  const info=JSON.parse(readFileSync(join(state,file),'utf8').replace(/^\uFEFF/,''));
  if(info?.schema!==1||typeof info.source!=='string'||!info.source.trim()||
    !Number.isFinite(info.observedAt)||!Number.isFinite(info.lastSuccessAt))return base;
  const at=Math.round(info.observedAt*1000),now=Date.now();
  return {...base,source:info.source,status:'capture-report',
     callbackEndAt:new Date(at).toISOString(),callbackAgeMs:now-at,liveStatus:now-at<=5000?'fresh':'stale',
     lastReportedSuccess:new Date(info.lastSuccessAt*1000).toISOString(),
     ...(info.rawAudioRetained===true&&Number.isFinite(info.audioRetentionSeconds)&&info.audioRetentionSeconds>0?
       {nominalRetentionSeconds:info.audioRetentionSeconds}: {})};
 }catch{return base}
}

function browserCapabilities(state){
 try{const cfg=JSON.parse(readFileSync(join(state,'browser-sensors.json'),'utf8'));return (cfg.sources??[]).filter(x=>/^browser-[0-9a-f]{24}$/.test(x.id)&&['camera','microphone','display','speaker'].includes(x.kind)).map(x=>{const t=Date.parse(x.lastReceivedAt||'');return {...x,source:x.id,status:Number.isFinite(t)?'capture-report':'registered-no-media',liveStatus:Number.isFinite(t)&&Date.now()-t<=5000?'fresh':'stale',callbackEndAt:Number.isFinite(t)?new Date(t).toISOString():null,position:'unknown until calibrated',...(x.kind==='microphone'&&x.formatVerified?{native:{sampleRate:x.sampleRate,channels:x.channels,sampleFormat:'f32le',layout:'interleaved',clockSynchronization:'unverified'}}:{})}})}catch{return []}
}

function audioCapability(state){
 const raw=readAudioCapability(state,'audio-events.json'),clean=readAudioCapability(state,'audio-events-clean.json');
 let remote=[];
 try{const cfg=JSON.parse(readFileSync(join(state,'remote-microphones.json'),'utf8').replace(/^\uFEFF/,''));remote=(cfg.sources??[]).filter(x=>x.kind==='microphone'&&typeof x.id==='string'&&/^[a-z][a-z0-9-]{0,63}$/.test(x.id)).map(x=>{
   const latest=readAudioCapability(state,'remote-audio-'+x.id+'.json');
   let native;
   try{const n=JSON.parse(readFileSync(join(state,'remote-native-'+x.id+'.json'),'utf8'));if(n.schema===1&&n.source===x.id)native={sampleRate:n.nativeSampleRate,channels:n.nativeChannels,sampleFormat:n.nativeSampleFormat,layout:n.nativeLayout,lastObservedAt:new Date(n.observedAt*1000).toISOString(),liveStatus:Date.now()-n.observedAt*1000<=5000?'fresh':'stale',estimatedBytesPerWeek:n.nativeEstimatedBytesPerWeek,elapsedSeconds:n.elapsedSeconds,basis:'Native capture frames, measured compression and received bytes; not a clock transform or source position.'}}catch{}
   return {...x,...latest,source:x.id,kind:'remote microphone',position:'unknown until calibrated',native: native??{status:'unavailable'}};
 });}catch{}
 let archive;
 try{const policy=JSON.parse(readFileSync(join(state,'historical-sensor-policy.json'),'utf8').replace(/^\uFEFF/,''));const status=JSON.parse(readFileSync(join(state,'historical-sensor-status.json'),'utf8').replace(/^\uFEFF/,''));if(policy.enabled===true&&policy.retentionSeconds===604800&&status.schema===1)archive={nominalRetentionSeconds:604800,reportedAt:new Date(status.at*1000).toISOString(),latestBySource:Object.fromEntries(Object.entries(status.sourceLatest??{}).filter(([id,v])=>['pc-mic','pc-mic-echo-cancelled'].includes(id)&&typeof v==='string')),basis:'Latest collector report only. Use sense_history coverage for actual retained intervals; history begins at capture start.'}}catch{}
 return {...raw,sources:[{...raw,source:'pc-mic',kind:'raw microphone'},{...clean,source:'pc-mic-echo-cancelled',kind:'speaker echo cancelled microphone'},...remote,...browserCapabilities(state).filter(x=>x.kind==='microphone')],...(archive?{archive}: {})};
}
module.exports={audioCapability,browserCapabilities};
