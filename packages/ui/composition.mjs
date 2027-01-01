// Real application controls are mounted once. Layout changes move the original
// nodes so forms, selection, provider handles and event bindings survive.
export function group(parent,tag,className,children=[]){
 const element=parent.ownerDocument.createElement(tag)
 element.className=className
 element.append(...children.filter(Boolean))
 parent.append(element)
 return element
}
export function mediaDeck(host,room,feeds){
 host.classList.add('hb-media-deck')
 room?.classList.add('hb-card','hb-map')
 if(room&&!feeds)feeds=group(host,'section','camera-section')
 feeds?.classList.add('hb-feeds')
 if(feeds){
  group(feeds,'div','hb-no-video').textContent='No live video available'
  const row=feeds.querySelector('.camstrip,.camera-grid')
  if(row)row.setAttribute('aria-label','Camera feeds')
 }
}
export function arrangePreferences(root){
 const device=root.querySelector('.owner-settings-tools')
 const invitations=root.querySelector('.guest-owner-panel')
 const audio=root.querySelector('[aria-label="Intercom audio preferences"]')
 const host=root.querySelector('[aria-label="Host video"]')?.closest('section')
 if(!device||!host||!invitations||!audio)return
 const desk=group(root,'div','hb-preferences')
 const devices=group(desk,'section','hb-card hb-devices',[device])
 const title=group(devices,'h2','hb-caption');title.textContent='Devices'
 devices.prepend(title)
 const calls=group(desk,'section','hb-card hb-call-options',[host,audio])
 calls.setAttribute('aria-label','Call preferences')
 const sharing=group(desk,'section','hb-card hb-sharing',[invitations])
 sharing.setAttribute('aria-label','Guest access')
}
export function composeWorkspace(doc=document){
 const frame=doc.getElementById('shell'),nav=doc.getElementById('tabs')
 if(!frame||!nav||frame.querySelector('.hb-utilities'))return
 const thread=doc.getElementById('thread'),top=frame.querySelector('.housebot-header')
 const utility=group(top,'nav','hb-utilities')
 utility.setAttribute('aria-label','Workspace tools')
 // Utility pages retain existing IDs, dispatch, sheets and keyboard shortcuts.
 for(const id of ['readerTab','ratings','outputs','settings']){
  const button=doc.getElementById(id)
  if(button)utility.append(button)
 }
 const prefs=doc.getElementById('preferences')
 if(prefs){
   const groups=[...prefs.children].filter(x=>x.matches('.prefGroup,.prefShortcuts'))
   if(groups.length){
    const container=group(prefs,'div','hb-workspace-options')
    prefs.insertBefore(container,groups[0]);container.append(...groups)
   }
 }
 const main=frame.querySelector('#dock')
 if(main)main.classList.add('hb-compose-area')
 const labels={all:'Chat',attention:'Cards',tasksTab:'Tasks',openAgents:'Agents'}
 for(const [id,label]of Object.entries(labels)){
   const b=doc.getElementById(id)
   if(!b)continue
   b.setAttribute('aria-label',label)
   if(id==='openAgents'&&!b.querySelector('.tabWord')){
    const name=group(b,'span','tabWord');name.textContent=label
   }
 }
 const glance=group(thread,'aside','hb-glance')
 glance.hidden=true
 const h=group(glance,'div','hb-glance-head')
 group(h,'h2','').textContent='Agents'
 const show=group(h,'button','hb-open-roster')
 show.type='button';show.textContent='Open';show.onclick=()=>doc.getElementById('openAgents').click()
 group(glance,'div','hb-members')
 for(const id of ['readerTab','ratings','outputs','settings']){
   const button=doc.getElementById(id)
   if(!button)continue
   const label={readerTab:'Reader',ratings:'Scores',outputs:'Outputs',settings:'Settings'}[id]
   group(button,'span','hb-wide-label').textContent=label
 }
 const glyphs={attention:'cards',tasksTab:'kanban'}
 for(const [id,icon] of Object.entries(glyphs)){
  const b=doc.getElementById(id)
  if(!b||b.querySelector('svg'))continue
  const svg=doc.createElementNS('http://www.w3.org/2000/svg','svg')
  svg.setAttribute('aria-hidden','true')
  svg.setAttribute('viewBox','0 0 24 24')
  const path=doc.createElementNS(svg.namespaceURI,'path')
  path.setAttribute('d',icon==='kanban'?'M3 4h18v16H3z M9 4v16M15 4v16':'M4 7h16v13H4z M7 3h10')
  path.setAttribute('stroke','currentColor');path.setAttribute('stroke-width','1.8');path.setAttribute('fill','none')
  svg.append(path);b.prepend(svg)
 }
 const toggle=()=>{utility.hidden=thread.hidden;if(thread.hidden)updateRoster([])}
 toggle()
 new MutationObserver(toggle).observe(thread,{attributes:true,attributeFilter:['hidden']})
}

const handles=new Map()
export function assignedName(id){
 const key=String(id??'')
 const name=handles.get(key)
 if(name)return name
 if(/^(?:pi|worker|mac|local)\//.test(key)||/^[a-f\d-]{32,}$/i.test(key))return 'Assigned'
 return key||'Unassigned'
}
export function updateRoster(members){
 handles.clear()
 for(const member of members??[])if(member.key&&member.name)handles.set(member.key,member.name)
 for(const el of document.querySelectorAll('[data-hb-owner]')){
  const name=assignedName(el.dataset.hbOwner)
  el.textContent=name
  const marker=el.parentElement?.querySelector('.ownerMark')
  if(marker)marker.textContent=name[0].toUpperCase()
 }
 const aside=document.querySelector('.hb-glance'),parent=aside?.querySelector('.hb-members')
 if(!parent)return
 aside.hidden=!members?.length
 if(aside.hidden){parent.replaceChildren();return}
 const items=[...members].filter(m=>m.name&&m.role!=='Tool').sort((a,b)=>Number(!!b.busy)-Number(!!a.busy))
 const signature=JSON.stringify(items.map(m=>[m.key,m.name,m.status,m.busy,m.disabled,m.offline]))
 if(aside.snapshot===signature)return
 aside.snapshot=signature
 const fragment=document.createDocumentFragment()
 for(const row of items){
  const button=group(fragment,'button','hb-agent-quick')
  button.type='button'
  const state=row.busy?'working':row.disabled||row.offline?'offline':'idle'
  button.dataset.condition=state
  group(button,'span','hb-initial').textContent=row.name.trim().slice(0,1).toUpperCase()
  group(button,'strong','').textContent=row.name
  group(button,'small','').textContent=state==='working'?'Working':state==='offline'?'Unavailable':row.status||row.host||''
  button.onclick=()=>{
   document.getElementById('openAgents').click()
   requestAnimationFrame(()=>[...document.querySelectorAll('#agentList [data-agent-key]')].find(b=>b.dataset.agentKey===row.key)?.click())
  }
 }
 parent.replaceChildren(fragment)
}
