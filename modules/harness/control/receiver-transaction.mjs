// Existing receiver storage transaction. Both transport-specific admission
// adapters use this boundary, with the existing receiver jobs database. Queue
// wake and socket notifications happen only after committed admission.
export function receiverTransaction(db,work){
 db.exec('BEGIN IMMEDIATE')
 try{const result=work();if(result?.then)throw Error('Receiver transaction must be synchronous');db.exec('COMMIT');return result}
 catch(e){db.exec('ROLLBACK');throw e}
}
