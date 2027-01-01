import {btn,ib,esc,field,modal,row,submit,toast} from '../../packages/ui/components.mjs'
import {area,choose,check,item,confirmChange,count,uid,error} from './common.mjs'
import {tableQuery,zoomCamera,occupiedBounds} from '../../harness/store/table-data.mjs'
const camera=new Map()
export async function table(ctx){
 const {tables,items}=await ctx.work('table')
 ctx.tables=tables
 const current=ctx.currentTable=tables.find(t=>t.id===ctx.tableId&&!t.archived)||tables[0]
 ctx.tableId=current.id
 const nodes=ctx.nodes=tableQuery(items.filter(n=>n.table===current.id),{search:ctx.noteSearch||null})
 const html=`<div class="actions tableControls">${choose('tableId','Table',tables.filter(t=>!t.archived).map(t=>[t.id,t.name]),current.id)}
 ${btn('newTable','New table','plus')+ib('tableSettings','Table settings','settings')+ib('findNote','Find notes','scan')}</div>
 <div class="spread"><small>${esc(current.description)}</small>
 <div class="actions">${btn('zoomTable:in','+')}${btn('zoomTable:out','−')}${btn('zoomTable:fit','Fit')}</div></div>
 ${ctx.noteSearch?btn('clearNote','Clear search','close'):''}
 <div class="surface" aria-label="Spatial notes"><div class="plane">${nodes.map((n,i)=>`<button data-do="note:${i}" data-key="${i}" class="memo" style="left:${n.x}px;top:${n.y}px;width:${n.width}px;height:${n.height}px;z-index:${n.z}"><strong>${esc(n.title)}</strong><small>${esc(n.body)}</small></button>`).join('')}</div>
 ${nodes.length?'':'<p>Add a note to begin.</p>'}</div><p class="small">Drag a note to move it. Drag empty space to pan.</p>
 <div class="noteList">${nodes.map((n,i)=>row('note:'+i,'layers',n.title,n.body.slice(0,110))).join('')}</div>`
 return {title:'Table',eyebrow:count(nodes.length,'note'),tools:btn('note:new','New note','plus','primary'),html,
 mount(root){
   root.querySelector('[name=tableId]').onchange=e=>{ctx.tableId=e.target.value;ctx.noteSearch=null;ctx.refresh()}
   const outer=root.querySelector('.surface'),plane=root.querySelector('.plane')
   const w=outer.clientWidth,h=outer.clientHeight
   const fit=()=>{
     const box=occupiedBounds(nodes)
     return box?{x:(box.x1+box.x2)/2,y:(box.y1+box.y2)/2,scale:Math.max(.12,Math.min(1.2,(w-36)/(box.x2-box.x1),(h-36)/(box.y2-box.y1)))}:{x:0,y:0,scale:1}
   }
   let view=camera.get(current.id)||fit()
   function paint(){plane.style.transform='scale('+view.scale+') translate('+(-view.x)+'px,'+(-view.y)+'px)';camera.set(current.id,view)}
   paint()
   ctx.zoom=how=>{view=how==='fit'?fit():zoomCamera(view,w,h,{x:w/2,y:h/2},how==='in'?1.25:.8);paint()}
   let drag=null,block=false
   outer.onpointerdown=e=>{
     const b=e.target.closest('.memo')
     drag={x:e.clientX,y:e.clientY,view,b,el:b||outer,point:b?nodes[b.dataset.key]:null}
     drag.el.setPointerCapture(e.pointerId)
     block=false
   }
   outer.onpointermove=e=>{
     if(!drag)return
     const dx=e.clientX-drag.x,dy=e.clientY-drag.y
     if(!block&&Math.hypot(dx,dy)<5)return
     block=true
     if(drag.b){
       drag.pos={x:drag.point.x+dx/view.scale,y:drag.point.y+dy/view.scale}
       drag.b.style.left=drag.pos.x+'px';drag.b.style.top=drag.pos.y+'px'
     }else{view={...view,x:drag.view.x-dx/view.scale,y:drag.view.y-dy/view.scale};paint()}
   }
   outer.addEventListener('click',e=>{if(block){block=false;e.preventDefault();e.stopPropagation()}},true)
   outer.onpointercancel=()=>{drag=null;ctx.refresh()}
   outer.onpointerup=async()=>{
     const d=drag;drag=null
     if(d?.pos){
       try{await persist(ctx,d.point,d.pos);toast('Position saved')}catch(e){error(e)}
       await ctx.refresh()
     }
   }
 }}
}
function persist(ctx,n,value){
 const base=n.revision
 return ctx.work('table.save',{key:uid(),base,item:{...n,...value,revision:base+1,editedBy:ctx.prefs.displayName}})
}
export async function tableAction(op,id,ctx){
 const t=ctx.currentTable
 if(op==='zoomTable')return ctx.zoom(id)
 if(op==='findNote')return modal('Find a note',field('search','Search this table',ctx.noteSearch,true)+submit('Find'),async v=>{
  ctx.noteSearch=v.search;camera.delete(t.id);await ctx.refresh()
 })
 if(op==='clearNote'){ctx.noteSearch='';camera.delete(t.id);return ctx.refresh()}
 if(op==='newTable'||op==='tableSettings'){
  const table=op==='newTable'?{id:uid(),name:'',description:'',importance:50,hue:220,revision:0}:t
  return modal(op==='newTable'?'New table':'Table settings',field('name','Table name',table.name,true)+area('description','Description',table.description,true)+
  (table.id==='table'?'':item('importance','Importance','number',table.importance,'min="0" max="100" required'))+submit('Save table'),async v=>{
   const metadata={...table,...v,importance:Number(v.importance??100),revision:table.revision+1}
   await ctx.work('table.metadata',{metadata,base:table.revision,key:uid()})
   ctx.tableId=table.id;ctx.noteSearch='';await ctx.refresh()
  })
 }
 if(op==='archiveNote'){
   return confirmChange('Archive note?',ctx.note.title,'Archive',async()=>{await persist(ctx,ctx.note,{archived:true});await ctx.refresh()})
 }
 if(op==='note'){
   const columns=innerWidth<=760?1:3
   const n=ctx.note=id==='new'?{id:uid(),title:'',table:t.id,body:'',kind:'note',revision:0,x:(ctx.nodes.length%columns)*290,y:Math.floor(ctx.nodes.length/columns)*182,z:ctx.nodes.length,width:265,height:160,author:ctx.prefs.displayName}:ctx.nodes[id]
   return modal(n.revision?'Edit note':'New note',field('title','Title',n.title,true)+area('body','Note',n.body)+
    choose('table','Table',ctx.tables.filter(v=>!v.archived).map(v=>[v.id,v.name]),n.table)+
    '<div class="twocol">'+item('x','X','number',n.x,'step="any"')+item('y','Y','number',n.y,'step="any"')+'</div>'+
    submit('Save note')+(n.revision?btn('archiveNote','Archive note'):''),async v=>{
      await persist(ctx,n,{...v,x:Number(v.x),y:Number(v.y)})
      ctx.tableId=v.table;ctx.noteSearch='';camera.delete(v.table);await ctx.refresh()
    })
 }
}
