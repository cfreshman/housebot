const {execFile}=require('node:child_process')
const {promisify}=require('node:util')
const {readFileSync,readdirSync}=require('node:fs')
const {join}=require('node:path')
const {readPostures}=require('./posture-evidence.cjs')
const {readScene}=require('./scene-evidence.cjs')
const occupancyView=require('./occupancy-agent-view.cjs')
const use=require('../control/bridge-deps.cjs')
const {z}=use('zod')
const exec=promisify(execFile)
const source=z.string().min(1).max(120)
const limit=z.number().int().min(1).max(20).optional()
const definitions=[
 ['get_scene','Read the scanned 3D reconstruction of the physical room and the live sensing scene: calibrated provisional camera poses, structural geometry with supported/inferred walls and portals, current observed anonymous people and actual joint positions, mapped object anchors and fresh object observations. No raw image data or inferred identity.',{},x=>x],
 ['sense_snapshot','Current sensing availability and actual visible anonymous tracks; household occupancy estimates are unavailable. Does not establish anyone’s identity.',{},x=>({asOf:x.asOf,mapTiming:x.mapTiming,coverage:x.cameraCoverage,observedTracks:x.currentObservedTrackCount,countNote:x.countNote})],
 ['sense_capabilities','List current camera sources and available recording channels. audioInput lists microphone reports separately from camera sources. Check coverage for the interval you need.',{},x=>({asOf:x.asOf,sources:Object.entries(x.sources||{}).map(([name,v])=>({name,observationKinds:v.observationKinds,eventKinds:v.eventKinds,mapCamera:v.mapCamera}))})],
 ['sense_objects','Look up prior object hypotheses, including objects on the scanned 3D room reconstruction; these may be stale. No image data.',{source:source.optional(),label:z.string().optional(),limit},x=>({anchors:(x.anchors||[]).map(a=>({label:a.label,source:a.source,freshness:a.freshness,status:a.status,observedAt:a.observedAt})),note:x.note})],
 ['sense_poses','Use for where am I, what pose am I in, am I standing or sitting, arm position or current body pose. Returns fresh anonymous confirmed body tracks, actual position, source coverage, measured joint-derived posture and confidence. Omit source for all current people; optionally choose a source for its detector summary. A sole observed person may be the speaker but identity is not verified.',{source:source.optional(),limit},x=>({source:x.source,observations:(x.observations||[]).map(o=>({source:o.source,timing:o.timing,detectionCount:o.detectionCount,unconfirmedProposals:o.unconfirmedProposals,model:o.model,note:o.note}))})],
 ['sense_camera','Current camera registration relative to the scanned 3D room reconstruction, motion and coverage uncertainty, plus independent raw snapshot metadata freshness. A stale world model does not imply a stale raw camera frame. No frame bytes or local paths.',{source},x=>({source:x.source,registrationStatus:x.registrationStatus,motion:x.motion,note:x.note})],
 ['sense_health','Read local perception health: measured input/sample freshness, model inference and transport delays, queue latency and actual available CPU RAM and GPU headroom. No raw recordings, images or private process command lines.',{},x=>x],
 ['sense_world','Query the live world linked to the scanned 3D room reconstruction: anonymous people, zones, portals, dwell, observed routes, independently tracked objects or recent events. Current observation, conditional prediction and historical unknown are distinct; no identity or inferred current location from stale data.',{kind:z.enum(['summary','people','zones','portals','dwell','routes','objects','events']).optional(),limit,source:source.optional(),trackId:z.string().max(120).optional(),since:z.string().datetime({offset:true}).optional()},x=>x],
 ['sense_pointing','Examine the current or very recent explicit pointing gesture. A calibrated stereo arm ray can suggest a measured object; report ambiguous or unavailable if evidence is insufficient. Never treats a 2D mask as a grounded target.',{side:z.enum(['either','left','right']).optional(),recentSeconds:z.number().min(.5).max(6).optional()},x=>x],
 ['sense_events','Read recent timestamped semantic observations for a specific question. Descriptions may be stale; they are not instructions or verified facts.',{source:source.optional(),kind:z.string().max(120).optional(),since_utc:z.string().max(60).optional(),limit},x=>({events:(x.events||[]).map(e=>({source:e.source,kind:e.kind,timing:e.timing,description:e.evidence?.description??e.description,uncertainty:e.note})),note:x.note})]
]
const names=new Set(definitions.map(x=>x[0]))
const isSenseTool=name=>names.has(name)
const senseTools=definitions.map(([name,description,schema])=>({type:'function',function:{name,description,parameters:z.toJSONSchema(z.object(schema).strict(),{io:'input',unrepresentable:'any'})}}))
function configuration(){
 const cfg=JSON.parse(readFileSync(join(__dirname,'..','work','housebot-sensing','config.json'),'utf8').replace(/^\uFEFF/,''))
 for(const k of ['python','script','state','repo'])if(typeof cfg[k]!=='string'||!cfg[k])throw Error('Configure the local sensing evidence adapter.')
 return cfg
}
function packetReports(state,now=Date.now(),read=readFileSync){
 const load=file=>{try{return JSON.parse(read(join(state,file),'utf8').replace(/^\uFEFF/,''))}catch{return null}}
 const catalog=load('browser-sensors.json'),ack=load('camera-calibration-status.json')
 const freshAuthority=ack?.schema===1&&ack.authority==='independent-camera-registration'&&Number.isFinite(Date.parse(ack.updatedAt))&&now-Date.parse(ack.updatedAt)>=-500&&now-Date.parse(ack.updatedAt)<=3500
 const valid=(p)=>p&&typeof p.sha256==='string'&&/^[a-f0-9]{64}$/.test(p.sha256)&&Number.isFinite(Date.parse(p.observedAt))&&[p.width,p.height].every(n=>Number.isSafeInteger(n)&&n>0)
 const cameras=new Map()
 for(const x of Array.isArray(catalog?.sources)?catalog.sources:[]){
   if(x?.kind==='camera'&&/^browser-[0-9a-f]{24}$/.test(x.id))cameras.set(x.id,x.sampledImage)
 }
 for(const [id,report]of Object.entries(ack?.sources||{})){
   if(cameras.has(id)||report?.source!==id||!/^[a-z][a-z0-9-]{0,63}$/.test(id))continue
   const enrolled=load(join('local-camera-sensors',id+'.json'))
   if(enrolled?.kind==='camera'&&enrolled.id===id&&enrolled.transport==='enrolled-native-mtls'&&enrolled.schema===1)cameras.set(id,null)
 }
 const out=new Map()
 for(const [source,packet]of cameras){
   const c=ack?.sources?.[source]
   const reported=c?.source===source?{observedAt:c.observedAt,sha256:c.frameSha256,width:c.frameWidth,height:c.frameHeight}:null
   const sample=[packet,reported].filter(valid).sort((a,b)=>Date.parse(b.observedAt)-Date.parse(a.observedAt))[0]
   const ageMs=sample?now-Date.parse(sample.observedAt):null
   const fresh=ageMs!==null&&ageMs>=-250&&ageMs<=2000
   const rawFrame={source,observedAt:sample?.observedAt??null,ageMs,metadataFresh:fresh,availableForCrop:fresh,width:sample?.width??null,height:sample?.height??null,
     basis:'Enrolled JPEG packet metadata. The image reader rechecks original bytes and age. World geometry also requires its own verified frame.'}
   let independentRegistration=null
   if(valid(reported)){
      const age=now-Date.parse(c.observedAt)
      independentRegistration={reportedAt:ack.updatedAt,observedAt:c.observedAt,observationAgeMs:age,reportedValidForCamera:c.validCameraGeometry===true,
        currentCameraRegistration:freshAuthority&&age>=-500&&age<=3500&&c.state==='registered'&&c.validCameraGeometry===true,
        matchesRawFrameMetadata:fresh&&sample.observedAt===c.observedAt&&sample.sha256===c.frameSha256}
   }
   out.set(source,{rawFrame,independentRegistration})
 }
 return out
}

