import {badge,btn,esc,field,ib,modal,row,submit,tabs,toast} from '../../packages/ui/components.mjs'
import {area,check,choose,count,date,empty,finish,item,members,section,uid,confirmChange} from './common.mjs'
const lanes={todo:'To do',doing:'Doing',review:'Review',done:'Done'}
export function taskRow(ctx,t){
 const overdue=t.due&&t.state!=='done'&&t.due<new Date().toLocaleDateString('sv-SE')
 const plan=ctx.board.plans.find(p=>p.id===t.plan)
 return row('task:'+t.id,'tasks',t.title,[t.owner,plan?.title,t.due,t.claimedBy?'Claimed by '+t.claimedBy:'',t.waiting.some(id=>ctx.board.cards.find(c=>c.id===id)?.state!=='done')?'Blocked':'',ctx.prefs.showPreviews?t.notes.slice(0,110):''].filter(Boolean).join(' · ')||'Unassigned',
  badge(lanes[t.state],t.state==='done'?'':overdue?'alert':t.state==='todo'?'dim':'info'))
}
export async function tasks(ctx){
 ctx.board=await ctx.work('board')
 const {cards,plans}=ctx.board
 const lane=ctx.lane??'All',plan=ctx.plan||''
 const list=cards.filter(c=>(lane==='All'?!ctx.prefs.hideCompleted||c.state!=='done':lanes[c.state]===lane)&&(!plan||c.plan===plan))
 if(ctx.prefs.sort==='priority')list.sort((a,b)=>b.priority-a.priority)
 if(ctx.prefs.sort==='due')list.sort((a,b)=>(a.due||'9999').localeCompare(b.due||'9999'))
 return {title:'Tasks',eyebrow:count(cards.filter(c=>c.state!=='done').length,'open task'),
  tools:btn('task:new','New task','plus','primary'),html:`<div class="dual"><div>
  ${tabs(['All',...Object.values(lanes)],lane,'lane')}
  ${plan?btn('filterPlan:','All plans','back'):''}
  ${list.map(t=>taskRow(ctx,t)).join('')||empty('No tasks in this view.')}</div>
  ${section('Plans',plans.map(p=>row('filterPlan:'+p.id,'layers',p.title,count(cards.filter(c=>c.plan===p.id).length,'task'),p.id===plan?badge('Selected','active'):undefined)).join('')+
  (plan?btn('plan:'+plan,'Edit selected plan','settings'):''),btn('plan:new','New plan','plus'))}</div>`}
}
async function editor(ctx,id){
 await members(ctx)
 const b=ctx.board=await ctx.work('board')
 const t=id==='new'?{id:uid(),kind:'card',version:0,owner:ctx.taskOwner||'',priority:50,state:'todo',plan:ctx.plan||'',waiting:[]}:b.cards.find(c=>c.id===id)
 if(!t)throw Error('This task changed. Refresh the board.')
 ctx.editing=t
 const choices=[...new Set(['',...(ctx.members||[]).map(a=>a.name),ctx.prefs.displayName,t.owner])].map(x=>[x,x||'Unassigned'])
 const others=b.cards.filter(c=>c.id!==t.id)
 const notes=t.version?await ctx.work('board.notes',{id,action:'list'}):null
 const form=`${field('title','Task',t.title,true)}
 ${choose('owner','Assign to',choices,t.owner)}
 <div class="twocol">${choose('state','Status',Object.entries(lanes),t.state)}${item('priority','Priority','number',t.priority,'min="0" max="100" required')}</div>
 ${choose('plan','Plan',[['','No plan'],...b.plans.map(p=>[p.id,p.title])],t.plan)}
 ${submit(t.version?'Save changes':'Save task')}
 <details><summary>Dates, dependencies and goal</summary><div class="stack">
 ${item('due','Due date','date',t.due)}${area('notes','Details',t.notes)}
 ${choose('parent','Parent task',[['','None'],...others.map(o=>[o.id,o.title])],t.parent)}
 ${others.length?'<span class="label">Waiting for</span>':''}
 ${others.map(o=>check('wait-'+o.id,o.title,t.waiting.includes(o.id))).join('')}
 ${area('goal','Objective',t.goal?.objective)}${area('accept','Acceptance criteria, one per line',t.goal?.acceptance?.join('\n'))}
 </div></details>
 ${t.version?`<div class="actions">
 ${btn('timeline:'+id,'Notes'+(notes.notes.length?' ('+notes.notes.length+')':''),'chat')}
 ${t.state==='done'&&!t.claimedBy?'':btn('claim:'+id,t.claimedBy?'Release':'Claim','agent')}
 ${btn('archiveTask:'+id,'Archive')}</div>`:''}`
 modal(t.version?'Edit task':'New task',form,async v=>{
   const waiting=others.filter(o=>v['wait-'+o.id]).map(o=>o.id)
   const goal=v.goal.trim()?{objective:v.goal,acceptance:v.accept.split('\n').filter(x=>x.trim())}:t.goal?null:undefined
   await ctx.work('board.save',{...t,title:v.title,owner:v.owner,priority:Number(v.priority),state:v.state,plan:v.plan,
     parent:v.parent,notes:v.notes,due:v.due,waiting,goal})
   ctx.lane='All';ctx.plan=v.plan;ctx.taskOwner=null
   await ctx.refresh();toast('Task saved')
 })
}
export async function taskAction(op,id,ctx){
 if(op==='task')return editor(ctx,id)
 if(op==='lane'){ctx.lane=id;return ctx.refresh()}
 if(op==='filterPlan'){ctx.plan=id;ctx.lane='All';return ctx.refresh()}
 if(op==='plan'){
  const p=ctx.board.plans.find(x=>x.id===id)??{id:uid(),version:0,kind:'plan'}
  return modal(p.version?'Edit plan':'New plan',field('title','Plan name',p.title,true)+area('notes','Objective',p.notes)+submit('Save plan'),async v=>{
    await ctx.work('board.save',{...p,...v});ctx.plan=p.id;await ctx.refresh()
  })
 }
 const t=ctx.editing
 if(op==='archiveTask')return confirmChange('Archive task?',t.title,'Archive',async()=>{await ctx.work('board.save',{...t,archived:true});await ctx.refresh()})
 if(op==='claim'){
  await ctx.work('board.claim',{id,version:t.version,epoch:t.epoch,action:t.claimedBy?'release':'claim'})
  return finish(ctx,t.claimedBy?'Claim released':'Task claimed')
 }
 if(op==='timeline'){
  const data=await ctx.work('board.notes',{id,action:'list'})
  const next=data.before
  const view=modal('Task notes',area('text','New note','',true)+submit('Add note')+'<div id="notes"></div>'+btn('task:'+id,'Back to task','back'),async v=>{
   await ctx.work('board.notes',{id,action:'add',text:v.text,key:uid(),kind:'note'})
   return taskAction('timeline',id,ctx)
  })
  const add=async r=>{
   const el=view.body.querySelector('#notes')
   el.insertAdjacentHTML('beforeend',r.notes.map(n=>`<article class="entry"><small>${esc(n.author)} · ${esc(date(n.created))}</small><p>${esc(n.text)}</p></article>`).join(''))
   if(r.before){
    const b=document.createElement('button');b.textContent='Earlier notes';b.type='button'
    b.onclick=async()=>{const page=await ctx.work('board.notes',{id,action:'list',before:r.before});b.remove();add(page)}
    el.append(b)
   }
  }
  return add(data)
 }
}
