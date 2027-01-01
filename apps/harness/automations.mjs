import {btn,esc,row,badge,field,modal,submit,toast} from '../../packages/ui/components.mjs'
import {describeSchedule} from './schedule.mjs'
import {area,choose,check,item,confirmChange,count,members,picker,date,empty} from './common.mjs'
const two=x=>String(x).padStart(2,'0')
const localDate=ms=>{const d=new Date(ms);return new Date(+d-d.getTimezoneOffset()*60000).toISOString().slice(0,16)}
const days=['Sun','Mon','Tue','Wed','Thu','Fri','Sat']
export async function schedules(ctx){
 ctx.schedules=await ctx.work('schedule.list')
 return {title:'Automations',eyebrow:count(ctx.schedules.length,'schedule'),tools:btn('schedule:new','Schedule','plus','primary'),
 html:`<p class="small">Local queue · no agent runner attached. Review due entries here. Nothing is sent to an external agent.</p>
 ${ctx.schedules.map((s,i)=>row('schedule:'+i,'clock',s.title,describeSchedule(s.schedule)+' · '+(s.enabled?(s.next?'Next '+date(s.next):'No further time set'):'Paused'),badge(s.enabled?'Enabled':'Paused',s.enabled?'':'dim'))).join('')||empty('Create a schedule to track work locally.') }`}
}
export async function scheduleAction(op,id,ctx){
 const existing=ctx.schedules[id]
 if(op==='cancelSchedule')return confirmChange('Cancel schedule?',existing.title,'Cancel schedule',async()=>{
  await ctx.work('schedule.cancel',{id:existing.id,version:existing.version});await ctx.refresh()
 })
 if(op==='history'){
  const runs=await ctx.work('schedule.history',{id:existing.id})
  return modal('Schedule history',runs.map(r=>`<p>${esc(date(r.due))} · ${esc(r.state)}</p>`).join('')||empty('No runs queued.'))
 }
 await members(ctx)
 const a=existing||{agent:ctx.prefs.defaultAgent||'local',enabled:true,title:'',context:'shared',busy:'queue'}
 const s=a.schedule||{kind:'weekly',days:[0,1,2,3,4,5,6],hour:9,minute:0,zone:Intl.DateTimeFormat().resolvedOptions().timeZone}
 const kind=s.kind
 const html=area('title','Instruction',a.title,true)+choose('agent','Queue for',picker(ctx,a.agent,'Local queue'),a.agent)+
 choose('kind','When',[['weekly','Weekly or daily'],['once','Once'],['interval','Interval'],['event','Event']],kind)+
 `<div class="stack" data-kind="weekly">
 <div class="days">${days.map((d,i)=>check('day'+i,d,s.days?.includes(i)??true)).join('')}</div>
 ${item('time','Time','time',two(s.hour??9)+':'+two(s.minute??0))}
 ${field('zone','Time zone',s.zone??Intl.DateTimeFormat().resolvedOptions().timeZone)}</div>
 <div class="stack" data-kind="once interval">${item('start','Start','datetime-local',localDate(s.at??s.startAt??Date.now()+3600000))}</div>
 <div class="twocol" data-kind="interval">${item('minutes','Minutes','number',s.everyMs?s.everyMs/60000:60,'min=".00001" step="any"')+item('count','Runs · blank for unlimited','number',s.count??'','min="1"')}</div>
 <div class="stack" data-kind="event">${field('topic','Event topic',s.topic)}<small>No event source connected in this build.</small></div>`+
 choose('context','Context',[['shared','Shared'],['fresh','Fresh']],a.context)+choose('busy','When busy',[['queue','Queue'],['discard','Skip']],a.busy)+
 check('enabled','Enabled in the local queue',a.enabled)+submit('Save schedule')+(existing?btn('history:'+id,'Run history')+btn('cancelSchedule:'+id,'Cancel schedule'):'')
 const {body}=modal(existing?'Edit schedule':'New schedule',html,async v=>{
   let schedule
   if(v.kind==='weekly'){
    const [hour,minute]=v.time.split(':').map(Number)
    schedule={kind:v.kind,hour,minute,days:days.map((_,i)=>i).filter(i=>v['day'+i]),zone:v.zone}
   }else if(v.kind==='event')schedule={kind:v.kind,topic:v.topic,condition:s.condition??null}
   else if(v.kind==='once')schedule={kind:v.kind,at:Date.parse(v.start)}
   else schedule={kind:v.kind,everyMs:Math.round(Number(v.minutes)*60000),startAt:Date.parse(v.start),count:v.count?Number(v.count):null}
   await ctx.work('schedule.save',{id:a.id,version:a.version,title:v.title,enabled:!!v.enabled,busy:v.busy,context:v.context,agent:v.agent,schedule})
   await ctx.refresh();toast('Schedule saved')
 })
 const change=()=>body.querySelectorAll('[data-kind]').forEach(n=>n.hidden=!n.dataset.kind.split(' ').includes(body.querySelector('[name=kind]').value))
 body.querySelector('[name=kind]').onchange=change;change()
}
