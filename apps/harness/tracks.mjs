import {esc,btn,ib,row,field,modal,submit,toast,badge,tabs} from '../../packages/ui/components.mjs'
import {area,choose,date,empty,count,members,section,error,uid} from './common.mjs'

const states={active:'Active',paused:'Paused',completed:'Completed'}
const agentName=(ctx,key)=>ctx.members.find(a=>a.key===key)?.name||key
const describe=(ctx,t)=>[agentName(ctx,t.agent),count(t.links.length,'link')].join(' · ')
export const trackRow=(ctx,t)=>row('openTrack:'+t.id,'layers',t.title,describe(ctx,t),
 badge(states[t.state],t.state==='paused'?'dim':t.state==='completed'?'positive':'info'))

function linkOptions(ctx){
 return [...ctx.board.plans,...ctx.board.cards].map(({kind,id,title})=>({kind,id,title}))
}
async function edit(ctx,id){
 const t=ctx.tracks.find(t=>t.id===id)||{id:uid(),title:'',objective:'',agent:ctx.memberKey||ctx.members[0]?.key||'',state:'active',revision:0,links:[]}
 const options=ctx.members.map(a=>[a.key,a.name+(a.host?' · '+a.host:'')])
 if(t.agent&&!options.some(([k])=>k===t.agent))options.push([t.agent,agentName(ctx,t.agent)+' · offline'])
 if(!options.length)return modal('No agents available','<p>Connect the roster to start a new agent track. Existing tasks are still available.</p>'+btn('go:tasks','Open tasks'))
 const choices=linkOptions(ctx)
 for(const link of t.links)if(!choices.some(x=>x.kind===link.kind&&x.id===link.id))choices.push({...link,title:'Unavailable '+link.kind})
 const links=choices.map(x=>`<label class="line"><input type="checkbox" name="work" value="${x.kind}/${esc(x.id)}"
   ${t.links.some(l=>l.id===x.id&&l.kind===x.kind)?'checked':''}><span>${x.kind==='card'?'Task':'Plan'} · ${esc(x.title)}</span></label>`).join('')
 const html=field('title','Track name',t.title,true)+choose('agent','Agent',options,t.agent)+area('objective','Objective',t.objective,true)+
  choose('state','State',Object.entries(states),t.state)+
  (links?`<fieldset class="trackLinks"><legend>Linked work</legend>${links}</fieldset>`:'<p class="small">You can link tasks or plans after creating them.</p>')+submit('Save track')
 modal(t.revision?'Edit track':'New track',html,async(v,f)=>{
   const selected=new FormData(f).getAll('work').map(value=>{const [kind,id]=value.split('/');return {kind,id}})
   const r=await ctx.work('track.save',{...t,title:v.title,objective:v.objective,state:v.state,agent:v.agent,links:selected})
   ctx.trackId=r.id;ctx.memberKey=v.agent;ctx.trackState='All'
   if(ctx.key!=='tracks')ctx.go('tracks')
   else await ctx.refresh()
   toast('Track saved')
 })
}
export async function tracks(ctx){
 const [list,board]=await Promise.all([ctx.work('tracks'),ctx.work('board'),members(ctx)])
 ctx.tracks=list;ctx.board=board
 const track=list.find(t=>t.id===ctx.trackId)
 if(!track){
   const active=ctx.trackState??'All'
   const selected=list.filter(t=>active==='All'||states[t.state]===active)
   return {title:'Tracks',eyebrow:count(list.length,'agent track'),tools:btn('editTrack:new','New track','plus','primary'),
    html:tabs(['All',...Object.values(states)],active,'trackState')+(selected.map(t=>trackRow(ctx,t)).join('')||empty('No tracks in this view.'))}
 }
 const links=linkOptions(ctx)
 const timeline=await ctx.work('track.notes',{id:track.id})
 return {title:track.title,eyebrow:agentName(ctx,track.agent)+' · '+states[track.state],tools:btn('openTrack:all','Tracks','back'),
  html:`<div class="dual">
  <div class="stack">${section('Objective','<p>'+esc(track.objective)+'</p>',btn('editTrack:'+track.id,'Edit','settings'))}
  ${section('Linked work',track.links.map(link=>{
   const found=links.find(l=>l.id===link.id&&l.kind===link.kind)
   if(!found)return '<p>Linked '+link.kind+' unavailable.</p>'
   return link.kind==='card'?row('task:'+link.id,'tasks',found.title,'Task'):row('linkedPlan:'+link.id,'layers',found.title,'Plan')
  }).join('')||empty('No linked work.'))}</div>
  <div class="stack">${section('Timeline','<div id="trackNotes"></div>',btn('trackNote:'+track.id,'Add note','plus'))}</div></div>`,
  mount(main){
   const el=main.querySelector('#trackNotes')
   function append(r){
    el.insertAdjacentHTML('beforeend',r.items.map(n=>`<article class="entry"><small>${esc(date(n.created))}</small><p>${esc(n.text)}</p></article>`).join('')||empty('No timeline notes.'))
    if(!r.before)return
    const b=document.createElement('button');b.textContent='Earlier notes'
    b.onclick=async()=>{try{const next=await ctx.work('track.notes',{id:track.id,before:r.before});b.remove();append(next)}catch(e){error(e)}}
    el.append(b)
   }
   append(timeline)
  }}
}
export async function trackAction(op,id,ctx){
 if(op==='editTrack')return edit(ctx,id)
 if(op==='trackState'){ctx.trackState=id;return ctx.refresh()}
 if(op==='openTrack'){
   ctx.trackId=id==='all'?null:id
   if(ctx.key==='tracks')return ctx.refresh()
   return ctx.go('tracks')
 }
 if(op==='linkedPlan'){ctx.plan=id;ctx.lane='All';return ctx.go('tasks')}
 if(op==='trackNote')return modal('Timeline note',area('text','Note','',true)+submit('Add note'),async v=>{
   await ctx.work('track.note',{id,text:v.text});await ctx.refresh()
 })
}
