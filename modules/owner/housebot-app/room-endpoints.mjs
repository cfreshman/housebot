// Owner-only capture inventory. A linked output, shared owner or display name is never a position estimate.
import {readFile,writeFile,rename,link,unlink,appendFile} from 'node:fs/promises'
import {join} from 'node:path'
import {createHash,randomUUID} from 'node:crypto'
import {setTimeout as wait} from 'node:timers/promises'
const hash=b=>createHash('sha256').update(b).digest('hex')
const fixtureHash='20f533f137a93227b947fd940754d0ce76f8007d284f60c4bbcae4f125011a2f'
async function json(path){try{return JSON.parse(await readFile(path,'utf8'))}catch{return {}}}
const usable=id=>typeof id==='string'&&/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,126}$/.test(id)
const fresh=(ms,limit)=>Number.isFinite(ms)&&Date.now()-ms>=-500&&Date.now()-ms<=limit
export async function endpoints(state,hub){
 const [map,guards,browser,remote,archive,outputs]=await Promise.all(['station-room','camera-registration-validity','browser-sensors','remote-microphones','historical-sensor-status'].map(k=>json(join(state,k+'.json'))).concat([hub?json(join(hub,'status.json')):{}]))
 const profiles=await json(join(state,'sensor-display-profiles.json'))
 const devices=new Map()
 const add=(kind,id,info={})=>{
   if(!usable(id)||!['camera','display','microphone','speaker'].includes(kind))return
   const key=kind+'/'+id
   devices.set(key,{id,kind,position:null,uncertainty:null,provenance:'not-localized',...devices.get(key),...info})
 }
 for(const r of map.cameras||[])add('camera',r.id)
 for(const r of browser.sources||[])add(r.kind,r.id,{state:r.status})
 for(const r of remote.sources||[])add(r.kind,r.id)
 for(const id of Object.keys(archive.sourceLatest||{}))if(id.endsWith('-mic'))add('microphone',id)
 for(const [id,g] of Object.entries(guards.sources||{})){
   if(!usable(id))continue
   add('camera',id)
   if(!g.validForWorldGeometry||!fresh(Date.parse(g.guardedAt||guards.updatedAt),45000))continue
   const reg=await json(join(state,'calibration',id+'-registration.json'))
   if(reg.registeredAt!==g.registrationGeneration||reg.position_display?.length!==3||!reg.position_display.every(Number.isFinite))continue
   add('camera',id,{position:reg.position_display,frame:'station-display',generation:reg.registeredAt,provenance:'valid-registration',
     uncertainty:{reprojectionMedianPx:reg.median_reprojection_px??null,reprojectionP90Px:reg.p90_reprojection_px??null,positionRadiusM:null}})
 }
 for(const r of outputs.devices||[]){
  const ready=!!(fresh(outputs.at,3500)&&r.online&&r.ready&&r.renderEnabled&&r.actual?.renderActive&&r.actual.clock?.synced&&r.group)
  add('speaker',r.id,{label:r.label||r.id,ready,clockMs:r.actual?.clock?.uncertaintyMs??null,group:r.group??null})
 }
 // Keep an attached browser endpoint distinct from an enrolled speaker
 // target or an observed live source. A user label confers no capability.
 for(const kind of ['microphone','camera','speaker','display'])for(const [id,e]of Object.entries(profiles[kind+'s']||{})){
  if(e.hidden||!e.hostId||!profiles.hosts?.[e.hostId])continue
  if(!devices.has(kind+'/'+id))add(kind,id,{state:'registered',ready:false})
 }
 for(const d of devices.values()){
  const e=profiles[d.kind+'s']?.[d.id]
  if(e?.label)d.label=e.label
  if(e?.hostId&&profiles.hosts?.[e.hostId]){d.hostId=e.hostId;d.hostName=profiles.hosts[e.hostId].label||'Sensor '+e.hostId.slice(-5)}
 }
 return {at:Date.now(),devices:[...devices.values()],revision:outputs.revision??null}
}
const validConsent='capture-timed-speaker-check-v1'
export function createSpatialCheck({state,hub,intercom,enabled=true}){
 const armed=new Map()
 const status=async()=>json(join(hub,'status.json'))
 const speechFree=async()=>{
   const s=intercom?await json(intercom):null
   return !!(s&&s.ready&&s.uplink?.active===false&&fresh(s.at,5000))
 }
 async function observe(dir,requestId,target){
   // Observe on the PC even if the phone finishes recording before the scheduling report.
   for(let i=0;i<23;i++){
     await wait(200)
     const item=(await status()).quietProbeReceipts?.find(r=>r.probeId===requestId+':'+target)
     if(item){
       await record(dir,{origin:'speaker-hub',target,requestId,status:item.status,groupTimeMs:item.groupTimeMs,
         expectedArrivalUtcMs:item.expectedArrivalUtcMs,hubClockAnchorMs:item.hubClockAnchorMs,hubWallAnchorMs:item.hubWallAnchorMs,
         outputLatencyMs:item.outputLatencyMs,clockUncertaintyMs:item.clock?.uncertaintyMs,detected:false})
       return
     }
   }
   await record(dir,{origin:'speaker-hub',target,requestId,status:'unconfirmed',detected:false})
 }
 const record=(dir,receipt)=>appendFile(join(dir,'speaker-check.jsonl'),JSON.stringify({at:Date.now(),...receipt})+'\n')
 async function save(dir){
   const inv=await endpoints(state,hub)
   await writeFile(join(dir,'endpoints.json'),JSON.stringify(inv),{flag:'wx'}).catch(e=>{if(e.code!=='EEXIST')throw e})
   return inv
 }
 async function sample(input,s,dir,active){
   const {id,action}=input
   if(!active()||s.id!==id||s.phase!=='receiving')throw Error('Capture inactive')
   if(action==='speaker-prepare'){
     if(!s.speakerCheck?.includes(input.target)||!enabled||!hub||input.consent!==validConsent||input.foreground!==true||!s.bytes||input.recording!==true)return {ok:false}
     const inv=await save(dir)
     const targets=inv.devices.filter(x=>x.kind==='speaker'&&x.ready)
     const selected=targets.find(x=>x.id===input.target)
     if(!selected||!await speechFree())return {ok:false}
     const ticket=randomUUID()
     armed.set(id,{ticket,target:selected.id,revision:inv.revision,group:selected.group,at:Date.now()})
     for(const [key,item] of armed)if(!fresh(item.at,2200))armed.delete(key)
     return {ok:true,ticket}
   }
   if(action==='speaker-result'){
     const accepted=await status()
     const r=accepted.quietProbeReceipts?.find(r=>r.probeId===input.requestId+':'+input.target)
     if(!r||!usable(input.target))return {status:'unconfirmed'}
     const receipt={requestId:input.requestId,target:input.target,status:r.status,groupTimeMs:r.groupTimeMs,
       expectedArrivalUtcMs:r.expectedArrivalUtcMs,hubClockAnchorMs:r.hubClockAnchorMs,hubWallAnchorMs:r.hubWallAnchorMs,
       clockUncertaintyMs:r.clock?.uncertaintyMs,outputLatencyMs:r.outputLatencyMs,detected:false}
     return receipt
   }
   const item=armed.get(id);armed.delete(id)
   if(!enabled||action!=='speaker-send'||!item||input.consent!==validConsent||input.ticket!==item.ticket||
      input.recording!==true||input.foreground!==true||input.target!==item.target||!fresh(item.at,1800))return {ok:false}
   const st=await status(),output=st.devices?.find(v=>v.id===item.target)
   if(st.revision!==item.revision||!fresh(st.at,3500)||!output?.ready||!output.actual?.renderActive||!output.actual?.clock?.synced||
      output.group!==item.group||!await speechFree()||!active())return {ok:false}
   // Only the hub's original, quiet, fixed calibration reference. No client-selected path, volume or waveform.
   if(hash(await readFile(join(hub,'group-quiet-calibration-020.wav')))!==fixtureHash)return {ok:false}
   const requestId=randomUUID(),target=item.target
   const request={requestId,createdAt:Date.now(),device_ids:[target],fixture:'quiet-original-020'}
   const temp=join(hub,'.capture-'+requestId+'.tmp'),dest=join(hub,'quiet-probe.request.json')
   await writeFile(join(dir,'speaker-'+hash(target)+'.intent'),requestId,{flag:'wx'})
   await record(dir,{requestId,target,session:id,status:'intent',consent:validConsent,fixtureSha:fixtureHash,phoneMonoMs:input.mono})
   await writeFile(temp,JSON.stringify(request),{flag:'wx'})
   try{
     if(!active()||!fresh(item.at,1800))return {ok:false}
     await link(temp,dest)
   }finally{await unlink(temp).catch(()=>{})}
   // A full speaker queue or a lost response never schedules a retry.
   void observe(dir,requestId,target).catch(()=>{})
   return {ok:true,requestId,target,status:'requested',at:request.createdAt}
 }
 return {inventory:()=>endpoints(state,hub),save,sample,cancel:id=>armed.delete(id)}
}
