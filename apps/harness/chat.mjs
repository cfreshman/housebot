import {btn,esc,modal,submit,toast,field,ib} from '../../packages/ui/components.mjs'
import {area,choose,date,empty,members,picker,error,uid} from './common.mjs'
export async function chat(ctx){
 await members(ctx)
 const thread=ctx.thread??ctx.prefs.defaultAgent??'local'
 const target=thread||'local'
 ctx.thread=target
 const selected=ctx.members.find(a=>a.key===target)
 const r=await ctx.work('chat',{thread:target,query:ctx.query??''})
 const draft=r.draft
 const reply=ctx.reply
 ctx.chatEntries=r.entries
 const canSend=ctx.info.delivery&&!!selected
 const title=selected?.name??(target==='local'?'Personal notes':target)
 const html=`<div class="dual"><div>
  <div class="spread"><h2>${esc(title)}</h2>${ib('chatSearch','Search messages','scan')}</div>
  ${ctx.query?btn('clearQuery','Clear search','close'):''}
  <div class="chat">${r.before?btn('earlier:'+r.before,'Earlier messages','back'):''}
  ${r.entries.map(m=>entry(ctx,m)).join('')||empty(ctx.query?'No matches.':'No messages in this conversation.')}</div>
  <form id="compose" class="stack">
  ${reply?`<div class="spread"><small>Replying to ${esc(reply.body.slice(0,90))}</small>${ib('clearReply','Cancel reply','close')}</div>`:''}
  <label>${canSend?'Message':'Local note'}<textarea name="message" placeholder="Write here…" required>${esc(draft)}</textarea></label>
  <div class="actions">${submit(canSend?'Send':'Save note')}${btn('saveDraft','Save draft')}<small role="status"></small></div>
  <small>${canSend?'Delivery requires a matching receipt.':target==='local'?'Visible to paired owners of this home.':'No delivery adapter is attached. Notes stay in this workspace.'}</small>
  </form></div><div class="stack">${choose('channel','Conversation',picker(ctx,target),target)}
  ${selected?btn('go:agents','Agent details','agent'):''}
  ${btn('go:settings','Chat settings','settings')}</div></div>`
 return {title:'Chat',eyebrow:ctx.preview?'Sample workspace':'Private workspace',html,mount(root){
   const form=root.querySelector('#compose'),box=form.elements.message
   const status=form.querySelector('[role=status]')
   let timer,chain=Promise.resolve(),done=false,persisted=draft
   function save(){
    clearTimeout(timer);timer=null
    const body=box.value
    return chain=chain.catch(()=>{}).then(async()=>{
      if(body!==persisted){await ctx.work('draft',{thread:target,body});persisted=body}
      if(box.isConnected&&box.value===body)status.textContent=body?'Saved draft':''
    })
   }
   ctx.draftSave=save
   box.oninput=()=>{clearTimeout(timer);status.textContent='';timer=setTimeout(()=>save().catch(error),450)}
   box.onkeydown=e=>{if(ctx.prefs.enterToSend&&e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();form.requestSubmit()}}
   root.querySelector('[name=channel]').onchange=async e=>{
    if(e.target.value===target)return
    ctx.thread=e.target.value;ctx.memberKey=ctx.thread;ctx.reply=ctx.query=null
    box.readOnly=true
    await save();await ctx.refresh()
   }
   form.onsubmit=async e=>{
    e.preventDefault();if(!box.value.trim()||done)return
    const body=box.value
    done=true;box.readOnly=true;form.querySelector('[type=submit]').disabled=true
    try{
     await save()
     await ctx.work('message',{id:uid(),thread:target,body,send:canSend,reply:reply?.id})
     ctx.reply=ctx.query=null;await ctx.refresh()
     root.querySelector('#compose')?.scrollIntoView({block:'nearest'})
    }catch(e){done=false;box.readOnly=false;form.querySelector('[type=submit]').disabled=false;status.textContent=e.message}
   }
   return ()=>{if(timer&&!done)save().catch(error);clearTimeout(timer)}
 }}
}
function entry(ctx,m){
 const previous=ctx.chatEntries.find(x=>x.id===m.reply)
 return `<article class="entry"><div class="spread"><span class="label info">${esc(ctx.prefs.displayName)} · ${esc(m.stage)}</span>
  ${ib('reply:'+m.id,'Reply to message','chat')}</div><small>${esc(date(m.at))}</small>
  ${m.reply?`<blockquote>${esc(previous?.body.slice(0,150)||'Earlier message')}</blockquote>`:''}
  <p>${esc(m.body)}</p><div class="actions">${btn('messageTask:'+m.id,'Create task','tasks')}${btn('messageNote:'+m.id,'Pin to table','layers')}</div></article>`
}
export async function chatAction(op,id,ctx){
 if(op==='saveDraft'){await ctx.draftSave();return toast('Draft saved')}
 if(op==='chatSearch')return modal('Search conversation',field('query','Search text',ctx.query,true)+submit('Search'),async v=>{ctx.query=v.query;await ctx.refresh()})
 if(op==='clearQuery'){ctx.query=null;return ctx.refresh()}
 if(op==='earlier'){
   const r=await ctx.work('chat',{thread:ctx.thread,before:Number(id),query:ctx.query??''})
   ctx.chatEntries.unshift(...r.entries)
   document.querySelector('.chat [data-do^="earlier:"]').remove()
   document.querySelector('.chat').insertAdjacentHTML('afterbegin',(r.before?btn('earlier:'+r.before,'Earlier messages','back'):'')+r.entries.map(m=>entry(ctx,m)).join(''))
   return
 }
 const m=ctx.chatEntries.find(x=>x.id===id)
 if(op==='reply'||op==='clearReply'){
   await ctx.draftSave();ctx.reply=op==='reply'?m:null;await ctx.refresh();ctx.main.querySelector('#compose textarea').focus()
 }
 if(op==='messageTask'||op==='messageNote'){
   const title=m.body.trim().split('\n')[0].slice(0,110)
   if(op==='messageTask')return modal('Create task',field('title','Task',title,true)+submit('Create task'),async v=>{
    await ctx.work('board.save',{id:uid(),kind:'card',version:0,title:v.title,message:m.id,notes:m.body.slice(0,1400)})
    ctx.plan='';ctx.lane='All';ctx.go('tasks')
   })
   return modal('Pin to table',field('title','Title',title,true)+submit('Pin to main table'),async v=>{
    await ctx.work('table.save',{key:uid(),base:0,item:{id:uid(),title:v.title,kind:'note',body:m.body,
      source:{id:m.id,kind:'chat'},x:0,y:0,z:0,width:260,height:150,revision:1}})
    ctx.tableId='table';ctx.go('table')
   })
 }
}
