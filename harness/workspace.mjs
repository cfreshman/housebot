import {DatabaseSync} from 'node:sqlite'
import {fileURLToPath} from 'node:url'
import {randomUUID} from 'node:crypto'
import {join} from 'node:path'
import {readFile,writeFile} from 'node:fs/promises'
import {boardKey,seal,open} from './enrollment/invite.mjs'
import {random,hash} from '../packages/wire/identity.mjs'
import {sqliteD1} from './store/sqlite-d1.mjs'
import {createProjects} from './store/projects.mjs'
import {createAutomationStore} from './store/scheduler.mjs'
import {boardEndpoint} from './store/board-endpoint.mjs'
import {trackEndpoint} from './store/track-endpoint.mjs'
import {packTrack,trackRows,packTrackNote,unpackTrackNotes} from './store/board-data.mjs'
import {packRow,unpackRows,taskNotes,claimChange,requireGoalSupport,verifyGoalReceipt,boardQuery} from './store/board-data.mjs'
import {saveTable,saveTableMetadata,readTableCatalog} from './store/table-wire.mjs'

const validId=v=>typeof v==='string'&&/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(v)
const check=(ok,code=400,msg='Check the current item and try again.')=>{
 if(!ok)throw Object.assign(Error(msg),{status:code})
}
const nonempty=x=>typeof x==='string'&&x.trim()
const originFile=(folder,file)=>folder?join(folder,file):':memory:'

async function material(folder){
 if(!folder)return random(32)
 const path=join(folder,'harness.key')
 try{return await readFile(path,'utf8')}catch(e){if(e.code!=='ENOENT')throw e}
 const value=random(32)
 await writeFile(path,value,{flag:'wx',mode:0o600})
 return value
}

