// Canonical conversation principal. Legacy records keep original phone field
// and device/receipt semantics; new QR-device records keep distinct origin.
export const conversationOrigin=j=>j?.conversation?.kind==='paired-owner-device'?j.conversation:j?.phone??null
export const conversationHome=j=>j?.conversation?.kind==='paired-owner-device'?j.conversation.homeId:j?.phone?.device
export const conversationIsOwnerDevice=j=>j?.conversation?.kind==='paired-owner-device'
export function conversationMatches({job,ticket,parent,legacyOwns,legacyReceipt,ownerReceipt}){
 const origin=conversationOrigin(job),home=conversationHome(job),source=parent?.source||ticket?.source,jobId=job.routeParent||job.id
 if(!origin||!ticket||home!==ticket.device||origin.message!==source)return false
 return conversationIsOwnerDevice(job)?!!ownerReceipt?.(origin,jobId):legacyOwns(home)&&!!legacyReceipt(home,source,jobId)
}
export function conversationReceipt(db,home,message){
 const legacy=db.prepare('SELECT job FROM phone_receipts WHERE device=? AND message=?').get(home,message)
 if(legacy)return legacy
 if(!db.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name='owner_device_requests'").get())return null
 const row=db.prepare('SELECT value FROM owner_device_requests WHERE home=? AND request=?').get(home,message)
 if(!row)return null
 const r=JSON.parse(row.value);return {job:r.jobId,source:'paired-owner-device'}
}
export function setConversationOrigin(job,origin){
 if(origin?.kind==='paired-owner-device'){job.conversation=origin;delete job.phone}
 else job.phone=origin
 return job
}
