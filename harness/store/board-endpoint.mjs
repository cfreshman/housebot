import {tableEndpoint} from './table-records.mjs'
// Local private workspace only. No chat, assignments, receiver, peer, image or invocation endpoints.
export async function boardEndpoint({path,data,pc,phone,h,db,sql,get,run,reply,check,token,validId,now,hash,bucket}){
 const owner=pc||phone
 const validCipher=(iv,box,limit)=>typeof iv==='string'&&/^[\w-]{16}$/.test(iv)&&typeof box==='string'&&box.length>=23&&box.length<=limit&&/^[\w-]+$/.test(box)
 let machine=pc?'pc':'phone'
 if(!owner){
   const agent=await get('SELECT id,used FROM board_agents WHERE auth=?',h)
   check(agent,403,'Board access unavailable.')
   machine=agent.id
   if(now()-agent.used>60000)await run('UPDATE board_agents SET used=? WHERE id=?',now(),agent.id)
 }
 check(data.actor===undefined||typeof data.actor==='string'&&token.test(data.actor))
 // An agent handle only distinguishes processes on the same trusted machine.
 // The server binds it to an authenticated device. A label never grants rights.
 const actor=await hash('board-holder-v1/'+h+'/'+(phone?'owner':data.actor||'default'))
 const validTag=s=>typeof s==='string'&&/^[\w-]{16}\.[\w-]{24,400}$/.test(s)
 const current=pc?'1':phone?'EXISTS (SELECT 1 FROM peer WHERE id=1 AND hash=? AND code=?)':'EXISTS (SELECT 1 FROM board_agents WHERE id=? AND auth=?)'
 const auth=pc?[]:phone?[h,data.device]:[machine,h]
 if(path==='/v1/board-table-read'||path==='/v1/board-table-write')return tableEndpoint({path,data,phone,actor,current,auth,sql,get,run,reply,check,validId,validCipher,now})
 if(path==='/v1/board-read'){
   if(data.jobsOnly===true){
     check(pc,403)
     return reply({revision:(await get("SELECT revision FROM workspace WHERE id='jobs'"))?.revision||0,goalMetadata:1})
   }
   if(typeof data.since==='string'&&data.since.length<64){
     const s=await get('SELECT count(*) n,coalesce(sum(revision+epoch),0) total FROM workspace WHERE '+current,...auth)
     if(data.since===s.n+'-'+s.total)return reply({unchanged:true,goalMetadata:1})
   }
   const rows=(await sql('SELECT id,revision,op,box,iv,updated,kind,parent,plan,archived,waiting,finished,epoch,claimed,held_at AS claimedAt,holder=? AS mine,goal_revision AS goalRevision,goal_op AS goalOp,goal_iv AS goalIv,goal_box AS goalBox FROM workspace WHERE '+current+' ORDER BY updated DESC',actor,...auth).all()).results
   return reply({rows,goalMetadata:1,cursor:rows.length+'-'+rows.reduce((sum,r)=>sum+r.revision+r.epoch,0)})
 }
 if(path==='/v1/board-notes'){
   const {id,action,key,tag,iv,box,noteId,before}=data
   check(validId(id))
   if(action==='list'){
     check(before===undefined||Number.isSafeInteger(before)&&before>0)
     const rows=(await sql('SELECT seq,id,created,iv,box FROM task_notes WHERE task=? AND removed IS NULL AND seq<? AND '+current+' ORDER BY seq DESC LIMIT 26',id,before??Number.MAX_SAFE_INTEGER,...auth).all()).results
     return reply({notes:rows.slice(0,25),...(rows.length>25?{before:rows[24].seq}:{})})
   }
   check(!phone,403)
   if(action==='delete'){
     check(validId(noteId))
     const changed=await run('UPDATE task_notes SET removed=?,iv=NULL,box=NULL WHERE task=? AND id=? AND removed IS NULL AND '+current,now(),id,noteId,...auth)
     if(!changed.meta.changes)check(await get('SELECT 1 FROM task_notes WHERE task=? AND id=? AND removed IS NOT NULL AND '+current,id,noteId,...auth),404,'No such note on this task.')
     return reply({id,noteId,deleted:true})
   }
   check(action==='add'&&validId(key)&&token.test(tag)&&validCipher(iv,box,32700))
   // Linked tasks are a single encrypted snapshot. The client locates its
   // task in that snapshot and the write checks the same generation.
   const linked=data.jobs!==undefined
   check(!linked||Number.isSafeInteger(data.jobs)&&data.jobs>0)
   const gate=linked?"id='jobs' AND revision=?":"id=? AND kind='card' AND archived=0"
   await run('INSERT OR IGNORE INTO task_notes(id,task,tag,iv,box,created) SELECT ?,?,?,?,?,? WHERE EXISTS(SELECT 1 FROM workspace WHERE '+gate+') AND '+current,key,id,tag,iv,box,now(),linked?data.jobs:id,...auth)
   const saved=await get('SELECT task,tag,created,removed FROM task_notes WHERE id=? AND '+current,key,...auth)
   check(saved&&saved.task===id&&saved.tag===tag,409,'Refresh the task or use a new note UUID.')
   return reply({id,noteId:key,created:saved.created,deleted:saved.removed!==null})
 }
 if(path==='/v1/board-hold'){
   const {id,op,base,epoch,action,tag}=data
   check(validId(id)&&validId(op)&&Number.isSafeInteger(base)&&base>=1&&Number.isSafeInteger(epoch)&&epoch>=0)
   const take=action==='claim'
   check(take&&validTag(tag)||action==='release'&&tag===undefined)
   const gate=take?`holder IS NULL AND finished=0 AND NOT EXISTS (SELECT 1 FROM assignments WHERE task=workspace.id AND status='offered' AND expires>?) AND NOT EXISTS (
      SELECT 1 FROM json_each(workspace.waiting) deps LEFT JOIN workspace n ON n.id=deps.value
      WHERE n.id IS NULL OR n.archived<>0 OR n.finished<>1)`:phone?'holder IS NOT NULL':'holder=?'
   const args=take?[now()]:phone?[]:[actor]
   // Both generations must still match. Delayed releases cannot evict a
   // subsequent owner, even if the task text did not change in between.
   const result=await run("UPDATE workspace SET holder=?,machine=?,claimed=?,held_at=?,claim_op=?,changed_by=?,epoch=epoch+1,updated=? WHERE kind='card' AND archived=0 AND id=? AND revision=? AND epoch=? AND "+gate+' AND '+current,
     take?actor:null,take?machine:null,take?tag:null,take?now():null,op,actor,now(),id,base,epoch,...args,...auth)
   if(result.meta.changes!==1){
     const row=await get('SELECT claim_op,changed_by,epoch,revision,holder FROM workspace WHERE id=?',id)
     check(row?.claim_op===op&&row.changed_by===actor&&row.epoch===epoch+1&&row.revision===base&&row.holder===(take?actor:null),409,'This task is blocked, finished or has a newer claim. Refresh it.')
   }
   return reply({ok:true,id,epoch:epoch+1,held:take})
 }
 if(path==='/v1/board-write'){
   const {id,op,base,box,iv,kind,epoch=0,tag,goal}=data
   const parent=data.parent||null,plan=data.plan||null,archive=data.archived===true?1:0
   const dependencies=data.waiting??[],finished=data.finished===true?1:0
   check(Array.isArray(dependencies)&&dependencies.length<=16&&dependencies.every(v=>validId(v)&&v!==id)&&new Set(dependencies).size===dependencies.length)
   check(kind==='card'||!dependencies.length&&!finished)
   const waiting=JSON.stringify(dependencies)
   check(validId(id)||(pc&&id==='jobs'),403)
   check(validId(op)&&Number.isSafeInteger(base)&&base>=0&&base<2147483646&&Number.isSafeInteger(epoch)&&epoch>=0&&validCipher(iv,box,id==='jobs'?354000:15000))
   check(id==='jobs'?kind==='jobs'&&!archive:kind==='card'||kind==='plan')
   check(!parent||kind==='card'&&validId(parent)&&parent!==id)
   check(!plan||kind==='card'&&(validId(plan)||plan==='desk'||plan==='reviews')&&plan!==id)
   check(tag===undefined||kind==='card'&&base===0&&!archive&&!finished&&validTag(tag))
   // Same write, claim, revision and authorization. Omitting goal preserves
   // the independent metadata; encrypted null explicitly clears it.
   check(goal===undefined||kind==='card'&&goal&&Object.keys(goal).length===2&&validCipher(goal.iv,goal.box,15000))
   const goalArgs=goal===undefined?[]:[base+1,op,goal.iv,goal.box]
   const goalReceipt=goal===undefined?{}:{goalRevision:base+1,goalOp:op}
   check(base!==0||!archive&&epoch===0)
   const gates=[current],args=[...auth]
   if(dependencies.length&&!archive){
     gates.push(`NOT EXISTS (SELECT 1 FROM json_each(?) deps LEFT JOIN workspace n ON n.id=deps.value
       WHERE n.id IS NULL OR n.kind<>'card' OR n.archived<>0`+(tag||finished?' OR n.finished<>1':'')+')')
     gates.push(`NOT EXISTS (WITH RECURSIVE predecessors(id) AS (SELECT value FROM json_each(?)
       UNION SELECT deps.value FROM predecessors p JOIN workspace w ON p.id=w.id JOIN json_each(w.waiting) deps)
       SELECT 1 FROM predecessors WHERE id=?)`)
     args.push(waiting,waiting,id)
   }
   if(parent&&!archive){
     // The hierarchy check runs in the same write as the change. Concurrent
     // moves cannot turn two siblings into each other's parents.
     gates.push("EXISTS (SELECT 1 FROM workspace WHERE id=? AND kind='card' AND archived=0)")
     gates.push('NOT EXISTS (WITH RECURSIVE ancestors(id) AS (SELECT ? UNION SELECT w.parent FROM workspace w JOIN ancestors a ON a.id=w.id WHERE w.parent IS NOT NULL) SELECT 1 FROM ancestors WHERE id=?)')
     args.push(parent,parent,id)
   }
   if(plan&&!archive&&validId(plan)){
     gates.push("EXISTS (SELECT 1 FROM workspace WHERE id=? AND kind='plan' AND archived=0)")
     args.push(plan)
   }
   if(archive){
     gates.push('NOT EXISTS (SELECT 1 FROM workspace w WHERE w.archived=0 AND (w.parent=? OR w.plan=? OR EXISTS (SELECT 1 FROM json_each(w.waiting) WHERE value=?)))')
     args.push(id,id,id)
   }
   let changed
   if(base===0){
     if(id!=='jobs')gates.push('(SELECT count(*) FROM workspace)<1200')
     changed=await run('INSERT OR IGNORE INTO workspace(id,revision,op,box,iv,updated,kind,parent,plan,writer,holder,machine,claimed,held_at,epoch,waiting,finished'+(goalArgs.length?',goal_revision,goal_op,goal_iv,goal_box':'')+') SELECT ?,1,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?'+(goalArgs.length?',?,?,?,?':'')+' WHERE '+gates.join(' AND '),
       id,op,box,iv,now(),kind,parent,plan,actor,tag?actor:null,tag?machine:null,tag||null,tag?now():null,tag?1:0,waiting,finished,...goalArgs,...args)
   }else{
     const allowed=archive?'holder IS NULL':owner?'(holder IS NULL OR holder=?)':"(kind='plan' OR holder=?)"
     changed=await run('UPDATE workspace SET revision=revision+1,op=?,box=?,iv=?,updated=?,parent=?,plan=?,archived=?,writer=?,waiting=?,finished=?'+(goalArgs.length?',goal_revision=?,goal_op=?,goal_iv=?,goal_box=?':'')+' WHERE id=? AND revision=? AND kind=? AND epoch=? AND '+allowed+' AND '+gates.join(' AND '),
       op,box,iv,now(),parent,plan,archive,actor,waiting,finished,...goalArgs,id,base,kind,epoch,...(archive?[]:[actor]),...args)
   }
   if(changed.meta.changes!==1){
     const latest=await get('SELECT revision,op,writer,epoch,holder,goal_revision AS goalRevision,goal_op AS goalOp FROM workspace WHERE id=?',id)
     if(latest?.op===op&&latest.writer===actor&&latest.revision===base+1&&latest.epoch===(tag?1:epoch)&&(goal===undefined||latest.goalRevision===base+1&&latest.goalOp===op))return reply({ok:true,revision:latest.revision,epoch:latest.epoch,...goalReceipt})
     check(false,409,latest?.holder&&latest.holder!==actor?'Another agent holds this task.':'Check the latest version, claim and task links.')
   }
   return reply({ok:true,revision:base+1,epoch:tag?1:epoch,...goalReceipt})
 }
 return reply({error:'Unknown board operation.'},404)
}
