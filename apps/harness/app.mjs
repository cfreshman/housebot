import {boot} from '../../packages/ui/app.mjs'
import {connect,name} from './client.mjs'
import {btn,esc,row,field,modal,submit,toast,ib} from '../../packages/ui/components.mjs'
import {members,choose,check,picker,section} from './common.mjs'
import {agents,selectAgent} from './roster.mjs'
import {tasks,taskAction} from './tasks.mjs'
import {projects,projectAction} from './projects.mjs'
import {chat,chatAction} from './chat.mjs'
import {table,tableAction} from './table.mjs'
import {schedules,scheduleAction} from './automations.mjs'
import {tracks,trackAction} from './tracks.mjs'
import {health} from './health.mjs'

const nav=[['agents','Agents','agent'],['chat','Chat','chat'],['tasks','Tasks','tasks'],['devices','Devices','devices'],['more','More','more']]
const more=[['projects','Projects','layers','Source copies, search and decisions'],['tracks','Tracks','agent','Agent objectives, linked work and timelines'],['table','Table','location','Spatial notes and collections'],
 ['automations','Automations','clock','Schedules and local queue'],['settings','Settings','settings','Defaults, messages and access']]

async function initialize(ctx){
 ctx.work=async(operation,args={})=>{
  const result=await ctx.rpc('harness.workspace',{operation,args})
  if(result.error)throw Error(result.error)
  return result.result
 }
 ctx.prefs=await ctx.work('settings')
 ctx.memberKey=ctx.prefs.defaultAgent
 return ctx.prefs.defaultView
}
async function settings(ctx){
 ctx.prefs=await ctx.work('settings')
 const p=ctx.prefs
 return {title:'Settings',eyebrow:ctx.preview?'Sample workspace':'Home workspace',tools:ib('reload','Refresh settings','rotate'),
 html:`<div class="dual"><div class="stack">${section('Preferences',row('preferences','settings',p.displayName,'Start on '+p.defaultView+' · sort by '+p.sort)+
 row('preferences','chat','Chat and previews',p.enterToSend?'Enter submits':'Enter adds a line')+
 row('go:devices','devices','Paired devices',ctx.devices.length+' in this home'))}</div><div class="stack">
  ${section('Connections',(ctx.info.providers?.health?row('go:health','stats','System health','Coordinator, receivers and queue'):'')+
  row('access','agent','Agent access',ctx.info.delivery?'Delivery adapter attached':ctx.info.providers?.agents?'Read-only controller':'Local workspace')+
 row('pair','scan','Pair a device','Shared enrollment')+
 row('other','room','Open housebot','Home and sensors'))}
 <p class="small">${ctx.preview?'Preview data ends with this session.':'Local changes are shared by paired owners of this home.'}</p></div></div>`}
}
async function preferences(ctx){
 await members(ctx)
 const p=ctx.prefs
 modal('Preferences',field('displayName','Display name',p.displayName,true)+
 choose('defaultView','Open on',[['agents','Agents'],['chat','Chat'],['tasks','Tasks'],['projects','Projects'],['table','Table']],p.defaultView)+
 choose('defaultAgent','Default conversation',picker(ctx,p.defaultAgent),p.defaultAgent||'local')+
 choose('sort','Task order',[['updated','Recently updated'],['priority','Highest priority'],['due','Due date']],p.sort)+
 check('hideCompleted','Hide completed tasks in All',p.hideCompleted)+check('showPreviews','Show task details',p.showPreviews)+
 check('enterToSend','Enter submits a message or note',p.enterToSend)+submit('Save preferences'),async v=>{
   ctx.prefs=await ctx.work('settings.save',{...v,enterToSend:!!v.enterToSend,hideCompleted:!!v.hideCompleted,showPreviews:!!v.showPreviews,version:p.version})
   ctx.thread=ctx.prefs.defaultAgent;ctx.memberKey=ctx.thread;ctx.reply=null;ctx.query='';ctx.lane='All'
   await ctx.refresh();toast('Preferences saved')
 })
}
async function render(ctx){
 const views={agents,chat,tasks,projects,tracks,health,table,automations:schedules,settings}
 return (views[ctx.key]||agents)(ctx)
}
async function action(op,[id],ctx){
 if(op==='member')return selectAgent(ctx,id)
 if(['editTrack','trackState','openTrack','linkedPlan','trackNote'].includes(op))return trackAction(op,id,ctx)
 if(op==='agentChat'){
   ctx.thread=ctx.memberKey;ctx.reply=null;ctx.query='';return ctx.go('chat')
 }
 if(op==='agentTask'){ctx.taskOwner=ctx.selectedName;ctx.plan='';return taskAction('task','new',ctx)}
 if(op==='preferences')return preferences(ctx)
 if(op==='access')return modal('Agent access','<p>Board access, device enrollment and agent execution are separate. A linked computer or a roster entry cannot grant execution rights. This workspace starts no model or worker.</p>'+btn('close','Done'))
 if(['task','lane','plan','filterPlan','archiveTask','claim','timeline'].includes(op))return taskAction(op,id,ctx)
 if(['project','projectNote','projectFile','projectFind','file','match','seal','projectTask'].includes(op))return projectAction(op,id,ctx)
 if(['earlier','saveDraft','reply','clearReply','messageTask','messageNote','chatSearch','clearQuery'].includes(op))return chatAction(op,id,ctx)
 if(['note','newTable','tableSettings','archiveNote','findNote','clearNote','zoomTable'].includes(op))return tableAction(op,id,ctx)
 if(['schedule','history','cancelSchedule'].includes(op))return scheduleAction(op,id,ctx)
}
boot({nav,more,connect,name,harness:true,initialize,render,action}).catch(e=>document.querySelector('main').textContent=e.message)