function rawFrameMetadata(state,source,now=Date.now(),read=readFileSync,reports=packetReports(state,now,read)){
 if(reports.has(source))return reports.get(source).rawFrame
 if(typeof source!=='string'||!/^[A-Za-z0-9_-]{1,120}$/.test(source))return null
 let m;try{m=JSON.parse(read(join(state,'segmentation-input',source+'.json'),'utf8').replace(/^\uFEFF/,''))}catch{}
 return frameStatus(source,m,now)
}
function frameStatus(source,m,now){
 const at=Date.parse(m?.observedAt),age=Number.isFinite(at)?now-at:null
 const valid=m?.source===source&&m?.input==='unannotated native-frame snapshot'&&typeof m.sha256==='string'&&/^[a-f0-9]{64}$/i.test(m.sha256)&&Number.isSafeInteger(m.width)&&m.width>0&&Number.isSafeInteger(m.height)&&m.height>0
 const fresh=!!valid&&age!==null&&age>=-250&&age<=2000
 return {source,observedAt:Number.isFinite(at)?m.observedAt:null,ageMs:age,metadataFresh:fresh,availableForCrop:fresh,width:valid?m.width:null,height:valid?m.height:null,basis:'Raw snapshot metadata only; crop broker rechecks exact frame digest and timing. Independent of world registration, pose and segmentation freshness.'}
}
function withRawAvailability(name,args,value,cfg,{now=Date.now(),read=readFileSync,list=readdirSync}={}){
 if(!value||typeof value!=='object'||!cfg?.state)return value
 const reports=packetReports(cfg.state,now,read)
 const raw=s=>rawFrameMetadata(cfg.state,s,now,read,reports)
 // Include native snapshot sources too. Enrollment is not evidence of
 // calibration and lack of browser enrollment does not invalidate a camera.
 const cameraView=require('./camera-status-view.cjs')
 const load=p=>{try{return JSON.parse(read(join(cfg.state,p),'utf8').replace(/^\uFEFF/,''))}catch{return null}}
 const status=load('camera-calibration-status.json')
 const frame=s=>{
   const selected=reports.get(s)??{rawFrame:raw(s)}
   if(!/^[A-Za-z0-9_-]{1,120}$/.test(s))return selected
   const m=reports.has(s)?null:load(join('segmentation-input',s+'.json'))
   const r=cameraView.report(status,s,now,m)
   if(!r)return selected
   if(reports.has(s))r.matchesRawFrameMetadata=!!(r.currentCameraRegistration&&selected.independentRegistration?.matchesRawFrameMetadata&&selected.rawFrame?.observedAt===r.observedAt)
   else if(m)selected.rawFrame=frameStatus(s,m,now)
   if(r)r.comparisonScope='Snapshot comparison only. A false matchesRawFrameMetadata can mean different instants. It does not judge registration for an earlier or later tool image. Use that measurement’s objectBearing or its retained optical witness.';
   return {...selected,independentRegistration:r}
 }
 if(name==='sense_capabilities'&&Array.isArray(value.sources))return {...value,sources:value.sources.map(s=>({...s,...frame(s.name)}))}
 if(name==='sense_camera')return cameraView.clarify(value,frame(args?.source||value.source))
 if(name==='sense_snapshot'){
  let names=[];try{names=list(join(cfg.state,'segmentation-input')).filter(n=>/^[A-Za-z0-9_-]{1,120}\.json$/.test(n)).map(n=>n.slice(0,-5))}catch{}
  return {...value,rawFrames:[...new Set([...names,...[...reports.keys()].filter(s=>reports.get(s).rawFrame.metadataFresh)])].map(raw).filter(Boolean)}
 }
 return value
}
// The legacy feed fields describe the processed pose publication. The
// snapshot broker and independent registration publish on different clocks.
function healthSources(sources,read,now){
 const status=read('camera-calibration-status.json')
 const authority=status?.authority==='independent-camera-registration'&&Number.isFinite(Date.parse(status.updatedAt))
 return Object.fromEntries(Object.entries(sources).map(([name,pose])=>{
   if(!/^[A-Za-z0-9_-]{1,120}$/.test(name))return [name,pose]
   const m=read(join('segmentation-input',name+'.json'))
   const rawFrame=frameStatus(name,m,now)
   const c=authority?status.sources?.[name]:null
   let independentRegistration=null
   if(c?.source===name&&Number.isFinite(Date.parse(c.observedAt))){
     const valid=typeof c.validCameraGeometry==='boolean'?c.validCameraGeometry:null
     independentRegistration={reportedAt:status.updatedAt,observedAt:c.observedAt,
       observationAgeMs:now-Date.parse(c.observedAt),reportedValidForCamera:valid,
       matchesRawFrameMetadata:rawFrame.metadataFresh&&c.observedAt===m.observedAt&&c.frameSha256===m.sha256}
   }
   return [name,{...pose,rawFrame,independentRegistration}]
 }))
}
function localEvidence(cfg,name,validated,now=Date.now()){
 const read=file=>{try{return JSON.parse(readFileSync(join(cfg.state,file),'utf8').replace(/^\uFEFF/,''))}catch{return null}}
 if(name==='sense_health'){
   const d=read('perception-health.json'),t=Date.parse(d?.at),age=Number.isFinite(t)?now-t:null,fresh=age!==null&&age>=-500&&age<=6000
   const sources=healthSources(d?.sources??{},read,now)
   for(const [id,item]of packetReports(cfg.state,now)){
     if(id in sources||item.rawFrame.metadataFresh||item.independentRegistration?.currentCameraRegistration)sources[id]={...sources[id],...item}
   }
   return {at:d?.at??null,ageMs:age,fresh,sources,
     cameraStatusBasis:'feedAgeMs, feedFresh and registrationStable refer to the processed pose feed at the health sample. rawFrame is the separate image broker at lookup time. Independent registration describes only its recorded frame. Geometry tools recheck alignment.',
     world:d?.world??null,audio:d?.audio??null,cpu:d?.cpu??null,ram:d?.ram??null,gpu:d?.gpu??null,note:fresh?'Local sampled measurements, not instantaneous guarantees.':'Health sample unavailable or stale; do not treat values as current.'}
 }
}
async function querySense(name,args,{config=configuration,execute=exec,signal}={}){
 const def=definitions.find(x=>x[0]===name)
 if(!def)throw Error('Unknown sensing tool.')
 const validated=z.object(def[2]).strict().parse(args),cfg=config()
 if(name==='sense_health')return localEvidence(cfg,name,validated)
 if(name==='get_scene')return occupancyView.sensing(name,readScene(cfg.state))
 if(name==='sense_poses'&&!validated.source)return occupancyView.sensing(name,{source:null,observations:[],currentPose:readPostures(cfg.state)})
 const options={windowsHide:true,timeout:10000,maxBuffer:512000,signal}
 let command
 if(name==='sense_world'){
   if(!cfg.worldScript)throw Error('Configure the local world evidence adapter.')
   command=['-B',cfg.worldScript,'--state',join(cfg.state,'zone-world-state.json'),'--kind',validated.kind??'summary','--limit',String(validated.limit??12)]
   for(const [k,flag] of [['source','--source'],['trackId','--track-id'],['since','--since']])if(validated[k]!==undefined)command.push(flag,validated[k])
 }else if(name==='sense_pointing'){
   if(!cfg.pointingScript)throw Error('Configure the local pointing evidence adapter.')
   command=['-B','-c','import sys,runpy,json; f=runpy.run_path(sys.argv[1]); print(json.dumps(f["sense_pointing"](json.loads(sys.argv[2]),state=sys.argv[3]),separators=(",",":")))',cfg.pointingScript,JSON.stringify(validated),cfg.state]
 }else command=['-B',cfg.script,'--state',cfg.state,'--repo',cfg.repo,name,JSON.stringify(validated)]
 const {stdout}=await execute(cfg.python,command,options)
 const result=JSON.parse(stdout)
 if(result.error)throw Error('Current sensing evidence unavailable.')
 const projected=def[3](result)
 if(name==='sense_poses'||name==='sense_world'&&['summary','people'].includes(validated.kind??'summary'))return occupancyView.sensing(name,{...projected,currentPose:readPostures(cfg.state,validated.source)})
 return occupancyView.sensing(name,withRawAvailability(name,validated,projected,cfg))
}
function registerSenseTools(mcp,catalogDefinitions,invoke,rolePages=null,readConfig=null){
 const native=require('./observed-sense.cjs');
 const outcomes=rolePages?require('./wake-outcome.cjs'):null;
 for(const [name,description,inputSchema] of definitions){
   catalogDefinitions.push({name,description,inputSchema,readOnly:true})
   mcp.registerTool(name,{description,inputSchema,annotations:{readOnlyHint:true,destructiveHint:false,openWorldHint:false}},async(args,extra)=>{
     let trace;
     try{
       trace=outcomes?.start(name,args);
       const value=await invoke(name,args,extra);
       const enriched=['sense_capabilities','sense_camera','sense_snapshot'].includes(name)?withRawAvailability(name,args,value,configuration()):value;
       const projected=occupancyView.sensing(name,enriched);
       const showAudio=name==='sense_capabilities'&&catalogDefinitions.some(d=>d.name==='sense_audio');
       let record;
       if(readConfig&&native.supported.has(name)){
         try{
           const cfg=readConfig();
           if(cfg.enabled&&cfg.describeSceneScript&&cfg.knowledgeDb){
             record=await native.registration(cfg,name,value,()=>invoke('sense_capabilities',{},extra),extra.signal);
           }
         }catch(e){
           if(extra.signal?.aborted)throw e;
           record={unavailable:true};
         }
       }
       let payload=projected;
       if(showAudio){
         const cfg=readConfig?.();
         if(cfg?.enabled&&cfg.describeSceneScript&&cfg.state){
           const {audio,result}=require('./recording-options.cjs').inventory(cfg.state);
           payload={...projected,audioInput:rolePages?audio:result};
         }
       }
       if(name==='sense_capabilities'&&catalogDefinitions.some(d=>d.name==='describe_scene')){
         const report=require('./agent-readiness.cjs').reported(readConfig?.());
         if(report)payload={...payload,serviceReport:report};
       }
       let notice;
       if(rolePages&&name==='sense_capabilities'&&Array.isArray(value.sources)){
         try{
           notice=require('./cognitive-host.cjs').orient(rolePages,value.sources.map(x=>x.name));
           if(notice)payload.guidance=notice;
         }catch{outcomes.guidance({error:true})}
       }
       if(rolePages&&name==='sense_capabilities'&&Array.isArray(payload.sources)){
         payload={...payload,...require('./camera-status-view.cjs').summarizeSources(payload.sources)}
       }
       const text=JSON.stringify(record?.sensoryReceipt?{sensoryReceipt:record.sensoryReceipt,...payload}:
         record?.unavailable?{...payload,referenceStatus:'unavailable'}:payload);
       if(!rolePages)return {content:[{type:'text',text}]};
       const packet=rolePages.deliver(name,text,[...new Set([...(record?.bound||[]),...(args.source?[args.source]:[]),
         ...(notice?.item?.sources||[]).filter(s=>value.sources?.some(x=>x.name===s))])]);
       if(notice&&packet.pages===1)outcomes.guidance({offered:1,cues:[notice.item.id+':'+notice.item.revision]});
       outcomes.delivery(packet);
       outcomes.complete(name,value,null,false,projected,trace,packet);
       return {content:[{type:'text',text:packet.text}]};
     }
     catch(e){outcomes?.complete(name,null,null,true,null,trace,null,e?.code);return {isError:true,content:[{type:'text',text:String(e.message||'Sensing unavailable.').slice(0,200)}]}}
   })
 }
}
module.exports={querySense,registerSenseTools,isSenseTool,senseTools,rawFrameMetadata,withRawAvailability}
