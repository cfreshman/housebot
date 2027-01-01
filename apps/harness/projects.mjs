import {btn,esc,field,modal,row,submit,toast,badge} from '../../packages/ui/components.mjs'
import {area,choose,confirmChange,count,date,empty,error,section,uid} from './common.mjs'
import {taskRow} from './tasks.mjs'
const fileSize=n=>n>=1024?(n/1024).toFixed(1)+' KB':n+' B'
async function collect(ctx,op,args={}){
 const rows=[]
 let offset=0
 do{
   const r=await ctx.work(op,{...args,offset,limit:100})
   rows.push(...r.items)
   offset=r.nextOffset
 }while(offset!=null)
 return rows
}
export async function projects(ctx){
 if(!ctx.projectId){
   ctx.projects=await collect(ctx,'project_list')
   return {title:'Projects',eyebrow:count(ctx.projects.length,'local project'),tools:btn('project:new','New project','plus','primary'),
    html:ctx.projects.map(p=>row('project:'+p.project,'layers',p.title,[p.origin,count(p.count,'file'),fileSize(p.bytes)].filter(Boolean).join(' · '),badge(p.sealed?'Sealed':'Draft',p.sealed?'':'info'))).join('')||
      empty('Create a local project to organize text files, decisions and tasks.')}
 }
 const project=ctx.projectId
 const [p,files,notes,board]=await Promise.all([ctx.work('project_info',{project}),collect(ctx,'project_files',{project}),collect(ctx,'project_notes',{project}),ctx.work('board')])
 Object.assign(ctx,{project:p,files,board})
 const tasks=board.cards.filter(c=>c.plan===project)
 return {title:p.title,eyebrow:'Project · '+(p.sealed?'sealed baseline':'draft '+p.version),
   tools:btn('project:all','Projects','back'),
   html:`<div class="dual"><div class="stack"><p>${esc([p.origin,p.ref,count(p.count,'file'),fileSize(p.bytes)].filter(Boolean).join(' · '))}</p>
   <div class="actions">${p.sealed?badge('Immutable'):btn('projectFile','Add files','plus','primary')+(files.length?btn('seal','Seal baseline','check'):'')}
   ${files.length?btn('projectFind','Search text','scan'):''}</div>
   ${section('Files',files.map((f,i)=>row('file:'+i,'layers',f.path,fileSize(f.bytes))).join('')||empty('Add files from your device or paste UTF-8 text.'))}
   ${section('Project notes',notes.map(n=>`<article class="entry"><span class="label">${esc(n.kind)} · ${esc(date(n.at))}</span><p>${esc(n.text)}</p></article>`).join('')||empty('Keep goals and decisions here.'),btn('projectNote','Add note','plus'))}</div>
   <div class="stack">${section('Tasks',tasks.map(t=>taskRow(ctx,t)).join('')||empty('No linked tasks.'),btn('projectTask','New task','plus'))}
   <details><summary>Baseline details</summary><p>Updated ${esc(date(p.updated))}</p><small class="mono">${esc(p.digest)}</small></details></div></div>`}
}
async function openFile(ctx,path,start){
 const {body}=modal(path,'<pre class="file"></pre><button type="button" class="button">Load more</button>')
 const pre=body.querySelector('pre'),more=body.querySelector('button')
 let page=start?{start}:{offset:0}
 async function next(){
  more.disabled=true
  try{
    const result=await ctx.work('project_read',{project:ctx.projectId,path,...page})
    pre.textContent+=result.content
    page={offset:result.nextOffset}
    more.hidden=result.nextOffset===null
  }finally{more.disabled=false}
 }
 more.onclick=()=>next().catch(error)
 await next()
}
export async function projectAction(op,id,ctx){
 const project=ctx.projectId,p=ctx.project
 if(op==='project'){
  if(id==='new')return modal('New project',field('title','Project name','',true)+field('origin','Source or label')+field('ref','Revision or branch')+submit('Create project'),async a=>{
   const r=await ctx.work('project_create',{...a,requestKey:uid()});ctx.projectId=r.project;await ctx.refresh()
  })
  ctx.projectId=id==='all'?null:id;return ctx.refresh()
 }
 if(op==='projectNote')return modal('Project note',choose('kind','Kind',['goal','decision','constraint','finding','verification'].map(s=>[s,s]),'decision')+area('text','Note','',true)+submit('Add note'),async v=>{
  await ctx.work('project_note',{...v,project,requestKey:uid()});await ctx.refresh()
 })
 if(op==='projectTask'){
   if(!ctx.board.plans.some(plan=>plan.id===project))await ctx.work('board.save',{kind:'plan',id:project,title:p.title.slice(0,110),version:0})
   ctx.plan=project
   return (await import('./tasks.mjs')).taskAction('task','new',ctx)
 }
 if(op==='projectFile'){
   return modal('Add project files',`<p class="small">These text copies stay in the private home workspace. Exclude credentials. Existing paths cannot be replaced.</p>
    <label>Select text files<input type="file" name="files" multiple></label>
    ${field('path','Or enter a relative path')+area('content','Pasted content')+submit('Add files')}`,async(v,f)=>{
     const files=[]
     for(const file of f.elements.files.files)files.push({path:file.name,content:new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer())})
     if(v.path)files.push({path:v.path,content:v.content})
     if(!files.length)throw Error('Select files or enter a path.')
     let version=p.version
     for(let i=0;i<files.length;i+=160){
      const r=await ctx.work('project_add',{project,version,files:files.slice(i,i+160),requestKey:uid()})
      version=r.version
     }
     await ctx.refresh();toast(count(files.length,'file')+' added')
   })
 }
 if(op==='seal')return confirmChange('Seal this baseline?',p.title+' · '+count(p.count,'file')+'. After sealing you can read and search the files, but cannot add to this baseline.','Seal baseline',async()=>{
   await ctx.work('project_seal',{project,version:p.version,count:p.count,digest:p.digest,requestKey:uid()});await ctx.refresh()
 })
 if(op==='file')return openFile(ctx,ctx.files[id].path)
 if(op==='match'){const r=ctx.matches[id];return openFile(ctx,r.path,r.line)}
 if(op==='projectFind'){
   const {body}=modal('Search project','<form class="stack">'+field('query','Find text','',true)+submit('Search')+'</form><div id="results"></div>')
   body.querySelector('form').onsubmit=async e=>{
    e.preventDefault()
    const el=body.querySelector('#results')
    const query=e.currentTarget.elements.query.value
    try{
     let offset=0;ctx.matches=[];el.textContent='Searching…'
     const next=async()=>{
       const r=await ctx.work('project_search',{project,query,offset})
       if(!offset)el.replaceChildren()
       for(const hit of r.items){
        const n=ctx.matches.push(hit)-1
        el.insertAdjacentHTML('beforeend',row('match:'+n,'layers',hit.path+' · line '+hit.line,hit.excerpt))
       }
       offset=r.nextOffset
       if(offset!=null){
        const b=document.createElement('button');b.textContent='More results'
        b.onclick=()=>{b.remove();next().catch(error)};el.append(b)
       }else if(!ctx.matches.length)el.textContent='No matches.'
     };await next()
    }catch(e){el.textContent=e.message}
   }
 }
}
