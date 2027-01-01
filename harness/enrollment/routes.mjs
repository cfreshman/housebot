// The relay stores opaque, authenticated records. Board-only clients cannot
// become chat peers, invite devices, or modify the PC's execution snapshot.
export async function boardEndpoint({path,data,pc,phone,h,db,sql,get,run,reply,check,token,validId,now,hash,bucket}){
 const owner=pc||phone
 const validCipher=(iv,box,limit)=>typeof iv==='string'&&/^[\w-]{16}$/.test(iv)&&typeof box==='string'&&box.length>=23&&box.length<=limit&&/^[\w-]+$/.test(box)
 if(path==='/v1/board-claim'){
   check(!owner&&typeof data.proof==='string'&&token.test(data.proof),403)
   const row=await get('SELECT * FROM board_agents WHERE proof=? AND expires>?',data.proof,now())
   check(row&&(!row.auth||row.auth===h),410,'This code expired or was already used.')
   const action=await run('UPDATE board_agents SET auth=?,linked=COALESCE(linked,?),used=? WHERE id=? AND expires>? AND (auth IS NULL OR auth=?)',h,now(),now(),row.id,now(),h)
   check(action.meta.changes===1,410,'Code unavailable.')
   return reply({id:row.id,label:row.label,box:row.wrapped,iv:row.iv})
 }
 if(path==='/v1/board-invite'){
   check(owner,403)
   const {id,label,proof,iv,box}=data
   check(validId(id)&&typeof label==='string'&&/^[\w-]{16}\.[\w-]{24,400}$/.test(label)&&typeof proof==='string'&&token.test(proof)&&validCipher(iv,box,512))
   const expires=now()+600000
   const result=await db.batch([sql('DELETE FROM board_agents WHERE auth IS NULL AND expires<=?',now()),
     sql('INSERT INTO board_agents(id,label,proof,expires,iv,wrapped) SELECT ?,?,?,?,?,? WHERE (SELECT count(*) FROM board_agents)<32',id,label.trim(),proof,expires,iv,box)])
   check(result[1].meta.changes===1,409,'Remove an unused connection first.')
   return reply({expires,id})
 }
 throw Error('Expected board enrollment operation')
}
