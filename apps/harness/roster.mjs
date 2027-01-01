import {esc,ib,badge,btn,row} from '../../packages/ui/components.mjs'
import {members,section,empty} from './common.mjs'
import {taskRow} from './tasks.mjs'
import {trackRow} from './tracks.mjs'
export async function agents(ctx){
 const [list,board,tracks]=await Promise.all([members(ctx),ctx.work('board'),ctx.work('tracks')])
 ctx.tracks=tracks
 ctx.board=board
 const selected=list.find(a=>a.key===ctx.memberKey)??list.find(a=>a.busy)??list[0]
 ctx.memberKey=selected?.key;ctx.selectedName=selected?.name
 const status=a=>{
   const label=a.status||a.nativeStatus||(a.available===false?'Offline':'Unknown')
   const bad=a.available===false||/offline|disconnected|unavailable|error|failed|stopped/i.test(label)
   const good=a.busy||a.available===true||/^(ready|online|active|working|connected|running)$/i.test(label)
   return badge(label,bad?'alert':good?'positive':'dim')
 }
 const assigned=selected?board.cards.filter(t=>t.owner===selected.key||t.owner===selected.name):[]
 const related=tracks.filter(t=>t.agent===selected?.key)
 const detail=selected?`<div class="stack focus"><div class="spread"><span class="label">Selected agent</span>${status(selected)}</div>
 <h2 class="personTitle active">${esc(selected.name)}</h2><p>${esc(selected.role)}</p>
 <div class="actions">${btn('agentChat','Open chat','chat','primary')+btn('agentTask','Add task','plus')}</div>
 ${[['Host',selected.host],['Model',selected.model],['Native state',selected.nativeStatus],
 ['Requests',selected.requests],['Waiting',selected.waiting]].filter(([,v])=>typeof v==='string'||typeof v==='number').map(([k,v])=>`<div class="spread metric"><small>${k}</small><strong>${esc(v)}</strong></div>`).join('')}
 ${section('Assigned work',assigned.map(t=>taskRow(ctx,t)).join('')||empty('No assigned tasks.'))}
 ${section('Tracks',related.map(t=>trackRow(ctx,t)).join('')||'',btn('editTrack:new','New track','plus'))}
 </div>`:`<div class="stack"><h2>Local workspace</h2><p>No agent roster connected. Projects, tasks, notes and device settings work independently.</p>${row('go:projects','layers','Projects','Browse local files and decisions')+row('go:tasks','tasks','Tasks','Create a plan or task')}</div>`
 return {title:'Agents',eyebrow:ctx.preview?'Sample workspace':ctx.rosterOffline?'Roster unavailable':list.length+' registered · '+list.filter(a=>a.busy).length+' working',
 tools:ctx.preview?btn('pair','Pair device','scan'):ib('reload','Refresh roster','rotate'),html:`<div class="dual members"><div class="roster">
 ${list.map((a,i)=>`<button class="person ${a.key===selected.key?'selected':''}" aria-pressed="${a.key===selected.key}" data-do="member:${i}">
 <span class="avatar ${a.key===selected.key?'active':a.busy?'info':'dim'}">${esc(a.name?.slice(0,1))}</span><span><strong>${esc(a.name)}</strong><small>${esc([a.role,a.host].filter(Boolean).join(' · '))}</small></span>${status(a)}</button>`).join('')||
  row('go:devices','devices','Paired devices','Review access')+row('go:settings','settings','Preferences','Choose your starting view')}</div>${detail}</div>`}
}
export function selectAgent(ctx,index){
 ctx.memberKey=ctx.members[index]?.key
 return ctx.refresh().then(()=>{if(innerWidth<=1100)scrollTo({top:0,behavior:'smooth'})})
}
