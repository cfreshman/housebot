import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mkdtemp,rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {workspace} from '../harness/workspace.mjs'
const uid=()=>crypto.randomUUID()
const card=(title,extra={})=>({id:uid(),title,kind:'card',version:0,...extra})
const packet=(i=0)=>({key:uid(),base:0,item:{id:uid(),kind:'note',table:'table',revision:1,title:'Note '+i,body:'Test note',x:10,y:20,z:i,width:128,height:96}})
const temp=async(t,opts={})=>{
 const folder=await mkdtemp(join(tmpdir(),'housebot-local-'))
 let w
 async function reopen(){w?.close();w=await workspace({owner:'generated',folder,...opts})}
 await reopen()
 t.after(async()=>{w.close();await rm(folder,{recursive:true,force:true})})
 return {op:(...params)=>w.run(...params),reopen}
}

test('agent tracks retain task/plan links, reject stale edits and page the timeline',async t=>{
 const {op,reopen}=await temp(t)
 const plan=card('Room systems',{kind:'plan'}), task=card('Verify room',{plan:plan.id})
 await op('board.save',plan);await op('board.save',task)
 const tr={id:uid(),agent:'member/1',title:'Audio',objective:'Inspect timing',
   state:'active',links:[{kind:'plan',id:plan.id},{kind:'card',id:task.id}]}
 await assert.rejects(op('track.save',tr,()=>false))
 assert.equal((await op('track.save',tr)).revision,1)
 await assert.rejects(op('track.save',tr))
 await assert.rejects(op('track.save',{...tr,revision:1,links:[tr.links[0],tr.links[0]]}))
 for(let i=0;i<27;i++)await op('track.note',{id:tr.id,text:'Entry '+i})
 await op('track.save',{...tr,state:'paused',revision:1})
 await reopen()
 const [saved]=await op('tracks')
 assert.deepEqual(saved.links,tr.links)
 assert.equal(saved.state,'paused')
 assert.equal(saved.revision,2)
 const first=await op('track.notes',{id:tr.id})
 assert.equal(first.items.length,25)
 const last=await op('track.notes',{id:tr.id,before:first.before})
 assert.equal(last.items.at(-1).text,'Entry 0')
})

