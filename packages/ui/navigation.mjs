// A tab's initial position is the start of the list, or the newest message
// in a conversation. Preserve the view itself and its nested scrolling element.
export function retainedTabs({current,enter,refresh,scroll,home=()=>0}){
 const positions=new Map(),pending=new Map()
 let epoch=0
 const remember=id=>{
  const node=scroll(id)
  if(node)positions.set(id,[node.scrollLeft,node.scrollTop])
 }
 const resume=id=>{
  const node=scroll(id),position=positions.get(id)
  if(!node||!position)return
  node.scrollTo({left:position[0],top:position[1],behavior:'instant'})
 }
 async function tap(id){
  const active=current()
  if(id!==active){
    remember(active)
    const ticket=++epoch
    await enter(id)
    if(ticket!==epoch||current()!==id)return
    resume(id)
    requestAnimationFrame(()=>{if(ticket===epoch&&current()===id)resume(id)})
    return 'switch'
  }
  const node=scroll(id)
  if(node){
    const top=home(id,node)
    if(Math.abs(node.scrollTop-top)>1||Math.abs(node.scrollLeft)>1){
     ++epoch
     node.scrollTo({top,left:0,behavior:'smooth'})
     return 'start'
    }
  }
  if(pending.has(id))return pending.get(id)
  ++epoch
  const action=Promise.resolve().then(()=>refresh(id)).then(()=>'refresh').finally(()=>pending.delete(id))
  pending.set(id,action)
  return action
 }
 return {tap,remember,resume,clear(){epoch++;positions.clear()}}
}
export function bindTabs(target,controller){
 for(const tab of target.querySelectorAll('[data-view]')){
   tab.onclick=()=>controller.tap(tab.dataset.view)
 }
}
