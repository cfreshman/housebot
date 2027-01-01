import {badge,esc,ib} from '../../packages/ui/components.mjs'
import {section,date} from './common.mjs'
const metric=(title,value)=>`<div class="spread metric"><span>${esc(title)}</span><strong>${esc(value??'Unknown')}</strong></div>`
const state=s=>{
 const good=['online','healthy','ready','paired','ok'].includes(s)
 const bad=['offline','failed','blocked','attention','error','unavailable'].includes(s)
 return badge(s||'Unknown',good?'positive':bad?'alert':'dim')
}
const status=(label,s)=>`<div class="spread metric"><span>${esc(label)}</span><div>${state(s)}</div></div>`
export async function health(ctx){
 const h=await ctx.read('health')
 const {coordinator,worker,queue,phone,receivers}=h
 return {title:'System health',eyebrow:'Checked · '+date(h.at),tools:ib('reload','Check system health','rotate'),
  html:`<div class="dual"><div class="stack">
   ${section('Coordinator',status('Connection',coordinator.state)+metric('Model',coordinator.model)+
    metric('Worker profiles',worker.registered)+status('Phone',phone.state)+metric('Outgoing',phone.outbox),state(h.state))}
   ${section('Receivers',receivers.map(r=>`<div class="row"><div class="copy"><strong>${esc(r.computer)}</strong>
     <small>${esc([r.mode,r.version,r.seenSeconds==null?null:'Seen '+r.seenSeconds+' s ago'].filter(Boolean).join(' · '))}</small></div>${state(r.state)}</div>`).join('')||'<p>No receiver reports.</p>')}
   </div>${section('Work queue',Object.entries({running:'Running',queued:'Queued',awaitingReview:'Awaiting review',needsInput:'Needs input',paused:'Paused',
   failed:'Failed',interrupted:'Interrupted',blockedCheckpoints:'Blocked checkpoints',waitingResearch:'Awaiting research'}).map(([k,label])=>metric(label,queue[k])).join(''))}</div>`}
}
