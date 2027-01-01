import {conversationOrigin,conversationHome,conversationIsOwnerDevice,conversationMatches,conversationReceipt} from './conversation-principal.mjs'
import {nativeTiming} from './native-chat.mjs'
import {workerName} from './models.mjs'
// Keep the original paired request, its checkpoint and authority intact across
// worker handoff. The PC owns the destination. A phone label is never an ID.
export function createHandoffs({db,mobile,read,write,pending,pool,turns,apiAgents,multiPulse}){
  const active=new Map()
  const source={get:(home,message)=>conversationReceipt(db,home,message)}
  // These are pointers for the coordinator. No lookup here starts work,
  // changes ownership, or treats unquoted messages as worker instructions.
  function context(job){
    if(!allowed(job)||job.desktopScope)return {}
    const items=conversationOrigin(job).recent||[],unassignedEarlier=[]
    let cardReply
    for(const m of items){
      const answer=m.id===conversationOrigin(job).reply&&m.ask&&m.speaker!=='you'
      const origin=answer?m.reply:m.speaker==='you'?m.id:null
      if(!origin)continue
      const reference=source.get(conversationHome(job),origin)
      if(!reference||reference.job==='status'||reference.job===job.id)continue
      let earlier;try{earlier=read(reference.job)}catch{continue}
      if(conversationHome(earlier)!==conversationHome(job)||conversationOrigin(earlier)?.message!==origin||earlier.desktop?.state==='withdrawn'||earlier.status==='cancelled')continue
      const w=earlier.desktop?.worker
      if(answer){
        cardReply={issuer:m.speaker,sourceJob:earlier.id,open:allowed(earlier)}
        if(w?.state==='acknowledged'&&w.actor.toLowerCase()===m.speaker){
          cardReply.worker={model:w.model,thinking:w.thinking,slot:w.slot}
          if(cardReply.open&&earlier.work)cardReply.checkpoint=earlier.work
        }
      }else if(allowed(earlier)&&!w&&!conversationOrigin(earlier).ack&&!earlier.work){
        unassignedEarlier.push({id:earlier.id,message:m.id})
      }
    }
    return {...(cardReply?{cardReply}:{}),...(unassignedEarlier.length?{unassignedEarlier}:{})}
  }
  const allowed=j=>pending(j)&&mobile.owns(conversationHome(j))
  const summary=j=>{
    const w=j.desktop?.worker
    return {id:j.id,status:w?.state||'unassigned',actor:w?workerName(w):undefined,model:w?.model,thinking:w?.thinking,slot:w?.slot,sentAt:w?.sentAt,acknowledgedAt:w?.acknowledgedAt}
  }
  const pulse=(j,phase,actor,at)=>{
    if(!mobile.owns(conversationHome(j)))return
    actor=workerName(j.desktop.worker)
    multiPulse?.(j,phase)
    const recipient=j.routeParent?read(j.routeParent).recipients?.find(r=>r.job===j.id):null
    void mobile.activity(phase==='assigned'?'Sent to '+actor:phase==='accepted'?'Acknowledged by '+actor:'Worker delivery unconfirmed',conversationOrigin(j).message,phase,actor,at,!!recipient,recipient?.key).catch(()=>{})
  }
  function checkCurrent(j){
    if(!allowed(j))throw Error('Only a current request from the paired phone can be handed off.')
  }
  function workerWrite(j,caller){
    const w=j.desktop?.worker
    if(!w||w.state==='unavailable')return
    if(w.state==='acknowledged'&&w.threadId!==caller)throw Error('This worker already acknowledged. Only the assigned worker conversation reports on this job. The coordinator can read handoff_status.')
    if(w.state!=='acknowledged'||!caller||w.threadId!==caller)throw Error('The assigned worker must acknowledge this request before reporting work. Use accept_handoff from its native conversation.')
  }
  const delegate=args=>send(args)
  const resume=(id,owner,valid,note,committed)=>send({id,note},owner,valid,committed)
  async function send({id,caller,model,thinking,slot,note,agent,recoverPi},owner,valid=()=>true,committed){
    const job=read(id)
    checkCurrent(job)
    const apiOwner=job.desktop?.worker?.kind==='pi'&&caller===job.desktop.worker.threadId
    const previousOwner=caller&&job.desktop?.threadId===caller&&!!pool?.formerCoordinator?.(caller)
    if(!pool||(!owner&&!apiOwner&&!previousOwner&&(!caller||caller!==pool.primary())))throw Error('Run handoff_to_worker in the coordinator conversation using node controller.cjs if necessary.')
    if(recoverPi){
      const worker=job.desktop.worker
      if(!caller||(caller!==pool.primary()&&!previousOwner)||worker?.kind!=='pi'||worker.state!=='sent'||agent!=='pi/'+worker.threadId||
         !worker.sentAt||conversationOrigin(job).sent||job.answer||active.has(id))throw Error('Recovery requires the coordinator and the original sent Pi assignment.')
      if(!apiAgents?.recoverPi)throw Error('Pi recovery is unavailable.')
      await apiAgents.recoverPi(job,()=>allowed(read(id))&&valid())
      return summary(read(id))
    }
    if(note!==undefined&&(typeof note!=='string'||note.length>750||/(?:\bsk-[\w-]{16,}|\bgithub_pat_|-----BEGIN .*PRIVATE KEY|\bBearer\s+\S{10,})/i.test(note)))throw Error('Use a brief handoff note without credentials.')
    if(active.has(id))return active.get(id)
    const old=job.desktop.worker
    if(old&&old.state!=='unavailable'&&(!apiOwner||!model&&!agent)){
      if((model&&model!==old.model)||(slot&&slot!==old.slot)||(thinking&&thinking!==old.thinking))throw Error('This job already has a worker. Do not dispatch it twice.')
      return summary(job)
    }
    const dispatch=async()=>{
      const eligible=()=>allowed(read(id))&&valid()
      const ready=target=>{
        const current=read(id)
        checkCurrent(current)
        if(current.desktop.worker&&current.desktop.worker.state!=='unavailable'&&!apiOwner)throw Error('Another worker already received this job.')
        current.desktop.worker={...target,state:'sending',startedAt:Date.now(),note:note?.trim()||undefined}
        current.stage='Contacting '+workerName(target)
        write(current)
        // Native connector has finished preflight and now reserves this exact worker.
        try{committed?.(workerName(target))}catch{}
      }
      let submitted=false,receipt,submittedAt
      try{
        receipt=agent?.startsWith('pi/')?await apiAgents?.dispatchPi(job,eligible,ready,agent):
          owner?await pool.resume(job,owner,eligible,ready):await pool.dispatch(apiOwner||previousOwner?pool.primary():caller,job,{model,thinking,slot},eligible,ready)
        submitted=true;submittedAt=Date.now()
        const current=read(id)
        if(!allowed(current))return {id,status:'closed'}
        const w=current.desktop.worker
        if(!w||w.state!=='sending')return summary(current)
        const sentAt=submittedAt
        current.desktop.worker={...w,...receipt,state:'sent',sentAt}
        // For a direct named/current owner, record the successful submission
        // in the same durable write, independent of later acknowledgement.
        if(owner&&receipt?.turnId&&receipt?.threadId)Object.assign(current.desktop,{state:'delivered',threadId:receipt.threadId,sentAt})
        current.stage='Sent to '+workerName(w)
        write(current)
        pulse(current,'assigned',w.actor,current.desktop.worker.sentAt)
        return summary(current)
      }catch(error){
        if(submitted)error.attempted=true
        const current=read(id)
        if(submitted&&owner&&receipt?.threadId&&receipt?.turnId&&allowed(current)&&current.desktop.worker?.state==='sending'){
          // The direct native submission itself succeeded. If the subsequent
          // local write failed, persist that exact receipt once more, never
          // contact the native chat twice or report it as not sent.
          current.desktop.worker={...current.desktop.worker,...receipt,state:'sent',sentAt:submittedAt}
          Object.assign(current.desktop,{state:'delivered',threadId:receipt.threadId,sentAt:submittedAt})
          current.stage='Sent to '+workerName(current.desktop.worker)
          try{write(current);pulse(current,'assigned',current.desktop.worker.actor,submittedAt);return summary(current)}catch{throw error}
        }
        if(error.code==='WORKER_ACCESS_UNVERIFIED'&&allowed(current)&&!current.desktop.worker){
          current.stage=error.message
          write(current)
          await mobile.activity(current.stage,conversationOrigin(current).message,'blocked','PC').catch(()=>{})
        }
        if(allowed(current)&&current.desktop.worker?.state==='sending'){
          const w=current.desktop.worker
          w.state=error.attempted?'uncertain':'unavailable'
          w.failedAt=Date.now()
          if(nativeTiming(error.nativeTiming))w.nativeTiming=nativeTiming(error.nativeTiming)
          current.stage=error.attempted?'Worker delivery unconfirmed. Check the worker chat.':'Worker unavailable. No handoff was sent.'
          write(current)
          pulse(current,'handoffFailed',w.actor,w.failedAt)
        }
        throw error
      }
    }
    const running=dispatch()
    active.set(id,running)
    try{return await running}finally{active.delete(id)}
  }
  async function accept(id,caller){
    if(active.has(id))await active.get(id).catch(()=>{})
    const job=read(id)
    checkCurrent(job)
    const w=job.desktop.worker
    if(!caller)throw Error('Acknowledge from the assigned worker chat. This tool has no native chat identity. Use exec_command in that same chat to run the controller CLI. Do not use Node REPL or supply an identity.')
    if(!w||caller===pool?.primary()&&w.kind!=='pi'&&!pool.registered(caller,w.model)||w.threadId!==caller||w.state==='unavailable')throw Error('Acknowledge from the assigned worker chat. This native chat does not own the handoff.')
    if(w.state==='acknowledged')return summary(job)
    if(!['sent','uncertain','sending'].includes(w.state))throw Error('No pending worker delivery.')
    w.state='acknowledged'
    w.sentAt??=w.startedAt
    w.acknowledgedAt=Date.now()
    job.stage='Acknowledged by '+workerName(w)
    write(job)
    pulse(job,'accepted',w.actor,w.acknowledgedAt)
    turns?.record(job)
    return summary(job)
  }
  function receipts(device){
    if(!device||!mobile.owns(device))return []
    const rows=db.prepare("SELECT j.id FROM phone_receipts p JOIN jobs j ON j.id=p.job WHERE p.device=? AND (json_extract(j.data,'$.desktop.worker') IS NOT NULL OR json_array_length(json_extract(j.data,'$.recipients'))>0) ORDER BY j.modified DESC LIMIT 32").all(device)
    const result=[]
    for(const row of rows.reverse()){
      const job=read(row.id),w=job.desktop?.worker
      if(job.routeParent||job.recipients?.length){
        if(job.recipients?.length)result.push({phase:'multiple',reply:conversationOrigin(job).message,label:'Multiple',count:job.recipients.length,observedAt:job.updated})
        for(const recipient of job.recipients||[]){
          result.push({phase:'recipient',reply:conversationOrigin(job).message,label:recipient.name,agentKey:recipient.key,recipientStatus:recipient.status,observedAt:job.updated})
          if(!recipient.job)continue
          let child;try{child=read(recipient.job)}catch{continue}
          if(child.routeParent!==job.id||conversationHome(child)!==device||conversationOrigin(child)?.message!==conversationOrigin(job).message)continue
          const worker=child.desktop?.worker
          const add=(phase,observedAt)=>{if(observedAt)result.push({phase,reply:conversationOrigin(job).message,label:recipient.name,agentKey:recipient.key,member:true,observedAt})}
          add(child.desktop?.state==='steered'?'steered':'delivered',child.desktop?.sentAt)
          add('opened',child.desktop?.openedAt)
          add('assigned',worker?.sentAt);add('accepted',worker?.acknowledgedAt)
          if(worker?.failedAt&&!worker?.acknowledgedAt)add('handoffFailed',worker.failedAt)
        }
      }
      if(!w||conversationHome(job)!==device||job.desktop?.state==='cancelled')continue
      const add=(phase,observedAt)=>{if(observedAt)result.push({phase,reply:conversationOrigin(job).message,label:workerName(w),observedAt})}
      if(job.desktop.state==='withdrawn'){add('withdrawn',job.updated);continue}
      add('assigned',w.sentAt)
      add('accepted',w.acknowledgedAt)
      if(w.failedAt&&!w.acknowledgedAt)add('handoffFailed',w.failedAt)
      if(conversationOrigin(job).sent||job.status==='answered')add('idle',job.updated)
    }
    return result
  }
  return {delegate,resume,accept,receipts,workerWrite,summary,context}
}
