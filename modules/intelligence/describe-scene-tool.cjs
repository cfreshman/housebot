const {execFile}=require('node:child_process'),{promisify}=require('node:util');
const exec=promisify(execFile);
const {appendFileSync}=require('node:fs');const {dirname,join}=require('node:path');
function diag(cfg,stage,error,shape){try{appendFileSync(join(dirname(cfg.describeSceneScript),'describe-scene-cjs-status.jsonl'),JSON.stringify({at:Date.now(),stage,error:typeof error==='string'?error:null,actorContext:cfg.actorContext??null,shape})+'\n')}catch{}}
function definition(z){return {name:'describe_scene',description:'Use the configured local LFM3 vision model to discover directly visible objects and scene relationships in a fresh authorized full camera image, normalized crop, or worldRegion target point plus surrounding radius in the scanned 3D reconstruction of the physical room. For worldRegion only authorized optically reverified cameras whose calibrated images contain the projected target center supply surrounding crops; possible obstruction is unknown. These are independent labeled images in one local request, not montage or synchronized exposure. It is an open-ended local description, not typed confidence or verified identity/depth. Results with exact time/source are stored as proposed text evidence in shared knowledge; no raw image returned or externally uploaded. For precise confirmation use typed ask_decision. For current stills use source or sources. A list selects one image per camera before inference and answers separately. A local crop needs one camera. Use focusBySource to direct separate questions to named inputs. A microphone needs timeRange. For a short local audio/video observation supply timeRange (trailing durationSeconds 1–10 ending now, or startAt/endAt ISO with offset), optionally multiple sources or microphone:true. Source images are timestamped samples, not necessarily continuous video; actual clip coverage, gaps, and supported local model modalities are returned. Video-only uses the configured local vision model; audio-only or combined uses the configured local Omni model. Actual model and coverage are returned. No raw media externally uploaded.',schema:{source:z.string().min(1).max(120).optional(),sources:z.array(z.string().min(1).max(120)).min(1).optional(),microphone:z.boolean().optional(),audioSource:z.string().min(1).max(64).optional().describe('Select raw or echo-cancelled room microphone. Requires microphone:true. Cleaned source has explicit gaps when cancellation could not be established.'),timeRange:z.object({startAt:z.string().datetime({offset:true}).optional(),endAt:z.string().datetime({offset:true}).optional(),durationSeconds:z.number().min(1).max(10).optional(),grouping:z.enum(['joint','by-source']).optional().describe('Explicit multi-camera video defaults to by-source for a separate answer per camera. Choose joint for a comparison. Combined audio and video or worldRegion defaults to joint. By-source also separates the independent microphone.')}).strict().optional(),worldRegion:z.object({point:z.array(z.number().finite()).length(3),radius:z.number().finite().positive()}).strict().optional(),region:z.array(z.number().min(0).max(1)).length(4).optional(),focus:z.string().min(1).max(400).optional(),focusBySource:z.record(z.string().min(1),z.string().min(1).max(400)).optional().describe('For current stills, retained references or a timeRange, give different tasks keyed by selected camera or microphone ID. Each task replaces focus for that input. Other inputs get focus. Implies by-source.')}}}
async function query(z,args,cfg,{signal,execute=exec}={}){
 let stage='validate';try{
 const refs=require('./sensory-tools.cjs');
 const v=z.object({...definition(z).schema,references:refs.references(z)}).strict().parse(args);
 refs.validate(v);if(v.audioSource!==undefined&&!refs.grant(cfg).includes(v.audioSource))throw Error('Unknown authorized microphone source.');if(v.audioSource!==undefined&&!v.microphone)throw Error('audioSource requires microphone:true.');
 if(v.focusBySource!==undefined){
  // A retained selection names artifacts, rather than listing live cameras.
  // Check the caller grant here. The reference resolver checks the exact
  // selected source set before any provider call, including stored clips.
  const chosen=new Set(v.references?refs.grant(cfg):v.worldRegion?(cfg.authorizedSources??[]):(v.sources??(v.source?[v.source]:[])))
  if(v.microphone)chosen.add(v.audioSource??'pc-mic')
  const names=Object.keys(v.focusBySource)
  if(v.timeRange?.grouping==='joint'||!names.length||names.some(k=>!chosen.has(k)||!v.focusBySource[k].trim()))
   throw Error('Use focusBySource with selected sources in by-source mode.')
 }
 if(v.timeRange){
  const t=v.timeRange,duration=t.durationSeconds!==undefined,exact=t.startAt!==undefined&&t.endAt!==undefined;
  if(duration?(t.startAt!==undefined||t.endAt!==undefined):(!exact||Date.parse(t.endAt)-Date.parse(t.startAt)<1000||Date.parse(t.endAt)-Date.parse(t.startAt)>10000))throw Error('Use durationSeconds or exact startAt/endAt spanning 1–10 seconds.');
  if(v.source!==undefined&&v.sources!==undefined)throw Error('Choose source or sources.');
  const sources=v.sources??(v.source!==undefined?[v.source]:[]);
  if(new Set(sources).size!==sources.length||sources.some(s=>!cfg.authorizedSources?.includes(s)))throw Error('Unknown or duplicate authorized camera.');
  if(v.worldRegion&&(v.region!==undefined||sources.length))throw Error('Choose worldRegion or explicit source/region.');
  if(v.worldRegion&&!cfg.authorizedSources?.length)throw Error('No authorized cameras.');
  if(!v.worldRegion&&!sources.length&&!v.microphone)throw Error('Choose camera or microphone.');
  if(v.region&&sources.length!==1)throw Error('An image-local normalized crop requires one camera; use worldRegion for multi-camera geometry.');
 }else{
  if(v.microphone===true)throw Error('Microphone input requires timeRange.');
  if(v.source!==undefined&&v.sources!==undefined)throw Error('Choose source or sources.');
  if(v.sources){
   if(v.worldRegion)throw Error('Choose worldRegion or explicit source/region.');
   if(new Set(v.sources).size!==v.sources.length||v.sources.some(name=>!cfg.authorizedSources?.includes(name)))throw Error('Unknown or duplicate authorized camera.');
   if(v.region&&v.sources.length!==1)throw Error('An image-local normalized crop requires one camera; use worldRegion for multi-camera geometry.');
  }else if(v.worldRegion){if(v.source!==undefined||v.region!==undefined)throw Error('Choose worldRegion or source/region.');if(!cfg.authorizedSources?.length)throw Error('No authorized cameras.')}else if(!v.references&&!cfg.authorizedSources?.includes(v.source))throw Error('Unknown authorized camera.');
 }
 if(v.region&&(v.region[0]>=v.region[2]||v.region[1]>=v.region[3]))throw Error('Ordered crop required.');
 if(!cfg.python||!cfg.state||!cfg.knowledgeDb||!cfg.describeSceneScript)throw Error('Local scene description not configured.');
 stage='subprocess'; const {stdout}=await execute(cfg.python,['-B',cfg.describeSceneScript,'--state',cfg.state,'--db',cfg.knowledgeDb,'--args',JSON.stringify(v),'--authorized-sources',JSON.stringify(cfg.authorizedSources)],{windowsHide:true,timeout:v.timeRange||v.sources?.length>1||v.focusBySource?1800000:210000,maxBuffer:Infinity,signal,env:refs.environment(cfg)});
 stage='result';const r=JSON.parse(stdout);if(r.status==='unavailable'&&(v.references||r.code==='local-vision-admission-unavailable'))return r;if(v.timeRange&&r.status==='unavailable'){
   diag(cfg,'clip-unavailable',typeof r.code==='string'?r.code:null)
   if(r.code==='clip-camera-interval-expired'&&v.timeRange.startAt&&v.timeRange.endAt&&
      !v.worldRegion&&cfg.knowledgeV2Script&&cfg.knowledgeDb){
     const sources=v.sources??(v.source?[v.source]:[])
     const {queryKnowledge}=require('./decision-tool.cjs')
     const {historyForInterval}=require('./historical-video.cjs')
     const lookups=[]
     for(const source of sources){
       if(!cfg.authorizedSources?.includes(source))continue
       const old=await historyForInterval(source,v.timeRange.startAt,v.timeRange.endAt,
          filters=>queryKnowledge(z,filters,cfg,{signal,execute}),signal)
       lookups.push({source,search:old.historicalSearch,
                     matchingDescriptions:old.historicalDescriptionsWithMatchingEndpoints??[]})
     }
     if(lookups.length)return {...r,newVideoObservation:false,historicalReferences:lookups,
       historyNote:'Historical descriptions only. Matching camera and endpoint times do not establish the same crop or unseen activity. No new judgment was made.'}
   }
   return r
 }if(r.status!=='model_hypothesis'||!r.frame||!r.evidenceId)throw Error('Local scene description unavailable.');diag(cfg,'complete',null);return r;
 }catch(error){
  if(error?.code==='HOUSEBOT_REFERENCE_INPUT')throw error;
  if(stage==='validate'){
   const known=new Set(['Use focusBySource with selected sources in by-source mode.','Use durationSeconds or exact startAt/endAt spanning 1-10 seconds.','Choose source or sources.','Unknown or duplicate authorized camera.','Choose worldRegion or explicit source/region.','No authorized cameras.','Choose camera or microphone.','An image-local normalized crop requires one camera; use worldRegion for multi-camera geometry.','Microphone input requires timeRange.','Choose worldRegion or source/region.','Unknown authorized camera.','Ordered crop required.','Local scene description not configured.']);
   const detail=known.has(error?.message)?error.message:'Request does not match the describe_scene schema. Check source, sources, region, worldRegion, timeRange and focus against the tool definition.';
   // Log request shape only. Never store free text, unapproved camera names or raw input.
   const shape={single:typeof args?.source==='string',cameraCount:Array.isArray(args?.sources)?args.sources.length:undefined,
    world:!!args?.worldRegion,crop:!!args?.region,interval:!!args?.timeRange,joint:args?.timeRange?.grouping==='joint',
    microphone:args?.microphone===true,focusCount:args?.focusBySource?Object.keys(args.focusBySource).length:0};
   diag(cfg,stage,detail,shape);throw Object.assign(new Error(detail),{code:'HOUSEBOT_SCENE_VALIDATION'});
  }
  diag(cfg,stage,error?.name??'Error');throw error;
 }
}
function audioDefinition(z){return {name:'sense_audio',description:'Listen to a selected raw or echo-cancelled microphone clip from the immediate one-hour ring or available local seven-day archive using the local Omni multimodal model. Recording only covers time since collection began; use sense_history coverage for actual bounds. Provide timeRange with durationSeconds for recent audio, or startAt and endAt for a past interval (1-10 seconds). Optionally focus on what you want to discover. Returns meaningful sound descriptions and actual timestamped coverage from Omni, not classifier labels. No audio classifier is involved. Select a microphone source from sense_capabilities; pc-mic-echo-cancelled is the same hardware mic after speaker echo cancellation. Remote microphones are independent input sources. Gaps may occur.',schema:{source:z.string().min(1).max(64).optional(),timeRange:z.object({startAt:z.string().datetime({offset:true}).optional(),endAt:z.string().datetime({offset:true}).optional(),durationSeconds:z.number().min(1).max(10).optional()}).strict().optional(),focus:z.string().min(1).max(400).optional()}}}
function queryAudio(z,args,cfg,options){const v=z.object(audioDefinition(z).schema).strict().parse(args);return query(z,{microphone:true,...(v.source?{audioSource:v.source}:{}),timeRange:v.timeRange??{durationSeconds:8},...(v.focus?{focus:v.focus}:{})},cfg,options)}
module.exports={definition,query,audioDefinition,queryAudio};
