'use strict';
// The Python workspace owns immutable artifacts. These adapters exchange opaque
// references and semantic descriptors only. They never open an image by path.
const {execFile}=require('node:child_process');
const exec=require('node:util').promisify(execFile);
const {resolve,dirname}=require('node:path');
const {existsSync}=require('node:fs');
const {audioCapability}=require('./agent-availability.cjs');
const hash=z=>z.string().regex(/^[a-f0-9]{64}$/);
const one=z=>({senseRequestId:hash(z).optional(),artifactId:hash(z).optional(),geometryId:hash(z).optional()});
const format=z=>z.enum(['original','overlay','crop','map','structured']).optional();
const time=z=>z.string().datetime({offset:true}).optional();
const page=z=>({limit:z.number().int().positive().optional(),offset:z.number().int().nonnegative().optional(),
                 knownAt:time(z),asof:time(z)});
const roles=z=>z.enum(['depicts','audible-content','supports','contradicts','context','possible-emitter']);
const selectorCount=r=>[r.senseRequestId,r.artifactId,r.geometryId].filter(Boolean).length;
const invalid=(message,reason)=>Object.assign(Error(message),{code:'HOUSEBOT_REFERENCE_INPUT',...(reason?{reason}:{})});
function references(z,{allowRegion=false}={}){
 const region=allowRegion?{region:z.array(z.number().min(0).max(1)).length(4).optional()
   .describe('For one original image artifactId, crop these normalized parent-image bounds on the exact retained exposure. Use format crop or omit format.') }:{};
 return z.array(z.object({...one(z),format:format(z),...region}).strict()).min(1).optional()
   .describe('Order preserved. Use one senseRequestId, artifactId or geometryId per item. Original measurements and overlays differ. An unavailable sample is never replaced with a new one.');
}
function validate(v){
 if(!v.references)return;
 if(v.references.some(x=>selectorCount(x)!==1))throw invalid('Choose exactly one reference ID in each entry.');
 if(v.references.some(x=>x.region&&(!x.artifactId||x.format&&x.format!=='crop'||
    x.region[0]>=x.region[2]||x.region[1]>=x.region[3])))
    throw invalid('A reference crop needs one original image artifactId, increasing bounds and format crop or omitted format.');
 if([v.source,v.sources,v.images,v.video,v.region,v.worldRegion,v.timeRange,v.microphone].some(Boolean))
    throw invalid('Use references for previously recorded inputs. Use live source or time selection in a separate request.');
}
function script(cfg){return resolve(dirname(cfg.describeSceneScript),'sensory_workspace.py')}
function linksScript(cfg){return resolve(dirname(cfg.knowledgeProposalScript||cfg.knowledgeDb),'claim_artifacts.py')}
function grant(cfg){
 const cameras=Array.isArray(cfg.authorizedSources)?cfg.authorizedSources:[];
 const audio=cfg.describeSceneScript&&audioCapability(cfg.state);
 const mics=audio?.sources?.filter(x=>x.status==='capture-report'&&x.source).map(x=>x.source)??(audio?.source?[audio.source]:[]);
 return [...new Set([...cameras,...mics])];
}
function environment(cfg){
 return {...process.env,HOUSEBOT_APPEARANCE_SUPPORT:'1',HOUSEBOT_CATALOG_METHODS:(require('./spatial-pin-tool.cjs').catalogMethods||[]).join(','),HOUSEBOT_KNOWLEDGE_ACTOR_CONTEXT:JSON.stringify(cfg.actorContext??null),
   HOUSEBOT_DECISION_ACTOR_CONTEXT:JSON.stringify(cfg.actorContext??null),
   HOUSEBOT_STATE:cfg.state,HOUSEBOT_ALLOWED_SOURCES:JSON.stringify(grant(cfg)),PYTHONIOENCODING:'utf-8'};
}
function definitions(z){
 const query={name:'sense_reference',description:'Look up an existing measurement or derived artifact with its acquisition source, coordinate frame, observation time, availability and links. Choose one selector. An entity lookup retrieves associated observations. For recorded judgments use the request ID for the group or an artifact ID for one item. Later judgments may be summarized alongside the first page. No new capture.',
  schema:{...one(z),entityId:z.string().min(1).optional(),format:format(z),...page(z)}};
 const segment={name:'sense_segment',description:'For instance masks choose a camera with an optional normalized crop or an exact visual reference. Use method libreyolo-instances for an independent Apache-2.0 generic object mask proposal from the released LibreYOLO26n-seg model on the local M1 CPU, based on the same exact source or image reference. Proposed classes can disagree with default instances. For unfamiliar items use method box-regions with an existing Box geometryId or artifactId. This groups similar pixels within that box without a model, class, identity or depth claim.',
  schema:{...one(z),method:z.enum(['instances','libreyolo-instances','box-regions']).optional(),source:z.string().min(1).optional(),region:z.array(z.number().min(0).max(1)).length(4).optional()
  .describe('Left, top, right, bottom in normalized image coordinates.')}};
 const limits=z.array(z.number().finite()).length(2).optional().describe('Omit for automatic scale; supply ordered minimum and maximum in axis units.');
 const graph={name:'sense_graph',description:'Render recorded sensory metrics as graphs to use as decision or vision-model inputs. Omit series to discover available metrics. Choose one or more signals, sources, interval, bins, plot and optional axis limits. Audio supports RMS, peak, waveform, spectrogram, spectrum and band energy on authorized raw or speaker-cancelled microphone streams. Historical archive intervals up to seven days are supported when recording was enabled; actual archive coverage grows from capture start. Camera-frame brightness/change uses retained sampled frames; pose and coverage history and recorded visible/estimated occupancy are separate. Gaps are missing data. Returns artifact IDs; pass as references to ask_decision or describe_scene, not as text-only IDs.',schema:{
 series:z.array(z.object({metric:z.enum(['audio_rms','audio_peak','audio_waveform','audio_spectrogram','audio_spectrum','audio_band_energy','camera_brightness','camera_scene_change','camera_pose_count','camera_alignment_shift','camera_alignment_inliers','camera_inference_latency','camera_receiver_queue_age','visible_people','occupancy_estimate','coverage']),source:z.string().min(1).optional(),plot:z.enum(['line','points','step','bar']).optional(),frequencyRangeHz:limits,xLimits:limits,yLimits:limits,colorLimitsDb:limits}).strict()).min(1).max(6).optional(),
 timeRange:z.object({durationSeconds:z.number().min(1).max(604800).optional(),startAt:time(z),endAt:time(z)}).strict().optional(),bins:z.number().int().min(16).max(1200).optional()}};
 const timeline={name:'sense_timeline',description:'Compare original sampled images with pose observations and selected microphone samples. Give a senseRequestId or image, video or audio artifactId. With a video or images, cameras filters recorded views. The default is all selected views. A microphone is optional. For an audio interval, cameras requests separate timestamped pose streams. Read full measurements with sense_reference by the returned artifactId. No capture or new inference.',schema:{senseRequestId:hash(z).optional(),artifactId:hash(z).optional(),cameras:z.array(z.string().min(1)).optional()}};
 const change={name:'sense_change',description:'Compare an original image artifactId with two earlier looks from the same registered camera. Earlier IDs optional, in time order. Uses the shared region, then separates repeated, returned, new and variable appearance. Pass cropReference to compare three actual patches while retained. No new capture or identity claim.',schema:{artifactId:hash(z),earlierImageIds:z.array(hash(z)).length(2).optional(),regionIndex:z.number().int().nonnegative().optional()}};
 const history={name:'sense_history',description:'Find existing evidence by time or reference. coverage shows original observation times, stored evidence, live and archived sample-index coverage and gaps. samples returns independent retained 16k audio and camera clips with original replay references; native-samples returns paginated original native PCM artifact metadata for calibrated acoustic analysis (sample clock and actual rate retained), including up to seven days of available archive; it verifies selected media, not an unobserved interval. time-union superimposes the brightest RGB channels across retained camera frames as a lossless image per camera and raster. Pass original to vision or decision. Follow nextPage until completeWindow. together returns a single reference per shared window across cameras and sound. frame-step uses a patch-history result artifactId to inspect the recorded frames between its two boundary samples. cross-view finds recorded shoulder and hip comparisons across cameras, with original images and conditional 3D estimates. visual-changes finds changed image regions with later measured support. sound-changes ranks physical transitions. sounds-like finds non-overlapping sound examples. looks-like locates visual details in other retained pictures. patch-history finds when a specific area changed using exampleArtifactId or one camera and region. Use earlierWindow for longer periods. Both use exampleArtifactId. object-mask-propagation uses the official local EfficientTAM model on one retained video artifactId and one exact original mask exampleArtifactId in that clip. Returns predicted masks at existing source-clock exposures, with optional agreement against prior ByteTrack detector masks; no new capture, detection, identity or geometry. object-tracks runs released ByteTrack on one exact retained video artifactId from samples; returns image-space generic object mask associations across actual source-clock frames, with local clip track IDs and no world identity or unsampled path. sound-events classifies one exact retained audio artifactId with YAMNet and returns the source-window time support and label scores, not inferred onset or duration. Use optional soundLabels for specific released class names. Existing results are reused. semantic-features uses the released ConceptGraphs padded-box feature function with local OpenAI CLIP ViT-B/32 on one exact generic object mask artifactId. Returns candidate text-label cosine similarities, not probabilities or physical identity. transcript runs local Moonshine ASR on one exact audio or sound-change artifactId and returns the derived speech hypothesis and original evidence reference. No speaker identity or source attribution. acoustic-localization analyzes selected nativeArtifactIds with independently calibrated physical capture clocks, producing relative arrival hypotheses and metric position only with qualified microphone geometry. No new capture. Use nextPage for more. Choose a timeRange, an artifactId or a senseRequestId. Default last 30 seconds. Add marginSeconds around a point.',schema:{
   kind:z.enum(['coverage','samples','native-samples','acoustic-localization','time-union','together','cross-view','frame-step','sound-changes','visual-changes','sounds-like','looks-like','patch-history','transcript','object-tracks','object-mask-propagation','semantic-features','sound-events']).optional(),nativeArtifactIds:z.array(hash(z)).min(2).max(64).optional().describe('For acoustic-localization, select exact retained native-audio IDs from native-samples. No new capture.'),soundLabels:z.array(z.string().min(1)).min(1).optional().describe('For sound-events choose released YAMNet class names; default returns each supported window\'s top five scores.'),semanticLabels:z.array(z.string().min(1)).min(1).optional().describe('For semantic-features compare explicit text labels against one exact generic object mask; default is its detector label.'),exampleArtifactId:hash(z).optional().describe('Use one exact original mask seed for object-mask-propagation. Use an image, Box, mask or patch for looks-like or patch-history. Use audio or sound-change for sounds-like. By default search the rolling hour.'),region:z.array(z.number().min(0).max(1)).length(4).optional().describe('With one camera, normalized left,top,right,bottom for visual-changes, patch-history or time-union.'),frameSet:z.enum(['sampled','native']).optional().describe('For time-union. All sampled camera pictures by default, or every decoded native transport picture where available.'),unionCursor:hash(z).optional(),sources:z.array(z.string().min(1)).min(1).optional(),
   timeRange:z.object({at:time(z),startAt:time(z),endAt:time(z),durationSeconds:z.number().finite().positive().optional()}).strict().optional(),
   artifactId:hash(z).optional(),senseRequestId:hash(z).optional(),marginSeconds:z.number().finite().nonnegative().optional(),
   offset:z.number().int().nonnegative().optional(),limit:z.number().int().positive().optional(),knownAt:time(z),sequenceSha256:hash(z).optional(),
   allPatches:z.boolean().optional().describe('For visual-changes, include overlapping observations instead of grouping by the strongest region.'),
   allPeaks:z.boolean().optional().describe('Include all detected sound changes instead of spacing the strongest local peaks.')}};
 return {query,segment,graph,timeline,change,history};
}
function linkSchema(z){
 return z.array(z.object({artifactId:hash(z),evidenceId:hash(z).optional(),role:roles(z),targetAssertionId:hash(z).optional()}).strict())
   .min(1).optional().describe('Link specific artifacts of the cited evidence to this hypothesis. A recording source is distinct from a possible emitter. For contradicts include an exact targetAssertionId.');
}
async function call(cfg,operation,input,{signal,execute=exec}={}){
 const lookup=operation==='sense_reference',links=operation==='artifact-links',graph=operation==='sense_graph',timeline=operation==='sense_timeline',history=operation==='sense_history';
 const args={...input};
 const permitted=grant(cfg);
 if(operation==='sense_segment'&&args.method==='box-regions'&&(args.source||args.region||args.senseRequestId||Number(!!args.artifactId)+Number(!!args.geometryId)!==1))throw invalid('Choose one original Box geometryId or artifactId for color grouping.');
 if(history){
   if(args.kind==='acoustic-localization'&&(!args.nativeArtifactIds||args.artifactId||args.senseRequestId||args.timeRange||args.exampleArtifactId))throw invalid('Select exact native audio artifact IDs.');
   if(args.kind!=='acoustic-localization'&&args.nativeArtifactIds)throw invalid('Native artifact IDs need acoustic-localization.');
   if(args.soundLabels&&args.kind!=='sound-events')throw invalid('Sound labels need sound-events.');
   if(args.semanticLabels&&args.kind!=='semantic-features')throw invalid('Semantic labels need semantic-features.');
   if(['sounds-like','looks-like'].includes(args.kind)&&(!args.exampleArtifactId||args.artifactId||args.senseRequestId))throw invalid('Use exampleArtifactId and optional timeRange for the search.');
   if(!['sounds-like','looks-like','patch-history','object-mask-propagation'].includes(args.kind)&&args.exampleArtifactId)throw invalid('Choose a search method or mask propagation for an example.');
   if(args.kind==='object-mask-propagation'&&(!args.artifactId||!args.exampleArtifactId||args.senseRequestId||args.timeRange))throw invalid('Choose one retained video and one exact original mask seed.');
   const count=Number(!!args.artifactId)+Number(!!args.senseRequestId)+Number(!!args.timeRange);
   if(count>1)throw invalid('Choose one time interval or reference.');
   if(args.sources?.some(s=>!permitted.includes(s)))throw invalid('Requested sensor outside the authorized sources.');
   args.operation=operation;
 }else if(timeline){
   if(Number(!!args.senseRequestId)+Number(!!args.artifactId)!==1)throw invalid('Select one original request or artifact.');
   for(const s of args.cameras??[])if(!cfg.authorizedSources?.includes(s))throw invalid('Select authorized cameras only.');
   args.operation=operation;
 }else if(graph){args.operation=operation;for(const series of args.series??[]){if(series.source&&!permitted.includes(series.source))throw invalid('Selected source outside current source list.');for(const field of ['xLimits','yLimits','colorLimitsDb','frequencyRangeHz']){const v=series[field];if(v&&v[0]>=v[1])throw invalid('Axis or frequency limits must be ordered.')}}}
 else if(!links){
   if(selectorCount(args)+Number(!!(lookup?args.entityId:args.source))!==1)
     throw invalid(lookup?'Choose exactly one request, artifact, geometry or entity ID.':'Choose one camera or one exact image reference.');
   if(args.source&&!cfg.authorizedSources?.includes(args.source))throw invalid('The selected camera is outside the current source list.');
   if(args.region&&(args.region[0]>=args.region[2]||args.region[1]>=args.region[3]))throw invalid('Crop edges must enclose a region.');
   args.operation=operation;
 }else{
   const allowed=['kind','detail','entityId','senseRequestId','artifactId','assertionId','evidenceId','source','includeCorrected','targetAssertionId','role','limit','offset','asof','knownAt'];
   if(Object.keys(args).some(k=>!allowed.includes(k)))throw invalid('For artifact-links use an ID, role or time and page fields.');
   delete args.detail;
 }
 const command=['-B',links?linksScript(cfg):script(cfg),'--db',cfg.knowledgeDb];
 if(!links)command.push('--state',cfg.state,'--allowed-sources',JSON.stringify(lookup||graph||timeline||history?permitted:cfg.authorizedSources??[]));
 command.push('--args',JSON.stringify(args));
 let reply;
 try{
  const {stdout}=await execute(cfg.python,command,{windowsHide:true,timeout:operation==='sense_segment'?1800000:(graph||history)?180000:30000,maxBuffer:Infinity,signal,env:environment(cfg)});
  reply=require('./evidence-json.cjs').read(stdout);
  if(history&&args.kind==='native-samples'&&Array.isArray(reply.result)&&reply.result.length){
    reply.clockNote='Large integers use exact decimal strings. Compare native sample counters within the same source and stream epoch. Receiver UTC indexes delivery. Host UTC is estimated. Neither establishes physical synchronization.';
  }
 }catch(e){
  if(signal?.aborted)throw e;
  let reason;try{reason=JSON.parse(e.stdout).code}catch{}
  if(typeof reason!=='string'||!/^[a-zA-Z0-9_-]{1,80}$/.test(reason))reason=e.killed?'deadline':'lookup-failed';
  return {status:'unavailable',code:reason,operation,note:'The request did not return evidence. No replacement sample was requested.'};
 }
 const used=receiptSources(reply);
 if(used.some(s=>!permitted.includes(s)))throw invalid('A source for this reference is no longer available.');
 return reply;
}
function linkSources(result){
 const rows=Array.isArray(result?.result)?result.result:[];
 return [...new Set([result,...rows].flatMap(r=>[r,r?.assertion,r?.relation,r?.observation])
   .flatMap(r=>Array.isArray(r?.artifactLinks)?r.artifactLinks:[])
   .flatMap(x=>x.sources||[x.source]).filter(s=>typeof s==='string'&&s))];
}
function receiptSources(result){
 const r=result?.sensoryReceipt||result||{};
 const list=v=>Array.isArray(v)?v:[];
 return [...new Set([...linkSources(result),...list(r.sources),...list(r.observations).map(x=>x.source),
       ...list(r.result).flatMap(x=>list(x.sources))].filter(s=>typeof s==='string'&&s))];
}
function ready(cfg){return !!cfg.describeSceneScript&&existsSync(script(cfg))}
function attach(tools,z,cfg){
 const {query,segment,graph,timeline,change,history}=definitions(z);
 if(!ready(cfg))return;
 tools.push([query,true,(_z,args,c,o)=>call(c,query.name,args,o)]);
 if(existsSync(resolve(dirname(cfg.describeSceneScript),'frame_timeline.py')))tools.push([timeline,false,(_z,args,c,o)=>call(c,timeline.name,args,o)]);
 if(existsSync(resolve(dirname(cfg.describeSceneScript),'appearance_memory.py')))tools.push([change,false,(_z,args,c,o)=>call(c,change.name,args,o)]);
 if(existsSync(resolve(dirname(cfg.describeSceneScript),'history_sensor.py')))tools.push([history,false,(_z,args,c,o)=>call(c,history.name,args,o)]);
 tools.push([segment,false,(_z,args,c,o)=>call(c,segment.name,args,o)]);
 if(existsSync(resolve(dirname(cfg.describeSceneScript),'sense_graph.py')))tools.push([graph,false,(_z,args,c,o)=>call(c,graph.name,args,o)]);
 for(const [def] of tools){
   if(def.name==='describe_scene'||def.name==='ask_decision'&&cfg.provider==='systemone-native'){
     def.schema.references=references(z,{allowRegion:def.name==='ask_decision'});
     def.description+=' Reuse a retained observation via references instead of asking for a new camera frame. A reference selects recorded media or state. Bare IDs in text do not do this.';
     if(def.name==='ask_decision')def.description+=' To disambiguate candidates in different areas of the same retained image, use its original image artifactId with a normalized region in each reference. Send a single crop when only its visible area should count. Use several crops for a comparison and identify them by imageIndex. Coordinates mentioned in the question do not crop the input.';
   }
   if(def.name==='propose_knowledge'&&existsSync(linksScript(cfg)))def.schema.artifactLinks=linkSchema(z);
 }
 const read=tools.find(t=>t[0].name==='get_knowledge')?.[0];
 if(read&&existsSync(linksScript(cfg))){
    read.schema.kind=z.enum([...read.schema.kind.unwrap().options,'artifact-links']).optional();
    Object.assign(read.schema,{senseRequestId:hash(z).optional(),artifactId:hash(z).optional(),role:roles(z).optional(),targetAssertionId:hash(z).optional()});
    read.description+=' Kind artifact-links finds the separately asserted links for an artifactId, entityId, assertionId, evidenceId, role, or targetAssertionId.';
 }
}
module.exports={linkSources,references,validate,definitions,call,attach,linkSchema,environment,grant,receiptSources,ready,invalid};