export async function workspace({folder,owner,deliver=null,clock=Date.now}) {
 const key=await boardKey(await material(folder))
 const db=sqliteD1(originFile(folder,'harness-board.sqlite'))
 db.migrate(fileURLToPath(new URL('./schema/',import.meta.url)))
 const local=new DatabaseSync(originFile(folder,'harness-local.sqlite'))
 const scheduler=createAutomationStore(originFile(folder,'harness-schedules.sqlite'),{clock})
 const projects=createProjects({db:local})
 local.exec(`CREATE TABLE IF NOT EXISTS settings(id TEXT PRIMARY KEY, version INTEGER NOT NULL, value TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS conversation(id TEXT PRIMARY KEY, thread TEXT NOT NULL, body TEXT NOT NULL,
   reply TEXT, stage TEXT NOT NULL, at INTEGER NOT NULL, receipt TEXT);
 CREATE TABLE IF NOT EXISTS drafts(thread TEXT PRIMARY KEY, body TEXT NOT NULL, updated INTEGER NOT NULL);
 CREATE INDEX IF NOT EXISTS chat_order ON conversation(thread,at);`)
 const one=(q,...a)=>local.prepare(q).get(...a)
 const all=(q,...a)=>local.prepare(q).all(...a)
 const set=(q,...a)=>local.prepare(q).run(...a)
 const sql=(q,...a)=>db.prepare(q).bind(...a)
 // This server owns this new, home-local board. No phone, PC or remote relay session is transferred.
 // Only specific local content actions below can reach it. A UI-supplied role is never read.
 const post=(op,data)=>boardEndpoint({path:'/v1/'+op,data,pc:true,phone:false,h:owner,
   db,sql,get:(q,...a)=>sql(q,...a).first(),run:(q,...a)=>sql(q,...a).run(),
   reply:x=>x,check,token:/^[\w-]{43}$/,validId,now:clock,hash})
 const board=async()=>unpackRows(key,(await post('board-read',{})).rows)
 async function save(item){
  check(validId(item?.id))
  const packet=await packRow(key,item)
  if(packet.goal!==undefined)requireGoalSupport(await post('board-read',{jobsOnly:true}),packet)
  const r=await post('board-write',packet)
  verifyGoalReceipt(r,packet)
  return r
 }
 function prefs(){
  const s=one('SELECT * FROM settings WHERE id=?','preferences')
  return s?{...JSON.parse(s.value),version:s.version}:{version:0,displayName:'Owner',defaultAgent:'',
    defaultView:'agents',enterToSend:false,showPreviews:true,hideCompleted:false,sort:'updated'}
 }
 function savePrefs(input){
  const {displayName,defaultAgent,defaultView,enterToSend,showPreviews,hideCompleted,sort,version}=input
  check(nonempty(displayName)&&displayName.length<=60&&typeof defaultAgent==='string'&&
    ['agents','chat','tasks','projects','table'].includes(defaultView)&&['updated','priority','due'].includes(sort))
  const data=JSON.stringify({displayName:displayName.trim(),defaultAgent,defaultView,enterToSend:!!enterToSend,
    showPreviews:!!showPreviews,hideCompleted:!!hideCompleted,sort})
  const r=version===0?set("INSERT OR IGNORE INTO settings VALUES('preferences',1,?)",data):
    set("UPDATE settings SET version=version+1,value=? WHERE id='preferences' AND version=?",data,version)
  check(r.changes===1,409,'Settings changed elsewhere. Reopen settings.')
  return prefs()
 }
 async function scheduleRow(row){
  const value=await open(key,'schedule/'+row.agent,JSON.parse(row.envelope))
  return {id:row.id,version:row.version,agent:row.agent,schedule:row.schedule,next:row.next_at,
    enabled:row.enabled,busy:row.busy_policy,cancelled:!!row.cancelled_at,...value}
 }
 function chatView({thread='local',before,query=''}) {
  check(nonempty(thread)&&typeof query==='string')
  const rows=all(`SELECT rowid AS seq,* FROM conversation WHERE thread=? AND rowid<? AND instr(lower(body),lower(?))>0 ORDER BY rowid DESC LIMIT 51`,thread,before??Number.MAX_SAFE_INTEGER,query)
  const more=rows.length>50, entries=rows.slice(0,50).reverse()
  return {entries,before:more?entries[0].seq:null,draft:one('SELECT body FROM drafts WHERE thread=?',thread)?.body||''}
 }
 async function message(data,active){
  const {thread,id,body,reply=null}=data
  check(validId(id)&&nonempty(thread)&&nonempty(body))
  if(reply)check(one('SELECT 1 FROM conversation WHERE id=? AND thread=?',reply,thread))
  if(data.send)check(deliver&&thread!=='local',409,'No delivery adapter is connected. Save a local note instead.')
  const prior=one('SELECT * FROM conversation WHERE id=?',id)
  if(prior){
    check(prior.thread===thread&&prior.body===body&&prior.reply===reply,409,'Message identity conflict.')
    return prior
  }
  set('INSERT INTO conversation VALUES(?,?,?,?,?,?,NULL)',id,thread,body,reply,data.send?'sending':'local',clock())
  if(data.send){
   try{
    check(active())
    const delivery=await deliver({id,thread,body,reply})
    check(delivery?.id===id&&nonempty(delivery.receipt))
    set("UPDATE conversation SET stage='delivered',receipt=? WHERE id=?",delivery.receipt,id)
   }catch{
    set("UPDATE conversation SET stage='unconfirmed' WHERE id=?",id)
    throw Error('Delivery could not be confirmed. Check the saved message before retrying.')
   }
  }
  set('DELETE FROM drafts WHERE thread=? AND body=?',thread,body)
  return one('SELECT * FROM conversation WHERE id=?',id)
 }
 async function run(op,a={},active=()=>true){
  check(active(),403)
  if(op.startsWith('project_'))return projects.handle(op,a)
  const track=(method,data)=>trackEndpoint({path:'/v1/board-track-'+method,data,
    sql,get:(q,...v)=>sql(q,...v).first(),run:(q,...v)=>sql(q,...v).run(),
    active,reply:x=>x,check,validId,now:clock})
  switch(op){
   case 'tracks':return trackRows(key,(await track('read',{})).rows)
   case 'track.save':{
    const packet=await packTrack(key,a)
    const response=await track('write',packet)
    check(response.id===packet.id&&response.op===packet.op&&response.revision===packet.base+1,409,'Unconfirmed track version.')
    return response
   }
   case 'track.note':return track('notes',await packTrackNote(key,a.id,a.text))
   case 'track.notes':{
    const r=await track('notes',{id:a.id,action:'list',before:a.before})
    return {items:await unpackTrackNotes(key,a.id,r.notes),before:r.before}
   }
   case 'settings':return prefs()
   case 'settings.save':return savePrefs(a)
   case 'board':return board()
   case 'board.get':return boardQuery(await board(),{op:'get',id:a.id})
   case 'board.save':return save(a)
   case 'board.claim':{
    const cmd=await claimChange(key,a,a.action,prefs().displayName)
    return post('board-hold',cmd)
   }
   case 'board.notes':return taskNotes(key,post,a,await board(),prefs().displayName)
   case 'table':return readTableCatalog(key,post)
   case 'table.save':return saveTable(key,post,a)
   case 'table.metadata':return saveTableMetadata(key,post,a)
   case 'chat':return chatView(a)
   case 'draft':{
    check(nonempty(a.thread)&&typeof a.body==='string')
    if(a.body)set('INSERT OR REPLACE INTO drafts VALUES(?,?,?)',a.thread,a.body,clock())
    else set('DELETE FROM drafts WHERE thread=?',a.thread)
    return {saved:true}
   }
   case 'message':return message(a,active)
   case 'schedule.list':{
    scheduler.due(owner)
    return Promise.all(scheduler.list(owner).filter(r=>!r.cancelled_at).map(scheduleRow))
   }
   case 'schedule.save':{
    check(nonempty(a.title)&&nonempty(a.agent))
    const envelope=JSON.stringify(await seal(key,'schedule/'+a.agent,{title:a.title.trim(),context:a.context==='fresh'?'fresh':'shared'}))
    return scheduleRow(scheduler.save(owner,{id:a.id,version:a.version,schedule:a.schedule,agent:a.agent,envelope,
     enabled:a.enabled===true,busyPolicy:a.busy==='discard'?'discard':'queue'}))
   }
   case 'schedule.cancel':return scheduleRow(scheduler.cancel(owner,a.id,a.version))
   case 'schedule.history':return scheduler.history(owner,a.id).map(({state,due,updated})=>({state,due,updated}))
   default:throw Error('Unknown workspace operation.')
  }
 }
 return {run,delivery:!!deliver,close(){db.close();local.close();scheduler.close()}}
}
