// Extracted original paired-owner track operations. Only the local authenticated
// workspace calls this adapter. It shares the task board transaction and scope.
export async function trackEndpoint({path,data,sql,get,run,reply,check,validId,now,active}){
 const current='? = 1',auth=[Number(active())]
 const validCipher=(iv,box,limit)=>typeof iv==='string'&&/^[\w-]{16}$/.test(iv)&&typeof box==='string'&&box.length>=23&&box.length<=limit&&/^[\w-]+$/.test(box)
 if(path.startsWith('/v1/board-track-')){
   check(active(),403,'Track changes are available only to the paired owner.')
   const {id,op,base,iv,box,before}=data
   if(path==='/v1/board-track-read'){
     const rows=(await sql('SELECT id,revision,op,iv,box,updated FROM agent_tracks WHERE '+current+' ORDER BY updated DESC',...auth).all()).results
     return reply({rows})
   }
   check(validId(id))
   if(path==='/v1/board-track-write'){
     check(validId(op)&&Number.isSafeInteger(base)&&base>=0&&base<2147483646&&validCipher(iv,box,18000))
     const changed=base===0?await run('INSERT OR IGNORE INTO agent_tracks(id,revision,op,iv,box,updated) SELECT ?,1,?,?,?,? WHERE '+current+' AND (SELECT count(*) FROM agent_tracks)<1000',id,op,iv,box,now(),...auth):await run('UPDATE agent_tracks SET revision=revision+1,op=?,iv=?,box=?,updated=? WHERE id=? AND revision=? AND '+current,op,iv,box,now(),id,base,...auth)
     if(changed.meta.changes!==1){const latest=await get('SELECT revision,op,iv,box FROM agent_tracks WHERE id=? AND '+current,id,...auth);check(latest?.revision===base+1&&latest.op===op&&latest.iv===iv&&latest.box===box,409,'Track changed; refresh before saving.')}
     return reply({id,revision:base+1,op})
   }
   if(path==='/v1/board-track-notes'){
     if(data.action==='list'){
       check(before===undefined||Number.isSafeInteger(before)&&before>0)
       const rows=(await sql('SELECT seq,id,iv,box,created FROM agent_track_notes WHERE track=? AND seq<? AND '+current+' ORDER BY seq DESC LIMIT 26',id,before??Number.MAX_SAFE_INTEGER,...auth).all()).results
       return reply({notes:rows.slice(0,25),...(rows.length>25?{before:rows[24].seq}:{})})
     }
     check(data.action==='add'&&validId(op)&&validCipher(iv,box,12000))
     await run('INSERT OR IGNORE INTO agent_track_notes(id,track,iv,box,created) SELECT ?,?,?,?,? WHERE EXISTS(SELECT 1 FROM agent_tracks WHERE id=?) AND '+current,op,id,iv,box,now(),id,...auth)
     const saved=await get('SELECT id,track,iv,box,created FROM agent_track_notes WHERE id=? AND '+current,op,...auth)
     check(saved&&saved.track===id&&saved.iv===iv&&saved.box===box,409,'Refresh track or use a new note.')
     return reply({id,op,created:saved.created})
   }
   check(false,404)
 }
}
