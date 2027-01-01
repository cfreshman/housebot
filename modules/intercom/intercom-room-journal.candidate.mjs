// Durable exact room intent before CreateRoom; no participant credentials or media.
import {DatabaseSync} from 'node:sqlite';
export class IntercomRoomJournal {
 constructor(file,{clock=Date.now}={}){this.d=new DatabaseSync(file);this.clock=clock;this.d.exec("PRAGMA busy_timeout=2000; PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL; CREATE TABLE IF NOT EXISTS intercom_room_journal(name TEXT PRIMARY KEY,sessionId TEXT NOT NULL,epoch INTEGER NOT NULL,residentId TEXT NOT NULL,state TEXT NOT NULL,changed INTEGER NOT NULL)")}
 intent({name,sessionId,epoch,residentId}){if(!/^hb-call-a-[0-9a-f]{40}$/.test(name)||typeof sessionId!=='string'||typeof residentId!=='string'||!Number.isSafeInteger(epoch)||epoch<1)throw Error('Invalid exact room identity');this.d.prepare("INSERT INTO intercom_room_journal VALUES(?,?,?,?,'creating',?)").run(name,sessionId,epoch,residentId,this.clock())}
 opened(name){if(this.d.prepare("UPDATE intercom_room_journal SET state='open',changed=? WHERE name=? AND state='creating'").run(this.clock(),name).changes!==1)throw Error('Room intent missing')}
 closed(name){this.d.prepare("UPDATE intercom_room_journal SET state='closed',changed=? WHERE name=?").run(this.clock(),name)}
 outstanding(){return this.d.prepare("SELECT name,sessionId,epoch,residentId,state FROM intercom_room_journal WHERE state!='closed'").all()}
 async recover(RoomService){
  // Call before creating the authority, never while another instance owns a live room.
  const rows=this.outstanding();if(!rows.length)return {confirmed:true,rooms:0};
  const current=await RoomService.listRooms(rows.map(r=>r.name));const present=new Set(current.map(r=>r.name));
  for(const r of rows){try{if(present.has(r.name))await RoomService.deleteRoom(r.name);this.closed(r.name)}catch{}}
  return {confirmed:this.outstanding().length===0,rooms:rows.length};
 }
 close(){this.d.close()}
}