test('original task constraints, plan links, blockers, claims and note paging persist',async t=>{
 const {op,reopen}=await temp(t)
 const plan=card('Milestone',{kind:'plan'})
 const a=card('First',{plan:plan.id,goal:{objective:'Observe',acceptance:['Review sample']}})
 const b=card('Second',{parent:a.id,waiting:[a.id]})
 for(const x of [plan,a,b])await op('board.save',x)
 assert.equal((await op('board.get',{id:b.id})).claimable,false)
 assert.equal((await op('board.get',{id:a.id})).task.goal.objective,'Observe')
 const task=(await op('board.get',{id:a.id})).task
 await op('board.save',{...task,state:'done'})
 await assert.rejects(op('board.save',{...task,title:'Stale'}))
 const child=await op('board.get',{id:b.id})
 assert(child.claimable)
 await op('board.claim',{...child.task,action:'claim'})
 await assert.rejects(op('board.save',{...child.task,title:'Stale claim'}))
 const held=(await op('board.get',{id:b.id})).task
 assert.equal(held.claimedBy,'Owner')
 await op('board.claim',{...held,action:'release'})
 await assert.rejects(op('board.notes',{action:'add',key:uid(),id:b.id,kind:'verification',text:'Project-only note kind'}))
 for(let i=0;i<28;i++)await op('board.notes',{action:'add',key:uid(),id:b.id,kind:'evidence',text:'Sample '+i})
 await reopen()
 const r=await op('board.notes',{action:'list',id:b.id})
 assert.equal(r.notes.length,25)
 const page=await op('board.notes',{action:'list',id:b.id,before:r.before})
 assert.equal(page.notes.at(-1).text,'Sample 0')
 await op('board.notes',{action:'delete',id:b.id,noteId:r.notes[0].id})
 assert.equal((await op('board.notes',{action:'list',id:b.id})).notes[0].text,'Sample 26')
})
test('table reads beyond the first page, moves and rejects stale revisions',async t=>{
 const {op,reopen}=await temp(t)
 const table=uid()
 await op('table.metadata',{base:0,key:uid(),metadata:{id:table,revision:1,name:'Clocks',description:'Signals',importance:60,hue:120}})
 for(let i=0;i<18;i++)await op('table.save',packet(i))
 const rows=await op('table')
 assert.equal(rows.items.length,18)
 const moved={...rows.items[0],x:-442,table,revision:2}
 await op('table.save',{base:1,key:uid(),item:moved})
 await assert.rejects(op('table.save',{base:1,key:uid(),item:moved}))
 await reopen()
 assert.equal((await op('table')).items.find(x=>x.id===moved.id).x,-442)
})
test('project file, search, notes, stable retry, baseline seal and source paging',async t=>{
 const {op,reopen}=await temp(t)
 const data={title:'Fixture',requestKey:uid()}
 const p=await op('project_create',data)
 assert.deepEqual(await op('project_create',data),p)
 const id=p.project, file='docs/observations.md',content='a'.repeat(80001)+'\nend marker 🚲'
 const q=await op('project_add',{project:id,version:1,requestKey:uid(),files:[{path:file,content}]})
 await assert.rejects(op('project_add',{project:id,version:1,requestKey:uid(),files:[{path:'other.md',content:'stale'}]}))
 let offset=0,out=''
 do{
  const r=await op('project_read',{project:id,path:file,offset});out+=r.content;offset=r.nextOffset
 }while(offset!==null)
 assert.equal(out,content)
 const find=await op('project_search',{project:id,query:'end marker'})
 assert.equal(find.items[0].line,2)
 await op('project_note',{project:id,kind:'decision',text:'Choose A',requestKey:uid()})
 await op('project_seal',{project:id,requestKey:uid(),version:q.version,count:q.count,digest:q.digest})
 await reopen()
 assert.equal((await op('project_notes',{project:id})).items[0].text,'Choose A')
 assert((await op('project_info',{project:id})).sealed)
 await assert.rejects(op('project_add',{project:id,version:3,requestKey:uid(),files:[{path:'late.md',content:'late'}]}))
})
test('local schedules keep their versions, run history and cancellation without external dispatch',async t=>{
 let now=Date.now()
 const {op,reopen}=await temp(t,{clock:()=>now})
 const a=await op('schedule.save',{title:'Check the room',agent:'local',enabled:true,schedule:{kind:'interval',everyMs:60000,count:2,startAt:now+1000}})
 now+=2000
 await op('schedule.list')
 assert.equal((await op('schedule.history',a))[0].state,'queued')
 const paused=await op('schedule.save',{...a,enabled:false})
 await assert.rejects(op('schedule.save',{...a,enabled:true}))
 await reopen()
 assert.equal((await op('schedule.list'))[0].enabled,false)
 await op('schedule.cancel',paused)
 assert.equal((await op('schedule.list')).length,0)
})
test('drafts, conversation paging, replies, explicit generated delivery, no duplicate on retry',async t=>{
 let sends=0
 const {op,reopen}=await temp(t,{deliver:async({id})=>{sends++;return {id,receipt:'generated'}}})
 await op('draft',{thread:'local',body:'keep me'})
 await reopen()
 assert.equal((await op('chat')).draft,'keep me')
 for(let i=0;i<55;i++)await op('message',{thread:'local',body:'Note '+i,id:uid()})
 const current=await op('chat')
 assert.equal(current.entries.length,50)
 assert.equal((await op('chat',{before:current.before})).entries.length,5)
 assert.equal((await op('chat',{query:'Note 54'})).entries.length,1)
 await op('message',{thread:'local',body:'Reply',reply:current.entries[0].id,id:uid()})
 assert.equal(sends,0)
 const outbound={thread:'test-agent',body:'Generated sample',send:true,id:uid()}
 assert.equal((await op('message',outbound)).stage,'delivered')
 await op('message',outbound)
 assert.equal(sends,1)
})
test('each home owns separate settings and chat. Disconnected clients cannot mutate',async t=>{
 const a=await temp(t),b=await temp(t)
 const p=await a.op('settings')
 await a.op('settings.save',{...p,displayName:'Test user'})
 await assert.rejects(a.op('settings.save',p))
 await assert.rejects(a.op('message',{id:uid(),body:'No',thread:'local'},()=>false))
 await assert.rejects(a.op('message',{id:uid(),body:'No',thread:'agent',send:true}))
 assert.equal((await b.op('settings')).displayName,'Owner')
 assert.equal((await a.op('chat')).entries.length,0)
})
