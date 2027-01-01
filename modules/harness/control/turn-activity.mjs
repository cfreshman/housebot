import {profileKey,AGENT_ACTIVITY_MAX_AGE} from './agent-panel.mjs'
import {workerName} from './models.mjs'
// Only observe registered conversations that have an open, paired request.
// Content is always a public progress line. The native probe requests no turns.
export function turnActivity({mobile,pending,read,probe,clock=Date.now}){
 const sessions=new Map(),observed=new Map()
 function owner(job){
   if(!job?.desktop||job.work?.state==='blocked'||!pending(job))return
   const w=job.desktop.worker
   if(w?.kind==='pi')return
   if(w&&w.state!=='unavailable')return w.state==='acknowledged'?w:null
   return job.desktop.openedAt?job.desktop:null
 }
 function stop(item){
   if(sessions.get(item.thread)!==item)return
   sessions.delete(item.thread)
   if(item.shown&&mobile.owns(item.device))void mobile.activity('',item.reply,'idle',item.actor,clock(),true,item.agentKey).catch(()=>{})
 }
 function record(job,summary,phase='working',recovery=false){
   const actor=owner(job)
   if(!actor?.threadId||!actor.actor||!job.phone?.message||!mobile.owns(job.phone.device))return
   const prior=sessions.get(actor.threadId)
   if(phase==='idle'||phase==='blocked'){
     if(prior?.job===job.id)sessions.delete(actor.threadId)
     return
   }
   const same=prior?.job===job.id&&prior.device===job.phone.device
   if(same&&!summary)return
   observed.delete(actor.threadId) // A new request/progress can supersede the previous native observation.
   if(prior&&!same)stop(prior)
   const at=clock(),timestamps=[job.updated,actor.acknowledgedAt,actor.openedAt].filter(x=>Number.isFinite(x)&&x<=at)
   const evidence=recovery?(timestamps.length?Math.max(...timestamps):0):at
   const item={thread:actor.threadId,model:actor.model,actor:workerName(actor),device:job.phone.device,
     job:job.id,reply:job.phone.message,agentKey:actor===job.desktop.worker?profileKey(actor):'coordinator',phase,summary:summary||'Thinking',shown:!recovery,updated:at,lastEvidence:evidence}
   sessions.set(item.thread,item)
   if(!summary&&!recovery)void mobile.activity('Thinking',item.reply,'working',item.actor,item.updated,true,item.agentKey).catch(()=>{})
 }
 let checking=false
 async function refresh(){
   if(checking||!probe)return
   checking=true
   try{
     for(const item of [...sessions.values()]){
       const current=()=>{
         const job=read(item.job),who=owner(job)
         return who?.threadId===item.thread&&workerName(who)===item.actor&&job.phone.device===item.device&&mobile.owns(item.device)
       }
       if(!current()){stop(item);continue}
       let state
       try{state=await probe(item.thread,item.model)}catch{}
       if(sessions.get(item.thread)!==item)continue
       if(!current()){observed.delete(item.thread);stop(item);continue}
       if(['active','idle','notLoaded'].includes(state))observed.set(item.thread,{job:item.job,device:item.device,state,at:clock()})
       if(state==='idle'||state==='notLoaded'){stop(item);continue}
       if(state!=='active'){
         // Absence of an observation is not an idle native turn. Withdraw
         // only stale display activity, retain the session for future probes.
         if(item.shown&&clock()-item.lastEvidence>=AGENT_ACTIVITY_MAX_AGE){
           item.shown=false
           if(mobile.owns(item.device))void mobile.activity('',item.reply,'idle',item.actor,clock(),true,item.agentKey).catch(()=>{})
         }
         continue
       }
       item.lastEvidence=clock()
       // Local native status remains authoritative when the phone is offline.
       // Do not send a heartbeat until its established transport is connected.
       if(!mobile.connected?.())continue
       if(item.shown&&clock()-item.updated<30000)continue
       item.shown=true;item.updated=clock()
       await mobile.activity(item.summary,item.reply,item.phase,item.actor,item.updated,true,item.agentKey).catch(()=>{})
     }
   }finally{checking=false}
 }
 function finish(id){
   for(const item of sessions.values())if(item.job===id)sessions.delete(item.thread)
   for(const [thread,item] of observed)if(item.job===id)observed.delete(thread)
 }
 function nativeStatus(thread){
   try{
     const item=observed.get(thread),job=item&&read(item.job),who=owner(job)
     return item&&who?.threadId===thread&&job.phone?.device===item.device&&mobile.owns(item.device)?{state:item.state,at:item.at}:null
   }catch{return null}
 }
 async function restore(jobs){
   // These already-open paired requests are ordered newest first at the
   // receiver. Probe even an old checkpoint once; if genuinely active, keep
   // refreshing its native status rather than letting it silently go stale.
   for(const job of jobs){
     const who=owner(job)
     if(!who?.threadId||sessions.has(who.threadId))continue
     const at=who.acknowledgedAt||who.openedAt
     if(!at)continue
     record(job,undefined,'working',true)
   }
   await refresh()
 }
 function visible(job){
   const actor=owner(job),item=actor&&sessions.get(actor.threadId)
   if(!item?.shown||item.job!==job.id||item.device!==job.phone.device||item.reply!==job.phone.message||
      !mobile.owns(item.device)||item.summary==='Thinking'||clock()-item.updated>=120000)return
   return item.summary
 }
 return {record,refresh,finish,restore,visible,nativeStatus}
}
