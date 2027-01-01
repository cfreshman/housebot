// Exact source + selected agent evidence from the existing encrypted paired outbox.
// Never infer a reply from its text, timing, provider/model name, or another agent.
export async function selectedReplyReceipt({db,device,source,agentKey,open,current}){
 if(!device||typeof source!=='string'||typeof agentKey!=='string'||!agentKey||!current())return null
 const input=db.prepare('SELECT seq,box FROM received WHERE device=? AND id=?').get(device,source)
 if(!Number.isSafeInteger(input?.seq))return null
 const original=await open(JSON.parse(input.box)).catch(()=>null)
 if(!current()||original?.id!==source||original.author!=='you'||original.agentKey!==agentKey)return null
 let cursor=input.seq
 const page=db.prepare('SELECT id,seq,at,envelope FROM outgoing WHERE device=? AND seq>? ORDER BY seq LIMIT 100')
 for(;;){
  if(!current())return null
  const rows=page.all(device,cursor)
  if(!rows.length)return null
  for(const row of rows){
   cursor=row.seq
   if(!current())return null
   const msg=await open(JSON.parse(row.envelope)).catch(()=>null)
   if(current()&&msg?.id===row.id&&msg.reply===source&&msg.agentKey===agentKey&&typeof msg.author==='string'&&!['you','system'].includes(msg.author)&&!msg.kind&&typeof msg.body==='string'&&msg.body.trim())
    return {id:row.id,seq:row.seq,at:row.at,agentKey,ongoing:msg.ongoing===true}
  }
 }
}

