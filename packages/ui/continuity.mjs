// A document can receive both visibility and page-transition events for the
// same return. Only a real unload may release the mounted owner and call UI.
export function retainOwnerWindow({doc=document,win=window,background,resume,dispose,offline}){
 let away=doc.hidden,disposed=false,retry=null,flight=null
 function hide(){
  if(disposed||away)return
  away=true
  win.clearTimeout(retry)
  background()
 }
 function show(force=false){
  if(disposed||doc.hidden||(!away&&!force))return
  const returned=away
  away=false
  if(flight&&!returned)return
  win.clearTimeout(retry)
  const next=Promise.resolve().then(()=>{
   if(!disposed&&!away&&flight===next)return resume(returned)
  }).catch(()=>{
   if(!disposed&&!away&&flight===next)retry=win.setTimeout(()=>show(true),1500)
  }).finally(()=>{if(flight===next)flight=null})
  flight=next
 }
 doc.addEventListener('visibilitychange',()=>doc.hidden?hide():show())
 win.addEventListener('pagehide',event=>{
  hide()
  if(!event.persisted&&!disposed){disposed=true;dispose()}
 })
 win.addEventListener('pageshow',event=>{if(event.persisted)show()})
 win.addEventListener('online',()=>{if(offline())show(true)})
}

// The existing decoder canvas is the only retained image. The same canvas
// follows the expanded tile. It never goes into a browser store.
export function presentCamera(t,{live=false,sampled=false,unavailable=false,status,detail}){
 const holding=!live&&t.hasFrame&&!unavailable
 const label=live?'Live':holding?'Reconnecting':unavailable?'Unavailable':status
 t.button.dataset.state=live?'live':holding?'stale':unavailable?'offline':'pending'
 t.state.textContent=label
 t.state.title=label
 // A hidden native element can stop producing video-frame callbacks in Safari.
 // Leave it rendering below the opaque snapshot until a decoded frame arrives.
 t.video.hidden=sampled
 t.freeze.hidden=!(holding||(sampled&&live))
 t.freeze.toggleAttribute('data-stale',!!holding)
 t.empty.hidden=!!(holding||live)
 t.empty.lastChild.textContent=label
 if(detail)detail.textContent=label
}
