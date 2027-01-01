import {stationMirrorPanel} from './station-mirror-panel.mjs?v=2026.12.28.236'
import {createRecipientCheck,chooseRecipient,eligibleManualCheck,directRecipient} from './manual-recipient.mjs'
import {automationPanel} from './automations.mjs?v=2026.12.26.219'
import {recallPanel} from './recall.mjs'
import {installPanels,showPanel,closePanels} from './panels.mjs'
import {gallery} from './outputs.mjs'
import {readRecording} from './recording-data.mjs'
import {recordings,capturePart,annotatePart,finalizeRecordingParts,uploadParts,parallelCapture} from './recordings.mjs?v=2026.12.26.219'
import {usagePanel} from './usage.mjs'
import {safetyCard,safetyOpen,safetyButtons,safetyDecisionPayload} from './ingress-safety.mjs'
import {settingsHealthPanel} from './settings-health.mjs'
import {hibernatePanel} from './hibernate.mjs?v=2026.12.26.219'
import {createWorkspace} from './board.mjs?v=2026.12.26.219'
import {tableRefList,tableRefLabel,tableRefBody,tableRefCaption,tableImageSource} from './table-refs.mjs'
import {appPermissions} from './app-permissions.mjs'
import {macPictures} from './pictures.mjs'
import {agentsPanel,agentSubtitle,desktopName} from './agents.mjs?v=2026.12.26.219'
import {meterView} from './readings.mjs'
import {voiceNotes} from './audio-notes.mjs'
import {documents,documentReader} from './documents.mjs'
import {geometry} from './bloom.mjs'
import './markdown-it.min.js'
import {ripple} from './ripple.mjs'
import {packPhotos,unpackPhotos,maxPhotos,albumLimit,identity,channel,agreement,encode,decode,fingerprint,hash,pastChannels,companionOffer,importCompanion} from './keys.mjs'
import {get,put,clear,queueRecording,commitSentRecording,prepareRecordingUpload,removeRecordingUpload} from './store.mjs?v=2026.12.26.219'
import {fastFinal,finalizingBytes,waitVerifiedFinal,queueMicFrame,phoneMicStats} from './fast-final.mjs?v=2026.12.26.219'
import {nowPlayingPanel} from './now-playing.mjs?v=2026.12.26.219'
import {realtimeClient} from './socket-client.mjs?v=2026.12.26.219'
import {preparePhoto,upload,download} from './photo.mjs'
import {browserSpeech,pcSpeech} from './speech.mjs'
import {scanner} from './scanner.mjs'
import {sharedHarnessWorkspace} from './shared-harness-workspace.mjs'
import {createTablePane as createSharedTablePane} from './table-pane.mjs'
let sharedWorkspace=null,sharedOlder=null,sharedBoard=null,sharedRecipients=[],sharedTarget=null,sharedReply=null,sharedPending=new Map(),sharedStatusTimer=null,sharedSending=false,sharedComposerRefresh=null,sharedRouteRefresh=null,sharedQuery='',sharedSearchGeneration=0,sharedRefreshTimer=null,sharedRefreshing=false,sharedCapabilities={},sharedTaskView='cards',sharedTableId='table',sharedTablePane=null,sharedApprovalUI=null,sharedOwnerIdentity=null,sharedReceiptLabels=new Map(),sharedDraftRequest=null
const $=id=>document.getElementById(id)
const el=(name,cls='',text='')=>{const node=document.createElement(name);node.className=cls;node.textContent=text;return node}
const ios=/iPad|iPhone|iPod/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1)
const installed=matchMedia('(display-mode: standalone)').matches||navigator.standalone===true
const release='2026.12.26.219'
const routeModes=['local','cloud','auto']
const destination=to=>typeof to==='string'&&(routeModes.includes(to)||to==='coordinator'||/^(?:worker|local|mac|runtime|pi)\/.+/.test(to))?to:'auto'
const playableVoice=note=>note?.engine==='THVN'||note?.engine==='Supertonic 3'&&/^(?:[MF][1-5]|layered)$/.test(note.voice)||
  note?.engine==='Mac personal speech'&&note.voice==='owner'
let preferredRoute='auto',recentDirectRoutes=new Map()
document.addEventListener('keydown',e=>{if(e.key==='Tab')document.documentElement.classList.add('keyboard')},true)
document.addEventListener('pointerdown',()=>document.documentElement.classList.remove('keyboard'),true)
let jarvisRequest=null,jarvisTimer,jarvisRefresh,jarvisKnown=false
async function askJarvis(enabled){
 if(!linked||!keys||!$('preferences').open)return
 const channel=keys,op=typeof enabled==='boolean'
 if(jarvisRequest&&!op)return
 const request={id:null,op};jarvisRequest=request
 clearTimeout(jarvisTimer)
 if(op||!jarvisKnown){$('jarvisStatus').textContent=op?'Updating PC.':'Checking PC.';$('jarvisEnabled').disabled=true}
 try{
   const env=await channel.seal({kind:op?'jarvisControl':'jarvisStatusRequest',body:'Jarvis',...(op?{enabled}:{})})
   if(!linked||keys!==channel||jarvisRequest!==request)return
   request.id=env.id
   jarvisTimer=setTimeout(()=>{if(jarvisRequest===request){jarvisRequest=null;$('jarvisEnabled').disabled=!jarvisKnown;$('jarvisStatus').textContent='PC did not respond. Reopen Settings to check.'}},10000)
   await api('live',env,AbortSignal.timeout(6000))
   controller?.abort();idle(20)
 }catch{if(jarvisRequest===request){jarvisRequest=null;clearTimeout(jarvisTimer);$('jarvisEnabled').disabled=!jarvisKnown;$('jarvisStatus').textContent='PC unavailable.'}}
}
function jarvisState(item){
 if(!jarvisRequest?.id||item.reply!==jarvisRequest.id||typeof item.enabled!=='boolean')return
 jarvisRequest=null;clearTimeout(jarvisTimer);jarvisKnown=true
 $('jarvisEnabled').checked=item.enabled;$('jarvisEnabled').disabled=false
 const label={off:'Off',waiting:'Waiting for paired PC',starting:'Starting',ready:'Waiting for Hey Jarvis',listening:'Listening',transcribing:'Transcribing',error:'Detector unavailable'}[item.phase]||'Unknown'
 $('jarvisStatus').textContent=(item.failed?'Could not change setting. ':'')+label
 clearTimeout(jarvisRefresh)
 if($('preferences').open&&item.enabled)jarvisRefresh=setTimeout(()=>void askJarvis(),3500)
}
let liveSequence=0,ackLive=false,liveInput
const bars=Array.from({length:17},()=>{const bar=el('span');$('inputLevel').append(bar);return bar})
function paintLevel(level){
 const first=bars.shift()
 first.style.height=Math.round(2+24*Math.pow(level,.7))+'px'
 bars.push(first);$('inputLevel').append(first)
 $('recorder').style.setProperty('--level',String(level))
 $('inputLevel').setAttribute('aria-valuenow',String(Math.round(100*level)))
}
function openLive(turn){
 const packet={id:crypto.randomUUID(),turn,sequence:0,seen:-1,backlog:0,chain:Promise.resolve(),missing:false}
 packet.finalPromise=new Promise(resolve=>{packet.resolveFinal=resolve})
 liveInput=packet
 controller?.abort();idle(10)
 return packet
}
function streamChunk(packet,audio,done=false,tail=false){
 const owner=keys
 queueMicFrame(packet,audio,done,tail,{encode,release,isCurrent:()=>liveInput===packet&&keys===owner,
   seal:msg=>{if(keys!==owner)throw Error('Pairing changed');return owner.seal(msg)},
   send:env=>{if(keys!==owner)throw Error('Pairing changed');return api('live',{...env,micLane:true},AbortSignal.timeout(4000))}})
}
function receiveMicPreview(item,packet){
  if(!liveInput||!dictating||item.session!==liveInput.id)return
  if(item.kind==='micFinalizing'){
    const received=finalizingBytes(liveInput,item,packet)
    if(received!==null)liveInput.finalizingBytes=received
    return
  }
  if(item.kind!=='preview'||!Number.isSafeInteger(item.part)||item.part<0||typeof item.body!=='string')return
  const final=fastFinal(liveInput,item,packet)
  // Final may race a same-part partial. Always accept the valid complete final
  // once; never regress preview beyond a completed final.
  if(final&&!liveInput.acceptedFinal){liveInput.acceptedFinal=true;liveInput.seen=Math.max(liveInput.seen,item.part);liveInput.resolveFinal(final);updateText(item.body);return}
  if(liveInput.acceptedFinal||item.part<=liveInput.seen||item.final===true)return
  liveInput.seen=item.part;updateText(item.body)
}
function closeLive(){
 if(liveInput){streamChunk(liveInput,null,true);liveInput=null}
}
let draftParts=[],parallelMic=null,noteVoice=null
// Ranges stay in the encrypted draft. Only an affirmative flag goes to the model.
// Keep dictation independent of whether a browser can supply a separate audio file.
let spokenRanges=[],draftText='',selection
function clearSpoken(){
 spokenRanges=[];draftText='';selection=null;draftParts=[]
}
function restoreSpoken(m,text){
 draftText=text;selection=null
 spokenRanges=m.spokenRanges??(text&&m.clips?.length?[[0,text.length]]:[])
}
function updateSpoken(){
 const text=$('text').value,old=draftText,edit=selection
 selection=null;draftText=text
 if(!spokenRanges.length)return
 // Keep only portions outside the replaced selection, accounting for inserts.
 const delta=text.length-old.length
 let start=0,end=old.length
 if(edit&&edit[0]!==edit[1]&&edit[1]+delta>=edit[0]&&text.startsWith(old.slice(0,edit[0]))&&text.endsWith(old.slice(edit[1]))){
   ;[start,end]=edit
 }else{
   while(start<text.length&&text[start]===old[start])start++
   while(end>start&&end+delta>start&&text[end-1]===old[end-1])end--
 }
 spokenRanges=spokenRanges.flatMap(([a,b])=>[[a,Math.min(b,start)],[Math.max(a,end)+delta,b+delta]])
   .filter(([a,b])=>b>a&&text.slice(a,b).trim())
 if(!spokenRanges.length){draftParts=[];void put('draftRecordings',null)}
}
$('text').addEventListener('beforeinput',e=>{selection=[e.target.selectionStart,e.target.selectionEnd]})
function markVoice(value){
 noteVoice=value||null
 $('chosenVoice').hidden=!noteVoice
 $('chosenVoice').querySelector('span').textContent=noteVoice?.name||''
}
$('chosenVoice').onclick=()=>{markVoice(null);saveDraft();fit()}
let voiceSend=false,finishTimer,voiceClipped=false,dictationId=0
let earlier=new Map()
const Recognizer=window.SpeechRecognition||window.webkitSpeechRecognition
let speech=null,dictating=false,finishing=false,baseText='',voiceReply=null,voiceTimeout
const names={local:'Local',cloud:'Cloud',auto:'Auto',codex:'Fox',luna:'Crab',terra:'Terra',sol:'Sol',astra:'Fox',spark4:'Hares',qwen4:'Turtle',system:'turtle-hares',you:'You'}
const receipts=new Map(),deliveryTimes=new Map()
const forkKey='worker/gpt-6.3-astra/fork/xhigh'
// The first Fork controller sent some unkeyed replies and marks as Astra.
// Only recover a direct, explicitly addressed request. Keep other senders intact.
const forkRequests=new Set()
function directFork(id){
 return forkRequests.has(id)&&!fanoutLabel(id)
}
// Fanout routing metadata describes the message, never a thinking agent.
const fanoutPhase=phase=>phase==='multiple'||phase==='recipient'
const fanoutCount=id=>Math.max(0,...(deliveryTimes.get(id)||[]).filter(e=>e.phase==='multiple').map(e=>e.count||0),new Set((deliveryTimes.get(id)||[]).filter(e=>e.phase==='recipient').map(e=>e.agentKey||e.label)).size)
const fanoutLabel=id=>fanoutCount(id)>1?'Multiple ×'+fanoutCount(id):null
function matchingAgent(a,b){
 if(a.agentKey&&b.agentKey)return a.agentKey===b.agentKey
 return !!a.label&&a.label===b.label
}
function answerIdentity(message){return activityIdentity(message.agentLabel||names[message.author]||message.author,message.agentKey)}
function hasActivityAnswer(id,identity,at){
 return history.some(m=>!m.ongoing&&m.author!=='you'&&m.reply===id&&m.at>=at&&(!fanoutLabel(id)||matchingAgent(identity,answerIdentity(m))))
}
function activityKey(ref,identity){for(const [key,stream] of activities)if(stream.reply===ref&&matchingAgent(stream,identity))return key;return JSON.stringify([ref||null,identity.agentKey||identity.label])}
const receiptTime=at=>new Date(at).toLocaleTimeString([],{hour:'numeric',minute:'2-digit',second:'2-digit'})
// The worker mark belongs to the message. Ordinary activity ending or a late
// coordinator read must not erase it. A withdrawal explicitly closes it.
const phaseOrder=['received','queued','delivered','steered','opened','blocked','idle','handoffFailed','assigned','accepted','withdrawn']
const workerPhase=phase=>['assigned','accepted','handoffFailed'].includes(phase)
let lastReceiptRefresh=0
async function refreshReceipts(){
 if(!linked||!keys||document.hidden||!history.some(m=>m.author==='you')||Date.now()-lastReceiptRefresh<5000)return
 lastReceiptRefresh=Date.now()
 try{
   const request=await keys.seal({kind:'receiptSync',body:'Delivery history'})
   await api('live',request,AbortSignal.timeout(7500))
 }catch{lastReceiptRefresh=0}
}
function receiptLabel({phase,label,agentKey,recipientStatus},id){
 if(workerPhase(phase)&&(agentKey===forkKey||!agentKey&&label==='Astra'&&directFork(id)))label='Fork'
 else label=desktopName(agentKey,label)
 // Labels come from the authenticated paired-PC receipt, including named Pi agents.
 const name=typeof label==='string'&&label.trim()&&label.length<=100&&!/[\x00-\x1f\x7f]/.test(label)?label.trim():'PC'
 if(phase==='recipient')return name+' · '+recipientStatus
 return ({received:'Received on PC',queued:'Queued on PC',delivered:'Delivered to '+name,steered:'Steered on '+name,opened:'Read on '+name,
   assigned:'Sent to '+name,accepted:'Acknowledged by '+name,handoffFailed:'Check handoff to '+name,blocked:'Needs attention',idle:'Closed',withdrawn:'Withdrawn'})[phase]
}
async function recordReceipt(item,persist=true){
 const id=item.reply,phase=item.phase
 if(!id||!phaseOrder.includes(phase)&&!fanoutPhase(phase))return
 const events=deliveryTimes.get(id)||[]
 const at=item.observedAt||item.at||Date.now(),agentKey=item.agentKey||item.key
 if(phase==='multiple'){
   if(!Number.isSafeInteger(item.count)||item.count<1)return false
   const prior=events.find(e=>e.phase==='multiple')
   if(prior&&prior.count>=item.count)return false
   if(prior)events.splice(events.indexOf(prior),1)
   events.push({phase,at,count:item.count})
 }else if(phase==='recipient'){
   if(!agentKey||!item.label||!item.recipientStatus)return false
   const prior=events.find(e=>e.phase==='recipient'&&e.agentKey===agentKey)
   if(prior&&prior.at>at||prior?.recipientStatus===item.recipientStatus)return false
   if(prior)events.splice(events.indexOf(prior),1)
   events.push({phase,at,label:item.label,agentKey,recipientStatus:item.recipientStatus})
 }else{
   const same=e=>e.phase===phase&&(!fanoutLabel(id)&&!item.member&&!agentKey||matchingAgent(e,{agentKey,label:item.label}))
   if(events.some(same))return false
   events.push({phase,at,label:item.label,agentKey})
 }
 // Routing events are kept separate from the ordered ordinary receipt chain.
 events.sort((a,b)=>phaseOrder.indexOf(a.phase)-phaseOrder.indexOf(b.phase)||a.at-b.at)
 deliveryTimes.set(id,events)
 if(deliveryTimes.size>160)deliveryTimes.delete(deliveryTimes.keys().next().value)
 // A reload as soon as the handoff label appears must see its receipt.
 if(persist)await put('messagePhases',[...deliveryTimes]).catch(()=>{})
 const last=events.filter(e=>!fanoutPhase(e.phase)).at(-1)
 const done=!last||['idle','withdrawn'].includes(last.phase)||!workerPhase(last.phase)&&history.some(m=>m.author!=='you'&&m.reply===id)
 delivery(id,fanoutLabel(id)||(done?null:receiptLabel(last,id)+' · '+receiptTime(last.at)))
 if(selectedMessage?.id===id&&$('messageActions').open)showTiming(selectedMessage)
 return true
}
async function restoreReceipts(item){
 if(!Array.isArray(item.events)||item.events.length>128)return
 let changed=false
 for(const e of item.events){
   if(!e||typeof e.reply!=='string'||!Number.isSafeInteger(e.observedAt)||!fanoutPhase(e.phase)&&!workerPhase(e.phase)&&!['idle','withdrawn','opened','steered','delivered'].includes(e.phase))continue
   if(await recordReceipt(e,false))changed=true
 }
 if(changed)await put('messagePhases',[...deliveryTimes]).catch(()=>{})
}
function showTiming(m){
 const lines=$('timing')
 lines.replaceChildren()
 const add=(what,at)=>{
   if(!at)return
   lines.append(el('span','',what),el('time','',receiptTime(at)))
 }
 add(m.author==='you'?'Sent':'Received',m.at)
 if(m.author==='you'){
   const response=history.find(r=>r.author!=='you'&&r.reply===m.id)
   const chronology=deliveryTimes.get(m.id)||[]
   for(const e of chronology)if(e.phase!=='multiple'&&(e.phase!=='idle'||!response&&!chronology.some(v=>workerPhase(v.phase))))add(receiptLabel(e,m.id),e.at)
   if(response)add('Answered',response.at)
 }
 lines.hidden=!lines.childElementCount
}
const activities=new Map()
function delivery(id,label){
 if(!id)return
 label=fanoutLabel(id)||label
 if(label)receipts.set(id,label)
 else receipts.delete(id)
 const node=$('m-'+id)
 if(!node)return
 const stamp=node.querySelector('.delivery')
 if(!stamp)return
 const b=$('conversation'),position=beforeChange(b)
 stamp.textContent=label||'';stamp.hidden=!label
 restoreReading(b,position)
}
let activityCollapsed=true,activitySelection=null
function renderActivityDetail(){
 const detail=$('activityLines'),stream=activities.get(activitySelection)
 detail.replaceChildren()
 if(!stream){detail.append(el('p','','This activity has finished.'));return}
 const group=el('section','activityGroup')
 const request=history.find(m=>m.id===stream.reply)
 group.append(el('strong','',stream.label))
 if(request)group.append(el('div','activityRequest',request.body.slice(0,120)))
 for(const text of stream.lines)group.append(el('p','',text))
 detail.append(group)
}
$('activityDetail').addEventListener('close',()=>{activitySelection=null;renderActivity()})
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&activities.size)renderActivity()})
function renderActivity(){
 if($('activityDetail').open)renderActivityDetail()
 const bar=$('activity')
 bar.hidden=!activities.size
 bar.replaceChildren()
 const streams=[...activities.values()]
 const members=[...new Map(streams.map(stream=>[stream.agentKey||stream.label,stream])).values()]
 const names=members.map(stream=>stream.label)
 const multiple=streams.length>1
 bar.dataset.group=String(multiple)
 if(!streams.length){activityCollapsed=true;return}
 if(multiple){
   const flip=()=>{activityCollapsed=!activityCollapsed;renderActivity()}
   const header=el('div','activityHeader')
   const status=names.length>1?names.length+' agents thinking':names[0]+' · '+streams.length+' tasks'
   const hasDetail=streams.some(stream=>{
     const latest=String(stream.lines.at(-1)||'').trim()
     return latest&&!/^thinking[.…]*$/i.test(latest)
   })
   const summary=el(hasDetail?'button':'div','activeNames')
   const marks=el('span','activityDots')
   for(const stream of members)marks.append(agents.face(stream.label,stream.agentKey,true))
   summary.append(marks,el('b','',status))
   if(!hasDetail){
     activityCollapsed=true
     header.append(summary)
     bar.append(header)
     return
   }
   const toggle=el('button','activityToggle')
   toggle.innerHTML='<svg aria-hidden="true"><use href="/icons.svg#caret-down"/></svg>'
   for(const button of [summary,toggle]){
     button.type='button'
     button.setAttribute('aria-expanded',String(!activityCollapsed))
     button.setAttribute('aria-label',(activityCollapsed?'Expand':'Collapse')+' activity for '+names.join(', '))
     button.onclick=flip
   }
   header.append(summary,toggle)
   bar.append(header)
   if(activityCollapsed)return
 }else activityCollapsed=true
 const previews=el('div','activityPreviews')
 for(const [key,stream] of activities){
   const line=el('button','activityLine'),body=el('span','activityPreview')
   line.type='button';line.dataset.phase=stream.phase
   line.setAttribute('aria-haspopup','dialog')
   for(const text of stream.lines.slice(-1))body.append(el('span','activityText',text))
   line.append(agents.face(stream.label,stream.agentKey,true),el('strong','',stream.label),body)
   line.onclick=()=>{
     activitySelection=key
     renderActivityDetail()
     $('activityDetail').showModal()
   }
   previews.append(line)
 }
 bar.append(previews)
}
function clearActivity(key){
 const expired=activities.get(key)
 clearTimeout(expired?.timer)
 activities.delete(key)
 renderActivity()
}
function activityIdentity(label,key,reply){
 if(!key&&label==='Astra'&&directFork(reply))key=forkKey
 label=desktopName(key,label)
 const local=key||(/^(?:qwen4(?:\b.*)?|turtle)$/i.test(label)?'local/qwen4':/^(?:spark(?:-x2\.6(?:\b.*)?|4)?|hares|rabbits)$/i.test(label)?'local/spark4':undefined)
 return {label:local===forkKey?'Fork':local==='local/qwen4'?'Turtle':local==='local/spark4'?'Hares':label,agentKey:local}
}
async function announce(item){
 if(item.phase==='suggestion')return
 const id=item.reply,{label,agentKey}=activityIdentity(item.label&&item.label!=='Codex'?item.label:'Astra',item.agentKey,id)
 await recordReceipt(item)
 if(fanoutPhase(item.phase))return
 if(['received','queued','delivered','steered','opened'].includes(item.phase)||workerPhase(item.phase))return
 const key=activityKey(id,{label,agentKey})
 if(item.phase==='idle'||item.phase==='withdrawn'){
   if(fanoutLabel(id)){for(const [k,v] of activities)if(v.reply===id&&matchingAgent(v,{label,agentKey})&&v.at<=(item.observedAt||Infinity))clearActivity(k)}
   else if(!id||item.member){if((activities.get(key)?.at||0)<=(item.observedAt||Infinity))clearActivity(key)}
   else for(const [k,v] of activities)if(v.reply===id&&v.at<=(item.observedAt||Infinity))clearActivity(k)
   return
 }
 if(activities.get(key)?.at>item.observedAt)return
 if(id&&hasActivityAnswer(id,{label,agentKey},item.observedAt||item.at||0))return
 const stream=activities.get(key)||{label,reply:id,lines:[],}
 if(agentKey)stream.agentKey=agentKey
 clearTimeout(stream.timer)
 if(stream.lines.at(-1)!==item.body&&!(item.image&&stream.lines.includes(item.body)))stream.lines.push(item.body)
 stream.lines=stream.lines.slice(-30)
 stream.phase=item.phase
 stream.at=item.observedAt||item.at||Date.now()
 stream.timer=setTimeout(()=>clearActivity(key),120000)
 activities.set(key,stream)
 renderActivity()
}
let self,keys,info,quote,filter=false,who='auto',loop,notifier,busy=false,syncing=false,linked=false,history=[],pending=[],lastRead=0,controller
const reg='serviceWorker' in navigator?navigator.serviceWorker.register('/worker.js',{scope:'/',updateViaCache:'none'}).then(()=>navigator.serviceWorker.ready).catch(()=>null):Promise.resolve(null)
async function clearDelivered(){
  if(document.visibilityState!=='visible')return
  try{await navigator.clearAppBadge?.()}catch{}
  try{
    const registration=await reg
    if(!registration?.getNotifications||document.hidden)return
    for(const n of await registration.getNotifications())if(!document.hidden)try{n.close()}catch{}
  }catch{}
}
for(const event of ['focus','pageshow'])window.addEventListener(event,clearDelivered)
document.addEventListener('visibilitychange',clearDelivered)
void clearDelivered()
let attached=null,choosing=false,tableAttachments=[]
function paintTableAttachments(){
 const strip=$('tableAttachments');strip.replaceChildren();strip.hidden=!tableAttachments.length
 for(const ref of tableAttachments){const chip=el('span','tableAttachmentChip');chip.append(el('span','',tableRefLabel(ref)));const remove=el('button','','×');remove.type='button';remove.setAttribute('aria-label','Remove '+tableRefLabel(ref));remove.onclick=()=>{if(busy||dictating||finishing)return;tableAttachments=tableAttachments.filter(r=>r!==ref);paintTableAttachments();saveDraft();fit()};chip.append(remove);strip.append(chip)}
}
function addTableRefs(node,m){const refs=tableRefList(m.tableRefs);if(!refs.length)return;const strip=el('div','tableAttachments');for(const ref of refs){const b=el('button','tableAttachmentLink',tableRefLabel(ref));b.type='button';b.onclick=()=>{if(trail.open)trail.close();navigation.visit('tasksTab');workspace.openTableRef(ref)};strip.append(b)}node.append(strip)}
async function attachFromTable(value){
 if(!linked||busy||choosing||dictating||finishing)throw Error('Finish the current message first.')
 if(value.kind==='table-snip'){if(!await attachPhotos([new File([value.blob],'table-snip.png',{type:'image/png'})]))return;}
 else{const refs=tableRefList([...tableAttachments,value]);if(!refs.length||refs.length<=tableAttachments.length){toast('Already attached, or attachment limit reached.');return}tableAttachments=refs;paintTableAttachments();saveDraft()}
 $('all').click();fit();sizeDock()
}
const photos=new Map(),loadingPhotos=new Map(),shownPhotos=new Set()
const autoPhoto=window.IntersectionObserver&&new IntersectionObserver(entries=>{
 for(const e of entries)if(e.isIntersecting){
   autoPhoto.unobserve(e.target)
   if(e.target.isConnected)void e.target.loadInline?.()
 }
})
function reportPhoto(img,id){
 img.onload=async()=>{
   try{
     await img.decode()
     await new Promise(requestAnimationFrame)
     if(!img.isConnected||document.hidden||!img.naturalWidth||shownPhotos.has(id))return
     const rect=img.getBoundingClientRect()
     if(!rect.width||rect.bottom<=0||rect.top>=innerHeight)return
     await api('live',await keys.seal({kind:'photoVisible',reply:id,body:'Displayed',release}),AbortSignal.timeout(5000))
     shownPhotos.add(id)
   }catch{}
 }
}
function viewPhoto(url){
 $('zoom').src=url
 if(!$('lightbox').open)$('lightbox').showModal()
}
$('dismissPhoto').onclick=()=>$('lightbox').close()
$('lightbox').addEventListener('close',()=>{if(!$('lightbox').open)$('zoom').removeAttribute('src')})
function paintPhotos(){
 for(const [strip,full] of [[$('regularStrip'),false],[$('recordAttachment'),true]]){
   if(full&&recorder.open&&recorder.dataset.phase==='sending')continue
   strip.replaceChildren()
   for(const [i,image] of (attached||[]).entries()){
     const frame=el('div','photoTile')
     const preview=messageButton('',()=>viewPhoto(image.url),'tileView')
     preview.setAttribute('aria-label','View photo '+(i+1))
     const img=new Image();img.src=image.url;img.alt='Attached photo '+(i+1)
     const remove=messageButton('',()=>dropPhoto(false,image),'tileRemove')
     remove.innerHTML='<svg aria-hidden="true"><use href="/icons.svg#x"/></svg>'
     remove.setAttribute('aria-label','Remove photo '+(i+1))
     if(!i){
       preview.id=full?'recordPreview':'photoPreview'
       remove.id=full?'recordRemove':'remove'
       img.id=full?'recordThumb':'thumb'
     }
     preview.append(img);frame.append(preview,remove);strip.append(frame)
   }
 }
 $('attachment').hidden=!attached
 if(!recorder.open||recorder.dataset.phase!=='sending')$('recordAttachment').hidden=!attached
}
function dropPhoto(keep=false,image){
 if(choosing||!attached||!keep&&(busy||finishing||voiceSend))return
 const index=image?attached.indexOf(image):0
 if(index<0)return
 for(const old of attached.splice(index,image?1:attached.length))if(!keep)URL.revokeObjectURL(old.url)
 if(!attached.length)attached=null
 paintPhotos();route(attached?who:(cardRecipient??preferredRoute));fit()
 if(dictating&&recorder.open)followTranscript(true)
}
let pickerTurn
$('attach').onclick=()=>{
 if(dictating&&(!inlineMode()||finishing||voiceSend))return
 if(dictating&&who==='local'){$('route').click();return}
 pickerTurn=dictating?dictationId:undefined
 $('file').value='';$('file').click()
}
$('file').onchange=()=>attachPhotos([...$('file').files],pickerTurn)
function pastePhoto(event){
 if(!linked||event.defaultPrevented||event.type==='beforeinput'&&event.inputType!=='insertFromPaste')return
 const data=event.clipboardData||event.dataTransfer
 if(!data)return
 let files=Array.from(data.files||[]).filter(f=>f.type?.startsWith('image/'))
 if(!files.length)files=Array.from(data.items||[]).filter(i=>i.kind==='file'&&i.type?.startsWith('image/')).map(i=>i.getAsFile?.()).filter(Boolean)
 if(!files.length)return
 event.preventDefault()
 void attachPhotos(files,dictating?dictationId:undefined)
}
$('text').addEventListener('paste',pastePhoto)
$('text').addEventListener('beforeinput',pastePhoto)
async function attachPhotos(files,turn){
 if(!files.length||choosing||busy||finishing||dictating&&(turn!==dictationId||voiceSend))return
 choosing=true;$('attach').disabled=true;fit()
 const batch=[]
 try{
   if(files.length+(attached?.length||0)>maxPhotos)throw Error('Choose up to '+maxPhotos+' photos per message.')
   for(const file of files){
     batch.push(await preparePhoto(file))
     if(turn!==undefined&&(turn!==dictationId||!dictating||voiceSend||finishing))return
   }
   const next=[...(attached||[]),...batch]
   if(next.reduce((n,img)=>n+img.blob.size+4,0)>albumLimit)throw Error('Select fewer photos to stay under 19 MB.')
   attached=next;batch.length=0
   paintPhotos();route(who)
   if(dictating)followTranscript(true)
   const strip=recorder.open?$('recordAttachment'):$('regularStrip')
   strip.scrollLeft=strip.scrollWidth
   return true
 }catch(error){
   if(turn===dictationId&&recorder.open)recordNotice(error.message)
   else toast(error.message)
 }finally{
   for(const image of batch)URL.revokeObjectURL(image.url)
   choosing=false;$('attach').disabled=false;fit()
 }
}
// Older attachments used "Photo" as the text field required by the relay.
const onlyPhoto=m=>!!m.photo&&m.body==='Photo'&&m.photo.captioned!==true
// Shared image loader; Table cards reference pictures already available to Chat.
async function photoURLs(m){
 const owner=keys,device=self,count=m.photo.count||1,desktop=m.author!=='you'
 if(!linked||!owner)return []
 if(photos.has(m.id))return photos.get(m.id)
 if(!loadingPhotos.has(m.id)){
   const local=pending.find(p=>p.envelope.id===m.id)
   const request=local?.photo?owner.photoOpen(local.photo,m.id,'phone',count>1?'album':'photo'):download(device,earlier.get(m.device)||owner,m.id,count,desktop?'pc':'phone')
   loadingPhotos.set(m.id,Promise.resolve(request).finally(()=>loadingPhotos.delete(m.id)))
 }
 const buffer=await loadingPhotos.get(m.id)
 if(keys!==owner||self!==device||!linked)return []
 const urls=photos.get(m.id)||unpackPhotos(buffer,count).map(bytes=>URL.createObjectURL(new Blob([bytes],{type:'image/jpeg'})))
 photos.set(m.id,urls)
 return urls
}
async function resolveTableImage(item){
 if(!linked)return null
 const owner=keys
 const source=tableImageSource(item,pictures.merge(history))
 if(!source)return null
 const {message:m,index,kind}=source
 const url=kind==='mac'?await pictures.fetchURL(m):(await photoURLs(m))[index]
 return linked&&keys===owner?url||null:null
}
function addPhoto(target,m){
 target.classList.toggle('imageOnly',onlyPhoto(m))
 const count=m.photo.count||1,desktop=m.author!=='you'
 const row=el('div','sentPhotos')
 function thumbnails(urls){
   row.replaceChildren()
   for(const [index,url] of urls.entries()){
     const btn=messageButton('',()=>viewPhoto(url),'picture')
     const img=new Image()
     if(desktop)reportPhoto(img,m.id)
     img.src=url;img.alt='Photo '+(index+1)
     btn.append(img);row.append(btn)
   }
 }
 if(photos.has(m.id))thumbnails(photos.get(m.id))
 else{
   async function load(open){
     try{
       btn.disabled=true;btn.textContent='Opening…'
       const urls=await photoURLs(m)
       if(!urls.length)return
       thumbnails(urls)
       if(open)viewPhoto(urls[0])
     }catch{btn.textContent='Retry photo';btn.disabled=false}
   }
   const btn=messageButton(count>1?'View '+count+' photos':'View photo',()=>load(true),'picture')
   row.append(btn)
   if(desktop&&autoPhoto){
     if(m.photo.width&&m.photo.height)btn.style.minHeight=Math.min(240,innerWidth*.56*m.photo.height/m.photo.width)+'px'
     btn.loadInline=()=>load(false);autoPhoto.observe(btn)
   }
 }
 target.append(row)
}
function toast(s){clearTimeout(notifier);$('toast').textContent=s;$('toast').hidden=false;notifier=setTimeout(()=>$('toast').hidden=true,4300)}
async function httpApi(path,data={},signal){
 const init={cache:'no-store',credentials:'omit',redirect:'error',signal}
 if(path!=='info'){
   init.method='POST'
   init.headers={'content-type':'application/json'}
   if(self?.token)init.headers['x-th-key']=self.token
   init.body=JSON.stringify({device:self?.code,...data})
 }
 const r=await fetch('/v1/'+path,init)
 const v=await r.json()
 if(!r.ok)throw Object.assign(new Error(path.startsWith('automation-')&&typeof v.reason==='string'?v.reason:v.error||'Request failed'),{status:r.status})
 return v
}
function show(s){$('notice').textContent=s}
const manualRecipient=createRecipientCheck({send:box=>api('live',box,AbortSignal.timeout(6500))})
let socketWake=false
const realtime=realtimeClient({
 url:location.origin.replace(/^http/,'ws')+'/realtime/v1',
 ticket:()=>httpApi('socket-ticket',{},AbortSignal.timeout(5000)),
 enabled:()=>linked&&!document.hidden&&!!self?.code,
 onWake:()=>{socketWake=true;if(!syncing){controller?.abort();idle(0)}},
 onMedia:async packet=>{
   const reader=keys,device=self?.code
   if(!linked||!reader||!device||packet?.from!=='pc'||packet.device!==device||!Number.isSafeInteger(packet.seq))return
   const item=await reader.open(packet)
   if(!linked||reader!==keys||self?.code!==device||item.id!==packet.id)return
   if(item.kind==='manualRecipientResult')manualRecipient.receive(item)
   else if(item.kind==='nowPlayingState')nowPlaying.receive(item,packet.seq)
   else if(['agentList','agentPortrait','agentStopResult','agentPublicActivity'].includes(item.kind))await agents.receive(item,packet)
 },
 onMic:async packet=>{
   const reader=keys,device=self?.code
   if(!linked||!reader||!device||packet?.from!=='pc'||packet.device!==device||!Number.isSafeInteger(packet.seq))return
   const item=await reader.open(packet)
   if(linked&&reader===keys&&self?.code===device&&item.id===packet.id&&['preview','micFinalizing'].includes(item.kind))receiveMicPreview(item,packet)
 },
 onRain:m=>nowPlaying.receiveRain(m),
 onConnection:ready=>{if(!linked)return;nowPlaying.rainConnection(ready);if(ready){realtime.sendRain({type:"rainMediaSubscribe"});void agents.refresh()}controller?.abort();idle(0)}
})
async function api(path,data={},signal){
 if(realtime.ready()&&realtime.supports(path))return realtime.request(path,{device:self?.code,...data},signal)
 return httpApi(path,data,signal)
}
function idle(ms=3000){clearTimeout(loop);if(!document.hidden)loop=setTimeout(linked?sync:check,ms)}
async function disconnectHere(){
 stationMirror.stop()
 realtime.stop();nowPlaying.stop()
 if(trail.open)trail.close();readings.reset();agents.reset();notes.reset();recorded.reset();markVoice(null);clearSpoken();parallelMic?.cancel()
 reports.reset()
 outputs.reset()
 pictures.reset()
 computerApprovals.reset()
 clearTimeout(loop);controller?.abort()
 const s=await (await reg)?.pushManager?.getSubscription().catch(()=>null);if(s)await s.unsubscribe().catch(()=>{})
 navigation?.reset();await clear();location.reload()
}
function joinScreen(){
 $('starting').hidden=true
 $('route').hidden=true;$('scan').hidden=ios&&!installed
 $('gate').hidden=false;$('thread').hidden=true;$('settings').hidden=true
 $('join').hidden=false;$('join').disabled=false;$('pairing').hidden=true
 $('companionJoin').hidden=ios;$('companionPanel').hidden=true
 $('gateTitle').textContent='Connect your phone'
 $('hint').textContent='One private thread for ideas, work in progress and decisions.'
 $('status').textContent='Messages'
 if(ios&&!installed){
   $('gateTitle').textContent='Add to Home Screen'
   $('hint').textContent='Install the web app to receive messages when Safari is closed.'
   $('install').hidden=false;$('join').hidden=true
 }
}
function drawCode(){
 $('scan').hidden=true
 $('gateTitle').textContent='Pair this device'
 $('hint').textContent='Send this code to Codex in your existing conversation. Approve only a device you recognize.'
 $('code').textContent=self.code.match(/.{4}/g).join(' · ')
 $('pairing').hidden=false;$('join').hidden=true;$('companionPanel').hidden=true
 const remaining=Math.ceil((self.expires-Date.now())/60000)
 $('expires').textContent='Waiting for approval · '+Math.max(1,remaining)+' min left'
}
async function copy(){try{await navigator.clipboard.writeText(self.code.match(/.{4}/g).join('-'));toast('Pairing code copied')}catch{toast('Read the three groups to Codex.')}}
$('copyCode').onclick=$('code').onclick=copy
$('cancelJoin').onclick=async()=>{clearTimeout(loop);await clear();self=null;joinScreen();show('Pairing cancelled on this device.')}
async function enroll(companion=false){
   info=await api('info')
   const fresh=companion?await identity(true):self||await identity(),h=await hash(fresh.token)
   const r=await api('join',{pk:fresh.pk,hash:h})
   if(r.code!==await fingerprint(info.pk,fresh.pk,h))throw Error('Pairing code mismatch.')
   if(linked&&r.code!==self.code)throw Error('Existing pairing does not match this PC.')
   self={...fresh,desk:info.pk,code:r.code,expires:r.expires,vapid:info.vapid}
   await put('device',self)
   return self
}
scanner({enroll,api,ownerPair:async invitation=>{if(!await enterSharedWorkspace(invitation))throw Error('Workspace unavailable')},success:async()=>{
 if(!linked)await check()
 if(linked){$('reader').close();$('preferences').close();toast('Paired with your PC')}
}})
async function showCompanion(){
 const [{companionQR},offer]=await Promise.all([import('./companion-qrcode.mjs'),companionOffer(self,self.code)])
 await companionQR($('companionQR'),offer)
 $('pairing').hidden=true;$('join').hidden=true;$('scan').hidden=true;$('companionPanel').hidden=false
 $('gateTitle').textContent='Scan with your phone'
 $('hint').textContent='Approve this desktop from the already paired phone. Your conversation stays synchronized.'
}
$('companionJoin').onclick=async()=>{
 $('companionJoin').disabled=true
 try{
   await enroll(true);self.companion=true;await put('device',self)
   await showCompanion();idle(1800)
 }catch(e){show(e.message||'Could not create the companion link.');$('companionJoin').disabled=false}
}
scanner({enroll,api,companion:true,success:async raw=>{
 const next=await importCompanion(raw),current=self
 if(!linked||!current||next.desk!==current.desk||next.code!==await fingerprint(current.desk,next.pk,await hash(next.token)))throw Error('This link belongs to a different computer.')
 const prior=current.archive?JSON.parse((await keys.open(JSON.parse(current.archive))).body):[]
 const oldAgreement=encode(await agreement(current,current.desk))
 const archiveList=new Map(prior);archiveList.set(current.code,oldAgreement);archiveList.delete(next.code)
 const nextKeys=await channel(next,next.desk,'pc',next.code)
 const archive=await nextKeys.seal({body:JSON.stringify([...archiveList])},'backlog')
 await api('replace',{...next,previous:current.code,archive,companion:true})
 next.paired=true;next.vapid=current.vapid;next.archive=JSON.stringify(archive)
 linked=false;controller?.abort();await put('device',next)
 location.reload()
}})
$('join').onclick=async()=>{
 $('join').disabled=true;show('Creating the key on this device…')
 try{
   await enroll();show('');drawCode();idle(1800)
 }catch(e){show(e.status?e.message:'Could not pair. Check your connection and enable device storage.');$('join').disabled=false}
}
async function check(){
 if(!self||linked)return
 const current=self
 try{
   const r=await api('status')
   if(!self||self!==current)return
   if(r.paired){
     if(r.code!==self.code||r.pk!==self.desk)throw Error('The computer identity changed.')
     self.paired=true;self.archive=r.archive;await put('device',self);await enter();return
   }
   if(!r.waiting){await clear();self=null;joinScreen();show('That code expired. Request a fresh one.');return}
   if(self.companion){show('');idle(3500);return}
   drawCode();show('')
 }catch(e){show('Waiting for a connection…')}
 idle(3500)
}
const groupTime=t=>new Date(t).toLocaleTimeString([],{hour:'numeric',minute:'2-digit'})
const messageButton=(text,fn,cls='option')=>{const b=el('button',cls,text);b.type='button';b.onclick=fn;return b}
// Follow only while the reader is at the actual end. Keep the position of a
// visible bubble across row changes, even when the same scrollTop would show
// different text. A user scroll always supersedes an earlier measurement.
let reading,scrollIntent=0
const nearBottom=()=>{
 const b=$('conversation')
 return b.scrollHeight-b.clientHeight-b.scrollTop<1
}
function readingPosition(b){
 const scroll=b.scrollTop
 if(nearBottom())return {pane:b,scroll,end:true}
 const top=b.getBoundingClientRect().top
 const rows=b.querySelectorAll('article[id]')
 let low=0,high=rows.length
 while(low<high){
   const mid=(low+high)>>1
   if(rows[mid].getBoundingClientRect().bottom<=top)low=mid+1
   else high=mid
 }
 const row=rows[low]
 const target=row?.querySelector('.bubble')||row
 return {pane:b,scroll,id:row?.id,y:target?.getBoundingClientRect().top-top}
}
function beforeChange(b){
 return reading?.pane===b&&reading.scroll===b.scrollTop?reading:readingPosition(b)
}
function restoreReading(b,point){
 if(point.end){scrollEnd();return}
 const row=point.id&&$(point.id)
 const target=row&&(row.querySelector('.bubble')||row)
 if(target&&b.contains(row)){
   const delta=target.getBoundingClientRect().top-b.getBoundingClientRect().top-point.y
   if(Math.abs(delta)>.5)b.scrollTop+=delta
 }else if(b.scrollTop!==point.scroll)b.scrollTop=point.scroll
 updateJump()
}
const rowSizes='ResizeObserver' in window?new ResizeObserver(()=>{
 const b=$('conversation')
 if(!linked||initialLoad||!b.clientHeight||!reading||reading.pane!==b||$('replyTrail').open)return
 if(reading.end&&Date.now()>scrollIntent){scrollEnd();return}
 if(reading.scroll!==b.scrollTop)return
 restoreReading(b,reading)
}):null
let unread=0,initialLoad=true
function updateJump(){
 reading=readingPosition($('conversation'))
 const atEnd=reading.end
 if(atEnd)unread=0
 $('latest').hidden=atEnd
 $('fresh').textContent=unread?String(unread):''
 $('latest').setAttribute('aria-label',unread?'Jump to latest, '+unread+' new':'Jump to latest')
}
function scrollEnd(){
 if($('replyTrail').open)return
 const b=$('conversation')
 b.scrollTo({top:b.scrollHeight,behavior:'instant'})
 reading={pane:b,scroll:b.scrollTop,end:true}
 unread=0;$('latest').hidden=true
}
function sizeDock(){
 const b=$('conversation')
 const bottom=beforeChange(b).end
 const height=Math.ceil($('dock').getBoundingClientRect().height)
 if(!height)return
 $('shell').style.setProperty('--dock-height',height+'px')
 if(bottom)scrollEnd()
}
if('ResizeObserver' in window)new window.ResizeObserver(sizeDock).observe($('dock'))
window.addEventListener('resize',sizeDock)
function wireConversation(node){
 node.onscroll=()=>{if(reading?.pane===node&&reading.end&&!nearBottom()&&Date.now()>scrollIntent&&!returnTo){scrollEnd();return}updateJump();if(node.scrollTop<160)extendHistory(node)}
 for(const type of ['wheel','touchstart','touchmove','pointerdown','keydown'])node.addEventListener(type,()=>{scrollIntent=Date.now()+1200},{passive:true})
 node.addEventListener('click',e=>{if(returnTo&&!e.target.closest('button,summary'))finishSearch(false)})
}
function jumpToLatest(){
 // iOS can keep applying a fling to the original scroll surface after scrollTo.
 // Only a deliberate jump retires that surface. Keep every message and listener.
 const previous=$('conversation'),next=previous.cloneNode(false)
 wireConversation(next)
 const focusWasHere=previous===document.activeElement
 previous.replaceWith(next)
 while(previous.firstChild)next.appendChild(previous.firstChild)
 if(focusWasHere)next.focus({preventScroll:true})
 scrollIntent=0;scrollEnd();navigation?.saveCurrent(true)
}
$('latest').onclick=jumpToLatest
wireConversation($('conversation'))
let dismissedQuestions=new Set()
let pinned=null,savedLater=new Set(),selectedMessage=null,returnTo=null,hits=[],hit=0,lossId=null,draftVersion=0
// Only ordinary Pi approval cards get a temporary recipient. A deliberate
// picker change overrides it. Never infer a destination from the card text.
let cardRecipient=null
const piRecipient=key=>typeof key==='string'&&/^pi\/[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(key)?key:null
const draftQuote=()=>quote&&{id:quote.id,author:quote.author,body:quote.body.slice(0,120),...(cardRecipient?{cardRecipient}:{})}
function restoreCardRecipient(m){
 cardRecipient=m.quote?.cardRecipient===m.to?piRecipient(m.to):null
 return cardRecipient
}
function saveDraft(){
 if(!linked||!keys||dictating||busy)return
 const version=++draftVersion
 const value=$('text').value
 const q=draftQuote()
 if(!value&&!q&&!noteVoice&&!tableAttachments.length){clearSpoken();void put('draftRecordings',null);void put('localDraft',null);return}
 void keys.seal({body:'Draft',draft:value,to:who,quote:q,voiceProfile:noteVoice,tableRefs:tableAttachments,spokenRanges,clips:draftParts.map(p=>p.id)}).then(m=>{
   if(version===draftVersion)return put('localDraft',m)
 }).catch(()=>{})
}
function recoverDraft(m,savedRoute){
 markVoice(m.voiceProfile)
 $('text').value=m.draft||''
 restoreSpoken(m,$('text').value)
 tableAttachments=tableRefList(m.tableRefs);paintTableAttachments()
 if(m.quote){quote=m.quote;$('quote').hidden=false;$('replyBody').textContent=names[quote.author]+' · '+quote.body}
 route(restoreCardRecipient(m)??savedRoute??m.to,false)
}
function refreshPin(){
 const m=history.find(x=>x.id===pinned)
 $('pinBar').hidden=!m||filter||!$('searchLine').hidden
 $('pinName').textContent=m?.title||m?.body||''
}
function pin(id){
 pinned=id;void put('pin',id);refreshPin()
}
function remember(m){
 if(savedLater.has(m.id))savedLater.delete(m.id)
 else savedLater.add(m.id)
 void put('later',[...savedLater])
 draw()
 if(!$('searchLine').hidden)find()
 toast(savedLater.has(m.id)?'Saved in Chat search':'Removed from saved')
}
function showItem(id,keep=false){
 navigation?.visit('all')
 revealMessage(id)
 const row=$('m-'+id)
 if(!row)return
 const panel=row.querySelector('details')
 if(panel&&keep)panel.open=true
 row.scrollIntoView({block:'center',behavior:keep?'instant':'smooth'})
 row.classList.add('targeted')
 if(!keep)setTimeout(()=>row.classList.remove('targeted'),1600)
}
$('gotoPin').onclick=()=>showItem(pinned)
$('unpin').onclick=()=>pin(null)
let pendingDetailTap=null
function cancelDetailTap(){clearTimeout(pendingDetailTap?.timer);pendingDetailTap=null}
function menu(m){
 cancelDetailTap()
 if(dictating)return
 selectedMessage=m
 $('rateReply').hidden=!readings.has(m)&&!readings.canRate(m)
 $('rateLabel').textContent=readings.has(m)?'View Jev scores':'Rate with Jev'
 $('excerpt').replaceChildren(linkedText([m.title,m.body,m.detail].filter(Boolean).join('\n\n')))
 $('excerpt').scrollTop=0
 showTiming(m)
 recorded.details(m)
 $('pinLabel').textContent=pinned===m.id?'Unpin':pinned?'Replace pin':'Pin'
 $('laterLabel').textContent=savedLater.has(m.id)?'Remove from saved':'Save for later'
 $('messageActions').showModal()
}
for(const [id,action] of Object.entries({
 copyMessage:async m=>{try{await navigator.clipboard.writeText([m.title,m.body,documents(m)?.map(f=>f.title).join('\n')||m.detail].filter(Boolean).join('\n\n'));toast('Copied')}catch{toast('Copy unavailable. Select the text instead.')}},replyMessage:m=>respond(m),
 rateReply:async m=>{
   if(readings.has(m))return readings.open(m)
   if(!readings.canRate(m))return
   try{await readings.request(m.id);toast('Requested a rating from Jev')}
   catch{toast('Could not reach the PC. Try again when connected.')}
 },
 pinMessage:m=>pin(pinned===m.id?null:m.id),laterMessage:remember,cardMessage:m=>void workspace.capture(m)
})){
 $(id).onclick=()=>{const m=selectedMessage;$('messageActions').close();if(m)action(m)}
}
function gestures(node,m){
 if(m.queued)return
 const bubble=node.querySelector('.bubble')
 bubble.setAttribute('aria-haspopup','dialog')
 bubble.tabIndex=0
 let x=0,y=0,delta=0,holding=false,started=0,moved=false,ignoreClick=false
 const clear=()=>{holding=false;node.style.transform='';node.classList.remove('swiping')}
 const target=e=>e.target.closest('button,summary,img,a,input,textarea,select,audio,video,.sentPhotos,pre,code,table,.messageTable')
 bubble.addEventListener('pointerdown',e=>{
   ignoreClick=false
   if(target(e)||pendingDetailTap?.id!==m.id)cancelDetailTap()
   if(!e.isPrimary||target(e)&&!e.target.closest('.sentPhotos')||dictating||e.button>0)return
   clear();ignoreClick=false;holding=true;moved=false;x=e.clientX;y=e.clientY;delta=0
   started=performance.now()
 },{passive:true})
 bubble.addEventListener('pointermove',e=>{
   if(!holding)return
   const dx=e.clientX-x,dy=Math.abs(e.clientY-y)
   // Native scroll always wins when the finger's direction is ambiguous.
   if(dy>6&&(!moved||dy>=Math.abs(dx))){cancelDetailTap();clear();return}
   if(Math.abs(dx)>7||dy>7)cancelDetailTap()
   if(dx>16&&dx>dy*2&&!moved)moved=true
   if(moved){
     node.classList.add('swiping');delta=Math.max(0,Math.min(70,dx*.76))
     node.style.transform='translateX('+delta+'px)'
   }
 },{passive:true})
 bubble.addEventListener('pointerup',()=>{
   if(holding&&!moved&&performance.now()-started>=450){cancelDetailTap();ignoreClick=true}
   const act=holding&&moved&&delta>43;clear()
   if(act){cancelDetailTap();ignoreClick=true;respond(m)}
 })
 bubble.addEventListener('pointercancel',()=>{cancelDetailTap();clear()},{passive:true})
 // Leave a hold to the system's text selection and link preview menu.
 bubble.addEventListener('contextmenu',e=>{
   cancelDetailTap()
   if(!target(e))ignoreClick=true
   clear()
 })
 bubble.addEventListener('click',e=>{
   if(ignoreClick){e.preventDefault();e.stopImmediatePropagation();ignoreClick=false}
 },true)
 bubble.addEventListener('click',e=>{
   if(dictating||target(e)||e.defaultPrevented||(!pendingDetailTap&&!window.getSelection()?.isCollapsed))return
   const last=pendingDetailTap,now=performance.now()
   cancelDetailTap()
   if(last?.id===m.id&&now-last.at<=330&&Math.hypot(e.clientX-last.x,e.clientY-last.y)<35){
     e.preventDefault();window.getSelection()?.removeAllRanges();menu(m);return
   }
   const tap={id:m.id,at:now,x:e.clientX,y:e.clientY}
   pendingDetailTap=tap
   tap.timer=setTimeout(()=>{
     if(pendingDetailTap!==tap)return
     pendingDetailTap=null
     if(!dictating&&!document.querySelector('dialog[open]')&&$('m-'+m.id)&&readings.has(m))readings.open(m)
   },335)
 })
 bubble.addEventListener('keydown',e=>{
   if(e.target!==bubble)return
   if(e.key==='ContextMenu'||e.key==='F10'&&e.shiftKey){e.preventDefault();menu(m);return}
   if(!['Enter',' '].includes(e.key))return
   e.preventDefault()
   if(e.key==='Enter'&&readings.has(m)&&!dictating)readings.open(m)
   else menu(m)
 })
}
function unmark(){
 $('conversation').querySelectorAll('.targeted').forEach(n=>n.classList.remove('targeted'))
}
function moveHit(n){
 unmark()
 hit=hits.length?((n%hits.length)+hits.length)%hits.length:0
 $('matches').textContent=$('find').value.trim()||$('savedFilter').getAttribute('aria-pressed')==='true'?(hits.length?(hit+1)+'/'+hits.length:'None'):''
 $('prevHit').disabled=$('nextHit').disabled=!hits.length
 if(hits.length)showItem(hits[hit].id,true)
}
const recall=recallPanel({
 channel:()=>linked?keys:null,
 send:async env=>{await api('live',env,AbortSignal.timeout(6500));controller?.abort();idle(30)},
 exact:()=>find(),
 openPhoto:url=>viewPhoto(url),
 photos:async data=>{
   const current=keys,id=data.source
   if(photos.has(id))return photos.get(id)
   const buffer=await download(self,earlier.get(data.originalDevice)||keys,id,data.photos,data.from)
   if(!linked||keys!==current)throw Error('Pairing changed')
   const urls=unpackPhotos(buffer,data.photos).map(bytes=>URL.createObjectURL(new Blob([bytes],{type:'image/jpeg'})))
   photos.set(id,urls)
   return urls
 },
 jump:async(id,current,openChat,seq)=>{
   // Earlier history ends at the relay retention boundary. A saved source
   // can be opened directly on the PC instead of downloading unrelated pages.
   if(Number.isSafeInteger(seq)&&cursor-seq>=2000&&!history.some(m=>m.id===id))return false
   const session=keys
   while(current()&&linked&&session===keys&&!history.some(m=>m.id===id)&&olderBefore){
     if(document.hidden)return false
     if(paging){await new Promise(r=>setTimeout(r,90));continue}
     const was=olderBefore
     await earlierPage()
     if(was===olderBefore)break
   }
   if(!current()||session!==keys||!history.some(m=>m.id===id))return false
   openChat();draw()
   await new Promise(resolve=>requestAnimationFrame(resolve))
   if(!current())return false
   showItem(id,true)
   return !!$('m-'+id)
 }
})
function find(){
 if(recall.semantic){recall.update();return}
 const needle=$('find').value.trim().toLocaleLowerCase()
 const saved=$('savedFilter').getAttribute('aria-pressed')==='true'
 hits=needle||saved?history.filter(m=>(!saved||savedLater.has(m.id))&&[m.title,m.body,documents(m)?.map(f=>f.title).join(' ')||m.detail,names[m.author]].filter(Boolean).join('\n').toLocaleLowerCase().includes(needle)).reverse():[]
 moveHit(0)
}
$('savedFilter').onclick=()=>{
 const on=$('savedFilter').getAttribute('aria-pressed')!=='true'
 $('savedFilter').setAttribute('aria-pressed',String(on))
 $('find').placeholder=on?'Saved':'Find messages'
 find()
}
$('openSearch').onclick=()=>{
 if(dictating)return
 navigation?.visit('all')
 if(workspace.visible())workspace.park()
 returnTo={filter,top:$('conversation').scrollTop}
 recall.open()
 $('searchLine').hidden=false;$('find').value=''
 $('savedFilter').setAttribute('aria-pressed','false');$('find').placeholder='Find messages'
 draw();find();$('find').focus()
}
function finishSearch(restore){
 if(!returnTo)return
 const old=returnTo;returnTo=null
 recall.reset()
 $('tabs').hidden=false;$('searchLine').hidden=true;$('find').blur()
 unmark();if(restore&&old.filter)navigation.visit('attention')
 const where=restore?old.top:$('conversation').scrollTop
 draw();$('conversation').scrollTop=where;hits=[];updateJump()
}
$('find').oninput=find
$('find').onkeydown=e=>{if(e.key==='Escape'){e.preventDefault();finishSearch(true)}else if(e.key==='Enter'){e.preventDefault();if(recall.semantic){recall.enter();return}moveHit(hit+(e.shiftKey?-1:1))}}
$('prevHit').onclick=()=>moveHit(hit+1)
$('nextHit').onclick=()=>moveHit(hit-1)
$('closeSearch').onclick=()=>finishSearch(true)

window.addEventListener('pagehide',saveDraft)
$('text').addEventListener('blur',saveDraft)

function route(to,save=true){
 who=destination(to)
 paintRoute()
 // A late restore must not dismiss a picker opened during startup.
 if(save){$('choices').close();saveDraft()}
 else if($('choices').open)paintRoutePicker()
 if(dictating){recordNotice();syncRecorderPhoto()}
}
function respond(m,suggestion){
 if(busy)return
 const normalRoute=cardRecipient?preferredRoute:who
 cardRecipient=m.author==='system'&&m.cardType==='approval'&&!m.safetyApproval?piRecipient(m.agentKey):null
 quote=m;$('quote').hidden=false
 $('replyBody').textContent=(m.agentLabel||names[m.author])+' · '+m.body.slice(0,110)
 route(cardRecipient??normalRoute)
 if(cardRecipient&&!selectedModel())void agents.refresh()
 if(suggestion&&!$('text').value)$('text').value=suggestion
 fit();saveDraft();$('text').focus()
}
function clearQuote(){
 quote=null;$('quote').hidden=true
 if(cardRecipient){cardRecipient=null;route(preferredRoute,false)}
 saveDraft()
}
$('cancelReply').onclick=clearQuote
// Only agent replies use Markdown. Treat all content as untrusted.
const markdown=globalThis.markdownit({html:false,breaks:true,linkify:true}).disable('image')
function httpLink(href){
 if(!/^https?:\/\//i.test(href))return null
 try{
   const url=new URL(href)
   return (url.protocol==='https:'||url.protocol==='http:')&&url.hostname&&!url.username&&!url.password?url:null
 }catch{return null}
}
markdown.validateLink=href=>!!httpLink(href)
// Keep the typed URL path/query/fragment in autolink labels; shorten just the
// scheme and leading www. below, independently of the actual href.
markdown.normalizeLinkText=text=>text
function compactLinkLabel(label){return label.replace(/^https?:\/\//i,'').replace(/^www\./i,'')}
function partialCredential(suffix){return /^(?:@[^\s]|:[^\s/@]+@[^\s])/.test(suffix)}
// Work on parsed Markdown tokens, never on raw HTML/text or code. Autolinks
// receive a secure default only when the source omitted a scheme; explicit
// http/https and manually-authored destinations remain exactly as authored.
markdown.core.ruler.after('linkify','companion_link_labels',state=>{
 for(const token of state.tokens){
   const children=token.children
   if(!children)continue
   for(let i=0;i<children.length;i++){
     const open=children[i]
     if(open.type!=='link_open')continue
     const close=children.findIndex((t,j)=>j>i&&t.type==='link_close')
     if(close<0)continue
     const inside=children.slice(i+1,close)
     const auto=open.markup==='linkify'||open.markup==='autolink'
     const label=inside.map(t=>t.content||'').join('')
     const suffix=children[close+1]?.content||''
     if(auto&&(partialCredential(suffix)||label.includes('\\'))){
       // Don't silently link just the first part of a credential-looking URL,
       // or reinterpret an explicitly escaped character as a different href.
       for(const t of inside)if(t.type==='text')t.content=markdown.utils.unescapeAll(t.content)
       children.splice(close,1);children.splice(i,1);i--;continue
     }
     if(open.markup==='linkify'&&!/^https?:\/\//i.test(label)){
       const href=open.attrGet('href').replace(/^http:\/\//i,'https://')
       if(httpLink(href))open.attrSet('href',href)
     }
     const matches=linkFinder.match(label)||[]
     const isURL=auto||matches.length===1&&matches[0].index===0&&matches[0].lastIndex===label.length
       &&!!httpLink(matches[0].schema===''?'https://'+matches[0].raw:matches[0].url)
     if(isURL&&!inside.some(t=>t.type==='code_inline'||t.type==='text_special'||t.type==='softbreak'||t.type==='hardbreak')){
       let drop=label.length-compactLinkLabel(label).length
       for(const t of inside){
         if(!drop)break
         if(t.type!=='text')continue
         const n=Math.min(drop,t.content.length);t.content=t.content.slice(n);drop-=n
       }
     }
     i=close
   }
 }
})
const rendered=new WeakMap()
function tableDisplay(table){
 const head=table.tHead?.rows[0]
 if(!head)return
 const cols=head.cells.length,rows=table.rows.length-1
 const container=el('section','messageTable')
 const strip=el('div','tableStrip'),expand=el('button','tableExpand')
 const stats=rows+' row'+(rows===1?'':'s')+' · '+cols+' column'+(cols===1?'':'s')
 expand.type='button'
 expand.setAttribute('aria-label','Expand table')
 expand.setAttribute('aria-haspopup','dialog')
 expand.innerHTML='<svg aria-hidden="true"><use href="/icons.svg#arrows-out"/></svg>Expand'
 strip.append(el('span','',stats),expand)
 const viewport=el('div','tableScroll')
 viewport.tabIndex=0
 viewport.setAttribute('role','region');viewport.setAttribute('aria-label','Scrollable table')
 table.replaceWith(container)
 container.append(strip,viewport);viewport.append(table)
 const group=document.createElement('colgroup')
 let total=0
 const widths=Array.from(head.cells,(cell,i)=>{
   cell.scope='col'
   const values=Array.from(table.rows).slice(1,41).map(row=>row.cells[i]?.textContent.trim()||'')
   const numeric=values.length&&values.every(s=>/^[\d .,/%+−–-]*$/.test(s))
   const measured=Math.max(cell.textContent.trim().length,...values.map(s=>s.length))
   const chars=Math.min(numeric?14:cols===2&&i===0?21:29,Math.max(numeric?8:14,Math.ceil(measured*.78),cell.textContent.trim().length))
   total+=chars+3
   return chars+3
 })
 for(const width of widths){
   const col=document.createElement('col')
   col.style.width=(width*100/total)+'%';group.append(col)
 }
 table.prepend(group)
 table.style.minWidth=total+'ch'
 expand.onclick=()=>{
   const full=$('tableFull')
   $('tableHeading').textContent=stats
   full.replaceChildren(table.cloneNode(true))
   showPanel($('tableView'),viewport.closest('dialog'))
   full.scrollTop=0;full.scrollLeft=viewport.scrollLeft
 }
}
$('tableView').addEventListener('close',()=>$('tableFull').replaceChildren())
// Owner messages remain plain text; only visible URL prefixes are compacted.
const linkFinder=markdown.linkify.set({fuzzyLink:true}).tlds(['dev','app','social','site','art','xyz','online','cloud','tech','page','studio','tools','link','world','live'],true)
function linkedText(text){
 const out=document.createDocumentFragment()
 let at=0
 for(const match of linkFinder.match(text)||[]){
   const href=match.schema===''?'https://'+match.raw:match.url
   const url=httpLink(href)
   if(!url||partialCredential(text.slice(match.lastIndex)))continue
   const a=el('a','plainLink',compactLinkLabel(match.raw))
   a.href=url.href;a.target='_blank';a.rel='noopener noreferrer'
   out.append(text.slice(at,match.index),a)
   at=match.lastIndex
 }
 out.append(text.slice(at))
 return out
}
function replyText(m){
 const block=el('div','markdown')
 let html=rendered.get(m)
 if(html===undefined){
   html=markdown.render(m.body)
   rendered.set(m,html)
 }
 block.innerHTML=html
 for(const table of block.querySelectorAll('table'))tableDisplay(table)
 for(const a of block.querySelectorAll('a')){
   a.target='_blank';a.rel='noopener noreferrer'
 }
 return block
}
const computerApprovals=appPermissions({identity:()=>linked?self:null,api,notice:toast,changed:()=>{
 if(filter)draw(true)
 else if(!initialLoad)$('count').textContent=chatActionCount+computerApprovals.count()||''
}})
const stationMirror=stationMirrorPanel({keys:()=>linked?keys:null,linked:()=>linked,ticket:()=>httpApi('socket-ticket',{},AbortSignal.timeout(5000))})
const nowPlaying=nowPlayingPanel({keys:()=>linked?keys:null,api,rainSend:m=>realtime.sendRain(m),notice:toast,layout:sizeDock,refresh:()=>{controller?.abort();idle(20)}})
const agents=agentsPanel({keys:()=>linked?keys:null,api,history:()=>history,send:sendAgent,openImage:id=>pictures.openFor(id),
   openVoice:row=>recorded.openForSpeech(row),
   rosterChanged:()=>{paintRoute();if($('choices').open)paintRoutePicker();queueMicrotask(()=>automations?.roster?.())},
   canChooseVoice:()=>!dictating,
   work:row=>workspace.assigned(row),tracks:row=>workspace.tracks(row),trackSave:item=>workspace.trackSave(item),trackNotes:(id,before)=>workspace.trackNotes(id,before),trackNote:(id,text)=>workspace.trackNote(id,text),trackLinks:()=>workspace.trackLinks(),
   openAgentBoard:(row,roster)=>{navigation?.visit('tasksTab');workspace.openAgentBoard(row,roster)},
   openTrackLink:async link=>{if(!await workspace.showTrackLink(link,$('agents')))toast('Linked work is unavailable.')},
   requestTitle:id=>history.find(m=>m.id===id)?.body?.replace(/\s+/g,' ').trim().slice(0,126),
   locate:async item=>{
     if(item.message){
       const source=history.find(m=>m.id===item.message)
       if(source){$('agents').close();$('all').click();showItem(item.message);return}
     }
     if(!await workspace.showById(item.id,$('agents')))toast('That request is outside the available history.')
   }
 })
const recorded=recordings({api,sendSpeech:(row,text,profile)=>sendAgent(row,text,undefined,profile),chooseForNote:p=>{$('all').click();markVoice(p);saveDraft();fit();if(who==='local')toast('Choose Auto or Cloud for voice notes.')},removed:clip=>{if(noteVoice?.clip===clip){markVoice(null);saveDraft();fit()}},device:()=>linked?self:null,keys:()=>linked?keys:null,reader:d=>earlier.get(d)||keys,notice:toast,items:()=>history,
 enqueue:async(msg,parts,session)=>{
   if(!linked||keys!==session)throw Error('Pairing changed.')
   msg.dictations=parts.map(({id,seconds,source})=>({id,seconds,source}))
   const envelope=await keys.seal(msg)
   if(!linked||keys!==session)throw Error('Pairing changed.')
   const item={envelope,body:msg,parts,at:Date.now(),preparing:true}
   pending.push(item)
   try{await persistOut()}catch(e){pending=pending.filter(i=>i!==item);throw e}
   item.preparing=false;$('all').click();void flush()
 }})
const notes=voiceNotes(()=>linked?self:null,device=>earlier.get(device)||keys)
function restoreActivity(ref,data){
   if(!data?.label||!Array.isArray(data.lines)||Date.now()-data.at>120000)return
   if(fanoutPhase(data.phase)){void recordReceipt({...data,reply:ref,observedAt:data.at}).catch(()=>{});return}
   const {label,agentKey}=activityIdentity(data.label,data.agentKey,ref)
   const key=activityKey(ref,{label,agentKey})
   if(data.phase==='idle'||data.phase==='withdrawn'){
     for(const [k,v] of activities)if(v.reply===ref&&(fanoutLabel(ref)?matchingAgent(v,{label,agentKey}):!data.member||key===k)&&v.at<=data.at)clearActivity(k)
     return
   }
   if(hasActivityAnswer(ref,{label,agentKey},data.at))return
   const saved=activities.get(key)
   if(saved?.at>data.at)return
   clearTimeout(saved?.timer)
   activities.set(key,{reply:ref,label,agentKey:agentKey||saved?.agentKey,lines:data.lines.slice(-8),phase:data.phase,at:data.at,
     timer:setTimeout(()=>clearActivity(key),Math.max(1,120000-(Date.now()-data.at)))})
   renderActivity()
}
const scoreNotes=voiceNotes(()=>linked?self:null,device=>earlier.get(device)||keys)
function renderPreviewMessage(m,players=scoreNotes){
 const article=el('article','readMessage')
 const meta=el('div','meta')
 const owner=m.author==='you'
 const sender=!owner&&(m.author!=='system'||m.agentKey||m.agentLabel==='Dot')?agents.sender(m.author,m.agentKey,m.agentLabel||names[m.author]):el('strong','',owner?(m.origin==='pc-voice'?'You · PC voice':'You'):m.agentLabel||names[m.author])
 meta.append(sender,el('span','stamp',groupTime(m.at)))
 article.append(meta)
 if(m.title)article.append(el('h2','',m.title))
 const bubble=el('div','bubble')
 if(m.photo)addPhoto(bubble,m)
    addTableRefs(bubble,m)
 if(owner){
   if(!onlyPhoto(m)){
     const body=el('div','ownerText');body.append(linkedText(tableRefCaption(m)));bubble.append(body)
   }
 }else if(playableVoice(m.note)){
   if(m.note.engine==='THVN'?m.note.captioned:m.note.transcript)bubble.append(replyText(m))
   const player=players.draw(m)
   const transcript=player.querySelector('.spokenText')
   if(transcript){
     transcript.id=(players===scoreNotes?'scores-':'trail-')+'transcript-'+m.id
     player.querySelector('.showTranscript')?.setAttribute('aria-controls',transcript.id)
   }
   bubble.append(player)
 }else if(!onlyPhoto(m))bubble.append(replyText(m))
 article.append(bubble)

 return article
}
const readings=meterView({identity:()=>linked?self:null,keys:()=>keys,api,items:()=>history,
 renderMessage:renderPreviewMessage,clearPreview:()=>scoreNotes.reset(),
 onResize:()=>{const b=$('conversation');restoreReading(b,beforeChange(b))},activity:(ref,data)=>{
   const entries=[...(data?.others||[]),data].filter(Boolean)
   for(const entry of entries)if(fanoutPhase(entry.phase))restoreActivity(ref,entry)
   for(const entry of entries)if(!fanoutPhase(entry.phase))restoreActivity(ref,entry)
 }})
const reports=documentReader({identity:()=>linked?self:null,reader:device=>device&&device!==self.code?earlier.get(device):keys,notice:toast})
const chainNotes=voiceNotes(()=>linked?self:null,device=>earlier.get(device)||keys)
const trail=$('replyTrail'),trailBody=$('trailBody')
let threadPreview=null
function quotedLink(m,open){
 const node=messageButton('',open,'cited')
 const author=m.author==='you'?(m.origin==='pc-voice'?'You · PC voice':'You'):m.agentLabel||names[m.author]
 const text=onlyPhoto(m)?'Image attachment':(m.author==='you'?m.body:m.body.replace(/\[([^\]]+)\]\([^)]+\)/g,'$1').replace(/^#{1,6}\s+/gm,'').replace(/[*][*]|__|`/g,'')).replace(/\s+/g,' ').trim()
 node.append(el('strong','',author),el('span','',text))
 node.setAttribute('aria-label','Preview '+author+' · '+text.slice(0,92))
 return node
}
function showTrail(i){
 const state=threadPreview
 if(!state||!linked||state.channel!==keys||i<0||i>=state.rows.length)return
 if(state.index!==null)state.offsets.set(state.rows[state.index].id,trailBody.scrollTop)
 state.index=i
 const message=state.rows[i]
 const article=renderPreviewMessage(message,chainNotes)
 if(i>0)article.insertBefore(quotedLink(state.rows[i-1],()=>showTrail(i-1)),article.querySelector('.bubble'))
 const files=documents(message)
 if(files)article.append(reports.links(message,files))
 else if(message.detail)article.append(el('pre','trailDetails',message.detail))
 trailBody.replaceChildren(article)
 chainNotes.trim()
 $('trailPosition').textContent=(i+1)+' of '+state.rows.length
 $('trailOlder').disabled=i===0
 $('trailNewer').disabled=i===state.rows.length-1
 if(!trail.open)trail.showModal()
 trailBody.scrollTop=state.offsets.get(message.id)||0
}
function replyChain(m){
 const index=new Map(history.map(row=>[row.id,row]))
 const rows=[],seen=new Set()
 for(let row=m;row&&!seen.has(row.id);row=index.get(row.reply)){
   rows.push(row);seen.add(row.id)
 }
 return rows.reverse()
}
function appendEarlierReplies(){
 const state=threadPreview
 if(!trail.open||!state||state.channel!==keys)return
 const rows=replyChain(state.rows.at(-1))
 if(rows.length<=state.rows.length)return
 const i=rows.findIndex(m=>m.id===state.rows[state.index].id)
 if(i<0)return
 const offset=trailBody.scrollTop
 state.rows=rows;state.index=null
 state.offsets.set(rows[i].id,offset);showTrail(i)
}
function previewReply(m){
 const rows=replyChain(m)
 if(rows.length<2)return
 const chat=$('conversation')
 threadPreview={channel:keys,rows,index:null,offsets:new Map(),top:chat.scrollTop}
 showTrail(rows.length-2)
}
$('trailOlder').onclick=()=>showTrail(threadPreview.index-1)
$('trailNewer').onclick=()=>showTrail(threadPreview.index+1)
trail.onkeydown=e=>{
 if(e.key!=='ArrowLeft'&&e.key!=='ArrowRight'||e.target.closest('input,audio,.tableScroll'))return
 e.preventDefault()
 showTrail(threadPreview.index+(e.key==='ArrowLeft'?-1:1))
}
trail.addEventListener('close',()=>{
 const state=threadPreview
 threadPreview=null;trailBody.replaceChildren();chainNotes.reset()
 if(state&&linked&&state.channel===keys){$('conversation').scrollTop=state.top;updateJump()}
})
const pictures=macPictures({identity:()=>linked?self:null,api,notice:toast,viewPhoto,
 changed:force=>{if(force)navigation?.visit('all');draw(force)}
})
const outputs=gallery({device:()=>linked?self:null,reader:d=>earlier.get(d)||keys,rows:()=>pictures.merge(history),picture:m=>pictures.fetchURL(m),files:reports,zoom:viewPhoto,allowed:()=>linked&&!dictating,notice:toast,
 jump:m=>{
  $('all').click()
  if(!m.localPicture){showItem(m.id);return}
  visibleCount=Math.max(visibleCount,pictures.merge(history).length);draw()
  $('image-'+m.id)?.scrollIntoView({block:'center'})
 }})
let chatActionCount=0
const safetyPosting=new Set()
let safetyExpiry
async function submitSafety(card,action){
  if(!linked||safetyPosting.has(card.id)||!safetyOpen(card,history,self?.code))return
  const owner=self,channel=keys
  safetyPosting.add(card.id)
  try{
    const env=await channel.seal(safetyDecisionPayload(card,action))
    if(!linked||self!==owner||keys!==channel||!safetyOpen(card,history,owner.code))return
    await api('send',env,AbortSignal.timeout(10000))
    controller?.abort();idle(0)
    toast('Decision sent. Waiting for PC confirmation.')
  }catch{toast('Could not confirm the decision. The card remains held until the PC approves it.')}
  finally{safetyPosting.delete(card.id)}
}
function restoreAgentLabel(message){
 if(message.author==='you'&&message.to==='agent'&&message.agentKey===forkKey)forkRequests.add(message.id)
 const names={'local/qwen4':'Turtle','local/spark4':'Hares','worker/gpt-6-luna/low/low':'Luna Medium','worker/gpt-6-luna/low/medium':'Luna Medium',
   [forkKey]:'Fork','worker/gpt-6.3-astra/repo-discovery/high':'Scout','worker/gpt-6.2-sol/default/medium':'Horse',
   'worker/gpt-6.2-sol/default/low':'Horse'}
 if(!message.agentKey&&['qwen4','spark4'].includes(message.author))message.agentKey='local/'+message.author
 if(!message.agentKey&&message.author==='sol'&&['Horse','Sol Medium','Sol Light'].includes(message.agentLabel))message.agentKey='worker/gpt-6.2-sol/default/medium'
 if(Object.hasOwn(names,message.agentKey)&&!['Luna Max','Crab'].includes(message.agentLabel))message.agentLabel=names[message.agentKey]
 if(message.agentKey||message.agentLabel)message.agentLabel=desktopName(message.agentKey,message.agentLabel)
 return message
}
function draw(force=false){
 if(initialLoad)return
 const shared=!!sharedWorkspace
 if(!shared)outputs.refresh()
 const b=$('conversation'),position=force?{end:true}:beforeChange(b)
 if(shared&&filter){b.replaceChildren();sharedApprovalUI?.render(b);if(!sharedApprovalUI?.count())b.append(el('p','','No pending approvals'));return}
 const all=[...history,...pending.filter(p=>!p.preparing).map(p=>({...p.body,author:'you',id:p.envelope.id,at:p.at,queued:true}))]
 const seen=new Set(all.filter(m=>m.author==='you'&&m.reply&&!m.queued).map(m=>m.reply))
 const open=m=>!shared&&(safetyCard(m)?safetyOpen(m,all,self?.code):m.ask&&m.author!=='you'&&(!m.device||m.device===self.code)&&!seen.has(m.id)&&!dismissedQuestions.has(m.id))
 const unanswered=all.filter(open)
 clearTimeout(safetyExpiry)
 const expires=unanswered.filter(safetyCard).reduce((at,m)=>Math.min(at,m.safetyApproval.expires),Infinity)
 if(Number.isFinite(expires))safetyExpiry=setTimeout(()=>draw(),Math.min(2147483647,Math.max(1,expires-Date.now()+1)))
 if(!shared)refreshPin()
 chatActionCount=unanswered.length
 if(!shared)$('count').textContent=unanswered.length+computerApprovals.count()||''
 if(!shared&&navigation)navigation.paint()
 else if(!shared){$('all').setAttribute('aria-pressed',String(!workspace.visible()&&!filter));$('attention').setAttribute('aria-pressed',String(!workspace.visible()&&filter))}
 // Keep exact-message receipts in the encrypted history. Only the actionable
 // prompt belongs in the conversation, never its protocol messages.
 const merged=shared?all:filter?unanswered:pictures.merge(all.filter(m=>m.kind!=='voiceProfile'&&!(m.author==='system'&&m.voiceProfiles)&&
   m.kind!=='safetyDecision'&&m.kind!=='safetyResolution'&&(!safetyCard(m)||open(m))))
 if(!filter&&!position.end){
   // The last-N window normally drops a leading message per arrival. Keep
   // its starting point while reading, including bursts and image cards.
   const first=b.querySelector('article[id]')?.id
   const index=first?merged.findIndex(m=>(m.localPicture?'image-':'m-')+m.id===first):-1
   if(index>=0)visibleCount=Math.max(visibleCount,merged.length-index)
 }
 const rows=filter?merged:merged.slice(-visibleCount)
 const expanded=new Set([...b.querySelectorAll('article[id] details[open]')].map(d=>d.closest('article').id))
 rowSizes?.disconnect()
 if(!shared)pictures.beforeDraw()
 autoPhoto?.disconnect()
 b.replaceChildren()
 if(shared&&sharedOlder)b.append(messageButton(sharedQuery?'Earlier matches':'Earlier messages',()=>olderSharedMessages().catch(e=>toast(e.message))))
 if(!rows.length&&(!filter||!computerApprovals.count())){
   const welcome=el('div','empty')
   if(shared)welcome.append(el('h2','',sharedQuery?'No matches on this page':'No messages'));else welcome.append(el('h2','',filter?'All caught up':'What’s on your mind?'),el('p','',filter?'Questions, decisions and requests for action appear here.':'Send an idea to Codex or check what’s running on your PC.'))
   if(!shared)welcome.append(messageButton(filter?'Back to chat':'Check PC status',()=>{if(filter){navigation.visit('all')}else{clearSpoken();$('text').value='Status';route('local');fit();$('composer').requestSubmit();route(preferredRoute)}}))
   b.append(welcome)
 }
 let day='',prev=null,lastNode=null
 for(const m of rows){
   const date=new Date(m.at).toLocaleDateString([],{month:'short',day:'numeric'})
   if(date!==day){day=date;prev=null;b.append(el('div','day',day))}
   if(!shared&&m.localPicture){b.append(pictures.card(m));prev=lastNode=null;continue}
   if(!shared&&m.author==='astra'&&!m.agentKey&&(!m.agentLabel||m.agentLabel==='Astra'||m.agentLabel==='Fox')&&directFork(m.reply)){
     m.agentKey=forkKey;m.agentLabel='Fork'
   }
   const own=m.author==='you',node=el('article',own?'you':m.ask?'decision':'')
   if(m.ask&&!own)node.dataset.kind=m.cardType||'question'
   const grouped=own&&prev&&!m.queued&&!prev.queued&&!m.ask&&!prev.ask&&!m.reply&&!m.title&&
     prev.author===m.author&&prev.agentKey===m.agentKey&&prev.to===m.to&&m.at-prev.at>=0&&m.at-prev.at<300000
   if(grouped){node.classList.add('continuation');lastNode.classList.add('continues')}
   prev=m;lastNode=node
   node.id='m-'+m.id
   const meta=el('div','meta'),label=shared?(own?'You':m.agentLabel||m.agentKey||names[m.author]||m.author):own&&m.origin==='pc-voice'?'You · PC voice':own&&m.to==='agent'?'You → '+(m.agentLabel||'Agent'):!own&&m.agentLabel?m.agentLabel:own&&m.to==='cloud'?'You to Cloud':names[m.author]
   const sender=!shared&&!own&&(m.author!=='system'||m.agentKey||m.agentLabel==='Dot')?agents.sender(m.author,m.agentKey,label):el('strong','',label)
   meta.append(sender,el('span','stamp',m.queued?'Waiting to send':groupTime(m.at)))
   if(open(m))meta.append(el('span','actionType',m.cardType==='approval'?'Approval':m.cardType==='decision'?'Decision':m.cardType==='action'?'Action':'Question'))
   if((!shared||sharedRecipients.length)&&!own&&!open(m)){
     const btn=messageButton('',()=>shared?chooseSharedReply(m):respond(m),'reply')
     btn.setAttribute('aria-label','Reply to '+label)
     btn.innerHTML='<svg><use href="/icons.svg#arrow-bend-up-left"/></svg>';meta.append(btn)
   }
   if(!grouped)node.append(meta)
   else{
     node.setAttribute('aria-label',label+' '+groupTime(m.at))
     node.title=groupTime(m.at)
   }
   if(m.title)node.append(el('h2','',m.title))
   const bubble=el('div','bubble')
   const prior=all.find(x=>x.id===m.reply)
   if(prior){
     const context=shared?el('blockquote','',prior.body||'Earlier message'):quotedLink(prior,()=>previewReply(m))
     node.classList.add('hasQuote')
     node.append(context)
   }
   if(!shared){if(m.photo)addPhoto(bubble,m);addTableRefs(bubble,m)}
   if(!shared&&!own&&playableVoice(m.note)){
     if(m.note.engine==='THVN'?m.note.captioned:m.note.transcript)bubble.append(replyText(m))
     bubble.append(notes.draw(m))
   }
   else if(shared)bubble.append(el('p','',m.body||''));else if(!onlyPhoto(m))bubble.append(own?linkedText(tableRefCaption(m)):replyText(m))
   if(!shared&&grouped&&!own){
     const b=messageButton('',()=>respond(m),'replyInline')
     b.setAttribute('aria-label','Reply to '+label)
     b.innerHTML='<svg><use href="/icons.svg#arrow-bend-up-left"/></svg>'
     bubble.append(b)
   }
   node.append(bubble)
   if(shared&&sharedReceiptLabels.has(m.id))node.append(el('small','delivery',sharedReceiptLabels.get(m.id)))

   if(!shared&&!filter&&!m.queued)readings.updateInline(m,node)
   if(!shared&&own&&!m.queued){
     const last=deliveryTimes.get(m.id)?.at(-1),handoff=workerPhase(last?.phase)
     if(handoff&&m.agentKey===forkKey)receipts.set(m.id,receiptLabel(last,m.id)+' · '+receiptTime(last.at))
     const state=fanoutLabel(m.id)||(!handoff&&all.some(r=>r.reply===m.id&&r.author!=='you')?null:receipts.get(m.id))
     const stamp=el('button','delivery',state||'')
     stamp.type='button';stamp.title='Message times'
     stamp.hidden=!state
     stamp.onclick=()=>menu(m)
     node.append(stamp)
   }
   if(!shared)gestures(node,m)
   if(!shared&&!filter&&savedLater.has(m.id))node.append(messageButton('Saved · Remove',()=>remember(m),'savedTag'))
   if(m.queued&&m.id===lossId)node.append(messageButton('Retry send',()=>{lossId=null;draw();void flush()},'savedTag'))
   const files=shared?null:documents(m)
   if(files)node.append(reports.links(m,files))
   else if(m.detail){
     const d=el('details'),summary=el('summary')
     d.open=expanded.has(node.id)
     summary.innerHTML='<svg aria-hidden="true"><use href="/icons.svg#caret-down"/></svg>See details'
     d.append(summary,el('pre','',m.detail));node.append(d)
   }
   if(open(m)){
     const options=el('div','opts')
     if(m.cardType==='approval')options.classList.add('approvals')
     const draft=answer=>{
       if($('text').value.trim()||attached){toast('Send or clear your current draft first.');return}
       respond(m,answer)
     }
     if(safetyCard(m)){node.classList.add('voiceApproval');options.append(...safetyButtons({button:messageButton,m,send:submitSafety,notice:toast}));node.append(options);b.append(node);continue}
     if(m.cardType==='approval')options.append(messageButton('Approve…',()=>draft('I approve the request in this card.')),messageButton('Decline…',()=>draft('I decline the request in this card.')))
     if(m.voiceEnrollment)options.append(messageButton('Choose my voice',()=>recorded.openProfile(m)))
     else if(m.cardType==='action')options.append(messageButton('Done…',()=>draft('Done.')))
     options.append(messageButton('Reply',()=>respond(m)),messageButton('Dismiss',async()=>{
       dismissedQuestions.add(m.id)
       if(quote?.id===m.id)clearQuote()
       draw()
       try{await put('dismissedQuestions',[...dismissedQuestions].slice(-2000))}
       catch{dismissedQuestions.delete(m.id);draw();toast('Could not save dismissal.')}
     }))
     node.append(options)
   }else if(!shared&&m.ask)node.append(el('small','',seen.has(m.id)?'Replied':dismissedQuestions.has(m.id)?'Dismissed':'Closed'))
   b.append(node)
 }
 if(!shared){notes.trim();readings.messagesChanged()}
 if(filter)computerApprovals.render(b)
 if(rowSizes)for(const row of b.querySelectorAll('article[id]'))rowSizes.observe(row)
 restoreReading(b,position)
 if(!shared)navigation?.mark()
}
const workspace=createWorkspace({
 api,channel:()=>linked?keys:null,load:get,store:put,notice:toast,attachTable:attachFromTable,resolveTableImage,
 kick:()=>{controller?.abort();idle(30)},
 canOpen:()=>{if(dictating){toast('Finish dictating first.');return false}return linked},
 chat:(item,discuss)=>{
   navigation?.visit('all')
   draw(true);sizeDock()
   const source=history.find(m=>m.id===item.message)
   if(!discuss){if(source)showItem(item.message);else toast('The original message is no longer available.');return}
   const input=$('text')
   const prefix='Regarding '+(item.kind==='card'?'task':'plan')+' “'+item.title+'”'+(item.notes?' — '+item.notes:'')+'\n'
   if(input.value.length+prefix.length>input.maxLength){toast('Shorten your draft first.');return}
   input.value=prefix+input.value
   spokenRanges=spokenRanges.map(([a,b])=>[a+prefix.length,b+prefix.length]);draftText=input.value
   if(source)respond(source)
   else{fit();saveDraft();input.focus()}
 }
})
$('tabs').addEventListener('click',()=>{$('toast').hidden=true},true)
let navigation
function directModels(){
 const rows=[]
 for(const row of agents.members()){
   if(row.readOnly||!(/^(?:worker|local|mac|pi)\//.test(row.key)||row.key==='coordinator'))continue
   if(!row.localOnly)rows.push({...row,route:row.key})
   for(const target of row.local||[]){
     const key='runtime/'+row.key.slice(4)
     rows.push({...row,...target,key,name:target.label||target.model,route:[key,target.provider,target.model].join('/')})
   }
 }
 return rows
}
const selectedModel=()=>directModels().find(row=>row.route===who)
const modelLabel=row=>row.host==='PC'?row.name:row.name+' · '+row.host
function displayRoute(){
 const model=selectedModel()
 return model?modelLabel(model):names[who]||'Selected model'
}
const desktopRoute=()=>who==='auto'||who==='cloud'||who==='coordinator'||who.startsWith('worker/')
const photoRoute=()=>desktopRoute()||selectedModel()?.acceptsImage===true
function paintRoute(){
 const button=$('route'),model=selectedModel(),label=displayRoute()
 const art=button.querySelector('.agentArt')
 // Use the picker's portrait so late images and profile changes refresh here too.
 if(!model)art?.remove()
 else if(art?.dataset.agent!==model.key||art.dataset.face!==model.name){
   art?.remove()
   button.prepend(agents.face(model.name,model.key))
 }
 $('to').textContent=label
 button.setAttribute('aria-description','Current selection: '+label)
 $('caption').textContent=attached&&!photoRoute()?'Choose a model that accepts photos':''
}
function selectRoute(to){
 if(busy)return
 cardRecipient=null
 preferredRoute=destination(to)
 void put('preferredRoute',preferredRoute).catch(()=>toast('Could not save your choice.'))
 route(preferredRoute)
}
// The automatic modes stay in their own pinned row. A direct route moves
// forward only after the relay acknowledges an actual outgoing message.
function sentDirectRoute(m){
 if(m?.to!=='agent'||typeof m.agentKey!=='string')return null
 if(m.agentKey.startsWith('runtime/'))return typeof m.agentProvider==='string'&&typeof m.agentModel==='string'?[m.agentKey,m.agentProvider,m.agentModel].join('/'):null
 return m.agentKey
}
function noteDirectRoute(recents,m,at){
 const route=sentDirectRoute(m)
 if(route&&Number.isFinite(at)&&at>0)recents.set(route,Math.max(recents.get(route)||0,at))
}
function orderedDirectModels(models,recents,messages){
 const sent=new Map(recents)
 for(const m of messages)if(m.author==='you')noteDirectRoute(sent,m,m.at)
 return models.slice().sort((a,b)=>(sent.get(b.route)||0)-(sent.get(a.route)||0))
}
function rememberDirectSend(m,at){
 noteDirectRoute(recentDirectRoutes,m,at)
 recentDirectRoutes=new Map([...recentDirectRoutes].sort((a,b)=>b[1]-a[1]).slice(0,100))
 void put('recentDirectRoutes',[...recentDirectRoutes]).catch(()=>{})
}
function paintRoutePicker(){
 const container=$('responders')
 const models=orderedDirectModels(directModels(),recentDirectRoutes,history)
 const signature=JSON.stringify([who,!!(attached||noteVoice),models.map(({route,name,host,role,detail,disabled,offline,acceptsImage})=>[route,name,host,role,detail,!!(disabled||offline),!!acceptsImage])])
 if(container.dataset.signature!==signature){
   container.dataset.signature=signature
   container.replaceChildren(...models.map(row=>{
     const button=el('button','routeModel')
     button.type='button';button.dataset.modelRoute=row.route
     const desktop=row.key==='coordinator'||row.key.startsWith('worker/')
     button.disabled=!!(row.disabled||row.offline)||!!noteVoice&&!desktop||!!attached&&!desktop&&!row.acceptsImage
     button.classList.toggle('active',row.route===who)
     button.setAttribute('aria-pressed',String(row.route===who))
     button.append(agents.face(row.name,row.key),el('span','',row.name),el('small','',agentSubtitle(row)))
     button.onclick=()=>selectRoute(row.route)
     return button
   }))
 }
 $('respondersEmpty').hidden=!!models.length
 for(const button of $('routeModes').querySelectorAll('[data-to]')){
   const active=button.dataset.to===who
   button.classList.toggle('active',active);button.setAttribute('aria-pressed',String(active))
 }
}
$('route').onclick=()=>{
 paintRoutePicker()
 $('choices').showModal()
 const resetScroll=()=>{if($('choices').open){$('choices').scrollTop=0;$('directRoutes').scrollTop=0}}
 resetScroll();requestAnimationFrame(resetScroll)
 void agents.refresh()
}
for(const button of $('routeModes').querySelectorAll('[data-to]'))button.onclick=()=>selectRoute(button.dataset.to)
const mobileKeyboard=()=>ios||matchMedia('(pointer:coarse) and (hover:none)').matches
function keyboardInset(){
  const t=$('text'),focused=document.activeElement===t&&!t.readOnly
  const typing=focused&&mobileKeyboard()
  $('composer').classList.toggle('keyboardOpen',typing)
  const style=$('shell').style,vv=window.visualViewport
  if(typing&&vv&&vv.scale===1){
    style.setProperty('--typingHeight',vv.height+'px')
    style.setProperty('--typingTop',vv.offsetTop+'px')
  }else{
    style.removeProperty('--typingHeight');style.removeProperty('--typingTop')
  }
  fit();sizeDock()
}
// On iOS a keyboard dismissal can swallow the synthetic button click.
// Keep focus and commit a single valid release, never a touch-down or a drag.
const sendControl=$('send')
let sendTouch,ignoreClickUntil=0
sendControl.addEventListener('touchstart',e=>{
 sendTouch=null
 if(e.touches.length!==1||sendControl.disabled||document.activeElement!==$('text'))return
 const {identifier,clientX,clientY}=e.touches[0]
 sendTouch={identifier,clientX,clientY,box:sendControl.getBoundingClientRect()}
 e.preventDefault()
},{passive:false})
function validRelease(t){
 if(!sendTouch||!t||sendTouch.identifier!==t.identifier)return false
 const {box,clientX,clientY}=sendTouch
 return Math.hypot(t.clientX-clientX,t.clientY-clientY)<12&&t.clientX>=box.left&&t.clientX<=box.right&&t.clientY>=box.top&&t.clientY<=box.bottom
}
sendControl.addEventListener('touchmove',e=>{if(e.touches.length!==1||!validRelease(e.touches[0]))sendTouch=null})
sendControl.addEventListener('touchcancel',()=>{sendTouch=null})
sendControl.addEventListener('touchend',e=>{
 if(!sendTouch)return
 e.preventDefault()
 const valid=!e.touches.length&&validRelease(e.changedTouches[0])
 sendTouch=null;ignoreClickUntil=performance.now()+500
 if(valid&&!sendControl.disabled)$('composer').requestSubmit(sendControl)
},{passive:false})
sendControl.addEventListener('click',e=>{
 if(e.detail>0&&performance.now()<ignoreClickUntil)e.preventDefault()
})
// Keep the keyboard and hit targets in place until the requested control activates.
$('dock').addEventListener('pointerdown',event=>{
 if(event.target.closest('#send'))ignoreClickUntil=0
 if(!mobileKeyboard()||document.activeElement!==$('text')||!event.isPrimary||event.button!==0)return
 if(event.target.closest('button,#switchMic'))event.preventDefault()
},{capture:true})
// Keep the target under the finger when a tap dismisses the keyboard.
// A focus change can precede the button's synthetic click on iOS.
let keyboardExit
for(const input of [$('text'),$('workFind'),$('find')]){
 input.addEventListener('focus',()=>{
   clearTimeout(keyboardExit)
   $('shell').classList.toggle('typing',!input.readOnly&&mobileKeyboard())
   keyboardInset()
 })
 input.addEventListener('blur',()=>{
   if(input===$('text'))fit()
   clearTimeout(keyboardExit)
   keyboardExit=setTimeout(()=>{
     $('shell').classList.remove('typing')
     keyboardInset()
   },110)
 })
}
window.visualViewport?.addEventListener('resize',keyboardInset)
window.visualViewport?.addEventListener('scroll',()=>{if(document.activeElement===$('text'))keyboardInset()})
installPanels()
for(const dialog of document.querySelectorAll('dialog:not(#recorder)')){
 let down
 const outside=e=>{
   const box=dialog.getBoundingClientRect()
   return e.target===dialog&&(e.clientX<box.left||e.clientX>=box.right||e.clientY<box.top||e.clientY>=box.bottom)
 }
 dialog.addEventListener('pointerdown',e=>{down=e.isPrimary&&e.button===0&&outside(e)?[e.clientX,e.clientY]:null})
 dialog.addEventListener('pointercancel',()=>{down=null})
 dialog.addEventListener('close',()=>{down=null})
 dialog.addEventListener('click',e=>{
   const start=down;down=null
   if(start&&outside(e)&&Math.hypot(e.clientX-start[0],e.clientY-start[1])<12){
     e.preventDefault();closePanels(dialog)
   }
 })
}
const composerBar=$('composerSurface').querySelector('.bar')
let foldMotion
function fitText(){
 const t=$('text')
 if($('composer').hasAttribute('data-fold'))return
 t.style.height='auto';t.style.height=Math.min(t.scrollHeight,130)+'px'
}
let toolbarState=''
function fit(){
 if(sharedWorkspace){sharedComposerRefresh?.();return}
 if($('composer').dataset.voice==='opening'){toolbarState='';return}
 fitText()
 const t=$('text')
 const send=!!(t.value.trim()||attached||tableAttachments.length)&&!dictating&&!finishing
 const done=finishing||voiceSend
 const typing=document.activeElement===t&&!t.readOnly&&!dictating
 const tactile=$('useSwitch').checked
 const state=[send,tactile,!!attached,done,typing,dictating,voiceSend,$('mic').disabled,busy,choosing,linked].join('|')
 if(dictating)syncRecorderPhoto()
 if(state===toolbarState)return
 toolbarState=state
 const inlineFinalizing=inlineMode()&&dictating&&done&&!recorder.open
 const hideMic=(typing&&send&&!attached)||done&&!inlineFinalizing
 $('send').hidden=!send;$('mic').hidden=hideMic||tactile
 $('switchMic').hidden=hideMic||!tactile
 $('switchMic').classList.toggle('append',send)
 $('micSwitch').disabled=$('mic').disabled||busy||choosing
 for(const button of document.querySelectorAll('.tileRemove'))button.disabled=finishing||voiceSend||choosing||busy
 $('micSwitch').checked=dictating&&!voiceSend
 $('micSwitch').setAttribute('aria-label',dictating?'End dictation and send':'Start dictation')
 $('switchMic').querySelector('use').setAttribute('href',dictating?'/icons.svg#paper-plane-tilt':'/icons.svg#microphone')
 $('mic').classList.toggle('append',send)
 const inlineLive=inlineMode()&&dictating&&!done
 $('attach').hidden=dictating&&!inlineLive&&!inlineFinalizing
 $('route').hidden=!linked||dictating&&!inlineLive&&!inlineFinalizing
 $('attach').disabled=choosing||inlineFinalizing||busy
 $('route').disabled=inlineFinalizing||busy
 $('send').disabled=!send||busy||choosing
 $('mic').setAttribute('aria-pressed',String(dictating))
}
$('text').oninput=()=>{updateSpoken();fit();saveDraft()}
$('text').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing&&!e.shiftKey&&!matchMedia('(pointer:coarse)').matches){e.preventDefault();$('composer').requestSubmit()}}

const persistOut=()=>put('out',pending.map(({envelope,at,photo,kind,parts})=>({envelope,at,photo,kind,parts})))
let sending=false,archiveSending=false,archiveRetry
async function flushRecordings(){
 if(archiveSending||!linked)return
 archiveSending=true;clearTimeout(archiveRetry)
 const device=self,reader=keys
 try{
   while(linked&&self===device&&keys===reader){
     const entry=[...((await get('recordingOut'))||[]),...((await get('recordingPrep'))||[])].find(p=>p.owner===device.code)
     if(!entry)break
     let prepared=entry
     if(entry.parts?.some(p=>p.annotation)){
       const parts=await finalizeRecordingParts(reader,entry.parts)
       if(!linked||self!==device||keys!==reader)return
       prepared=await prepareRecordingUpload(device.code,entry.envelope.id,entry.parts,parts)
       if(!linked||self!==device||keys!==reader)return
       if(!prepared)break
     }
     await uploadParts(device,prepared)
     if(!linked||self!==device||keys!==reader)return
     // Durable archive remains queued on the PC even if this live hint is lost.
     await api('live',await reader.seal({kind:'recordingReady',body:'Recording uploaded',reply:entry.envelope.id}),AbortSignal.timeout(5000)).catch(()=>{})
     await removeRecordingUpload(device.code,entry.envelope.id)
   }
 }catch{archiveRetry=setTimeout(()=>{if(!document.hidden)void flushRecordings()},12000)}
 finally{archiveSending=false}
}
async function flush(){
 if(sending||!linked)return
 sending=true
 try{
  while(pending.length&&!pending[0].preparing){
   const p=pending[0]
   const lateRecording=!!(p.parts?.length&&!p.body?.kind)
   if(p.parts?.length&&!lateRecording)await uploadParts(self,p)
   if(p.photo)await upload(self,p)
   const ack=await api('send',p.envelope,AbortSignal.timeout(15000))
   if(sentDirectRoute(p.body))rememberDirectSend(p.body,ack.at)
   pending.shift();lossId=null
   try{
     if(lateRecording){
       await commitSentRecording(pending.map(({envelope,at,photo,kind,parts})=>({envelope,at,photo,kind,parts})),{owner:self.code,envelope:{id:p.envelope.id},parts:p.parts})
       void flushRecordings()
     }else await persistOut()
   }catch(error){pending.unshift(p);throw error}
   if(p.body.to==='agent'&&p.body.agentKey===forkKey)forkRequests.add(p.envelope.id)
   if(!history.some(m=>m.id===p.envelope.id))history.push({...p.body,device:self.code,author:'you',id:p.envelope.id,at:ack.at,seq:ack.seq})
   draw()
  }
  controller?.abort();idle(10)
 }catch{const failed=pending[0]?.envelope.id
   if(failed&&failed!==lossId){lossId=failed;toast('Saved here. Retry now or wait for a connection.');draw()}
   setTimeout(()=>{if(pending.length&&!document.hidden)flush()},12000)}
 finally{sending=false}
}
$('composer').onsubmit=e=>{e.preventDefault();void submitMessage()}
// A direct request leaves the main draft, quote, attachments and route alone.
function agentAddress(row){
 return {to:'agent',agentKey:row.key,agentModel:row.model,agentProvider:row.provider,agentLink:row.link,
   agentLabel:modelLabel(row)}
}
async function sendAgent(row,body,voice,profile,form){
 const current=keys
 if(!current||!linked||!body.trim())throw Error()
 if(navigator.onLine!==false&&agents.canManualRecipientCheck()&&eligibleManualCheck({row,body,enabled:readings.enabled(),voiceProfile:profile})){
  const alternate=await manualRecipient.check(current,row.key,body.trim(),false)
  if(!linked||keys!==current)throw Error('Pairing changed.')
  const other=alternate&&directModels().find(r=>r.key===alternate&&r.route===r.key&&directRecipient(r))
  if(other&&other.key!==row.key&&form?.isConnected)row=await chooseRecipient({container:form,selected:row,alternate:other})
  if(!linked||keys!==current)throw Error('Pairing changed.')
 }
 const msg={body:body.trim(),...agentAddress(row),
   agentLabel:['Luna Light','Sol Light','Luna Medium','Luna Max','Sol Medium','Horse','Scout','Fork','Fox','Crab'].includes(row.name)&&row.host==='PC'?row.name:[row.name,row.host==='PC'&&row.key.startsWith('worker/')&&row.role!=='Worker'?row.role:row.host].join(' · '),
   ...(voice?{voice}:{}),...(profile?{voiceProfile:{clip:profile.clip,name:profile.name}}:{}),
   ...(!/^(local|speech|runtime|pi)\//.test(row.key)&&readings.enabled()?{jev:true}:{})}
 const envelope=await current.seal(msg)
 if(!linked||keys!==current)throw Error()
 const item={envelope,at:Date.now(),body:msg,preparing:true}
 pending.push(item)
 try{await persistOut()}catch(err){pending=pending.filter(p=>p!==item);throw err}
 if(!linked||keys!==current)return
 item.preparing=false
 $('all').click()
 void flush()
}
async function submitMessage(voice=false,onQueued){
 const body=$('text').value.trim()
 if((attached&&!photoRoute()||noteVoice&&!desktopRoute())){$('route').click();return false}
 if((!body&&!attached&&!tableAttachments.length)||busy||choosing||!linked||(!voice&&(dictating||finishing)))return false
 const direct=!routeModes.includes(who)
 let model=direct&&selectedModel()
 if(direct&&(!model||model.disabled||model.offline)){
   toast('Selected model is unavailable. Your draft is still here.')
   void agents.refresh()
   return false
 }
 let queued=false
 const owner=keys,selectedRoute=who,input=$('text'),wasReadOnly=input.readOnly
 const check=navigator.onLine!==false&&agents.canManualRecipientCheck()&&eligibleManualCheck({row:model,body,enabled:readings.enabled(),reply:quote?.id,voiceProfile:noteVoice})
 if(check)input.readOnly=true
 busy=true;fit()
 try{
  if(check){
   // The prompt is not an outbox item. Preserve the exact draft before waiting
   // so a terminated/reopened page cannot silently dispatch or lose its text.
   const version=++draftVersion
   try{const saved=await owner.seal({body:'Draft',draft:input.value,to:selectedRoute,quote:draftQuote(),voiceProfile:noteVoice,tableRefs:tableAttachments,spokenRanges,clips:draftParts.map(p=>p.id)});if(version===draftVersion&&keys===owner)await put('localDraft',saved)}catch{}
   const alternate=await manualRecipient.check(owner,model.key,body,spokenRanges.length>0)
   if(!linked||keys!==owner)return false
   const other=alternate&&directModels().find(row=>row.key===alternate&&directRecipient(row)&&row.route===row.key&&(!attached||row.key==='coordinator'||row.key.startsWith('worker/')||row.acceptsImage===true))
   if(other&&other.key!==model.key)model=await chooseRecipient({container:()=>$('recorder').open?$('recorder'):$('composer'),selected:model,alternate:other,onLayout:()=>{sizeDock();fit()}})
   if(!linked||keys!==owner)return false
  }
  const refs=tableRefList(tableAttachments)
   const prepared=tableRefBody(body,refs)
   if(refs.length&&prepared.length>8000){toast('Shorten the draft before sending the Table references.');return false}
   const msg={body:prepared||'Photo',...(refs.length?{tableRefs:refs,tableCaption:body}:{}),...(model?agentAddress(model):{to:selectedRoute}),reply:quote?.id||null,
    ...((model?model.key==='coordinator'||model.key.startsWith('worker/'):desktopRoute())&&readings.enabled()?{jev:true}:{})}
  if(noteVoice)msg.voiceProfile=noteVoice
  if(body&&spokenRanges.length)msg.dictated=true
  const parts=msg.dictated?draftParts.slice():[]
  if(parts.length)msg.dictations=parts.map(({id,seconds,source})=>({id,seconds,source}))
  if(attached)msg.photo={width:attached[0].width,height:attached[0].height,count:attached.length,captioned:!!body}
  const envelope=await keys.seal(msg)
  const kind=attached?.length>1?'album':'photo'
  const photo=attached?await keys.photoSeal(await packPhotos(attached.map(image=>image.blob)),envelope.id,kind):null
  const item={envelope,at:Date.now(),body:msg,photo,kind,voice,parts,preparing:!!onQueued};pending.push(item)
  try{
   if(audioRecord){const requestId=audioRecord.envelope.id;await queueRecording(pending.map(({envelope,at,photo,kind,parts})=>({envelope,at,photo,kind,parts})));rememberSettledVoice(requestId);audioRecord=null}
   else await persistOut()
   queued=true
  }catch(err){pending=pending.filter(p=>p!==item);throw err}
  draftVersion++
  markVoice(null);clearSpoken();void put('draftRecordings',null)
  await put('localDraft',null).catch(()=>toast('Could not clear the saved draft.'))
  if(attached){photos.set(envelope.id,attached.map(image=>image.url));dropPhoto(true)}
  $('text').value='';tableAttachments=[];paintTableAttachments();navigation.visit('all');clearQuote()
  // Commit the input reset and the outgoing bubble in one render. The relay
  // can finish uploading in the background once the encrypted outbox is safe.
  item.preparing=false
  const follow=(!voice&&!msg.dictated)||nearBottom()
  onQueued?.()
  draw(follow)
  void flush();return true
 }catch(e){if(!queued)toast('Could not queue that message. Your draft is preserved.');return queued}
 finally{if(check)input.readOnly=wasReadOnly;busy=false;fit()}
}
// Keep the live cursor independent of backwards paging. The first request
// authenticates this device and returns the newest rows in one round trip.
let cursor=0,visibleCount=64,olderBefore=0,paging=false,pageTimer,firstBatch
const pageSize=64
function revealMessage(id){
 if($('m-'+id))return
 const index=history.findIndex(m=>m.id===id)
 if(index<0)return
 visibleCount=Math.max(visibleCount,history.length-index+pending.length+32)
 draw()
}
function extendHistory(node){
 if(initialLoad||!linked||trail.open||filter||returnTo||workspace.visible()||node!==$('conversation')||!node.clientHeight)return
 if(node.scrollHeight<=node.clientHeight+20)return
 const available=pictures.merge(history).length+pending.length
 if(visibleCount>=available){if(olderBefore)queueEarlier(0);return}
 visibleCount+=pageSize
 draw()
}
function queueEarlier(ms){
 clearTimeout(pageTimer)
 if(!olderBefore||!linked||document.hidden||paging)return
 pageTimer=setTimeout(()=>void earlierPage(),ms)
}
async function earlierPage(){
 if(!olderBefore||!linked||document.hidden||paging)return
 const before=olderBefore,session=keys,device=self.code
 paging=true
 let next=85
 try{
   const r=await api('messages',{before,after:0,wait:0},AbortSignal.timeout(20000))
   if(!linked||session!==keys||self?.code!==device)return
   const ids=new Set([...history.map(m=>m.id),...pending.map(p=>p.envelope.id)])
   const seen=new Set(history.filter(m=>m.author==='you'&&m.reply).map(m=>m.reply))
   const additions=[]
   for(let offset=0;offset<r.items.length;offset+=24){
     if(session!==keys||!linked)return
     const items=await Promise.all(r.items.slice(offset,offset+24).map(async row=>{
       if(row.seq>=before||ids.has(row.id))return
       ids.add(row.id)
       const reader=row.device===device?session:earlier.get(row.device)
       if(!reader)return
       const m=await reader.open(row).catch(()=>null)
       if(m&&m.kind!=='voice'&&m.kind!=='draft')return restoreAgentLabel({...m,device:row.device})
     }))
     additions.push(...items.filter(Boolean))
     if(offset+24<r.items.length)await new Promise(resolve=>setTimeout(resolve,0))
   }
   if(!linked||session!==keys||before!==olderBefore)return
   olderBefore=r.olderBefore>0&&r.olderBefore<before?r.olderBefore:0
   if(!additions.length)return
   const previousLength=history.length
   history.unshift(...additions)
   outputs.refresh()
   appendEarlierReplies()
   history.sort((a,b)=>a.seq-b.seq)
   readings.messagesChanged()
   refreshPin()
   const panel=$('conversation')
   const restoredPosition=navigation?.restorePending()
   if(filter){if(!restoredPosition)draw()}
   else{
     for(const m of additions)if(m.author==='you'&&m.reply)seen.add(m.reply)
     chatActionCount=history.filter(m=>m.ask&&m.author!=='you'&&(!m.device||m.device===device)&&!seen.has(m.id)&&!dismissedQuestions.has(m.id)).length
     $('count').textContent=chatActionCount+computerApprovals.count()||''
     if(!restoredPosition){if(returnTo)find()
     else if(panel.scrollTop<160&&!nearBottom())extendHistory(panel)
     else if(previousLength<visibleCount&&nearBottom())draw(true)}
   }
 }catch{next=3500}
 finally{paging=false;queueEarlier(next)}
}
document.addEventListener('visibilitychange',()=>{if(!document.hidden)queueEarlier(120)})
async function sync(){
 if(syncing||!linked||document.hidden)return
 syncing=true;socketWake=false
 const ctrl=controller=new AbortController()
 try{
  const start=firstBatch
  firstBatch=null
  const r=start?await start:await api('messages',{after:cursor,recent:initialLoad&&!cursor,wait:realtime.ready()?0:initialLoad?0:cursor||liveInput?16:0,liveAfter:liveSequence,ackLive,quick:!!liveInput,appApprovals:true,localPictures:true,meters:true},ctrl.signal)
  if(r.initialError)throw r.initialError
  if(initialLoad&&r.olderBefore>0)olderBefore=r.olderBefore
  pictures.receive(r.pictures)
  void readings.refresh(r.meterSeq)
  await computerApprovals.receive(r.approvals)
  ackLive=false
  for(const packet of r.streams||[]){
    liveSequence=Math.max(liveSequence,packet.seq);ackLive=true
    if(packet.from!=='pc')continue
    try{
      const item=await keys.open(packet)
      if(item.kind==='manualRecipientResult'){manualRecipient.receive(item);continue}
      if(item.kind==='nowPlayingState'){nowPlaying.receive(item,packet.seq);continue}
      if(item.kind==='jarvisState'){if(packet.from==='pc')jarvisState(item);continue}
      if(item.kind==='voiceList'||item.kind==='voicePart'){recorded.receive(item);continue}
      if(item.kind==='ratingResult'){toast(item.body);continue}
      if(['agentList','agentPortrait','agentStopResult','publicToolResult','agentPublicActivity'].includes(item.kind)){await agents.receive(item,packet);continue}
      if(item.kind==='meter'){await readings.apply(item);continue}
      if(item.kind==='recall'){recall.receive(item);continue}
      if(item.kind==='pcUsage'){usage.receive(item);continue}
      if(item.kind==='settingsHealth'){settingsHealth.receive(item);continue}
      if(item.kind==='receiptBatch'){await restoreReceipts(item);continue}
      if(item.kind==='workspace'){void workspace.receive(item).catch(()=>toast('Could not refresh the board.'));continue}
      if(item.kind==='activity'){
        await announce(item)
        continue
      }
      if(item.kind==='micFinalizing'||item.kind==='preview'){receiveMicPreview(item,packet);continue}
    }catch{}
  }
  $('status').textContent='Messages'
  let changed=false
  const opened=await Promise.all(r.items.map(async row=>{
    const reader=row.device===self.code?keys:earlier.get(row.device)
    if(reader)return reader.open(row).catch(()=>null)
  }))
  for(const [index,row] of r.items.entries()){
   cursor=Math.max(cursor,row.seq)
   if(history.some(m=>m.id===row.id)||pending.some(m=>m.envelope.id===row.id))continue
   try{
    const message=opened[index]
    if(message===undefined)continue
    if(!message)throw Error('Unreadable message')
    message.device=row.device
    restoreAgentLabel(message)
    if(!initialLoad&&message.kind==='safetyResolution'&&message.author==='system')toast(message.body)
    if(message.kind==='voice')continue
    if(message.kind==='draft'){
      await receiveVoiceDraft(message,row)
      continue
    }
    if(message.author==='system'&&message.voiceProfiles&&!initialLoad)toast(message.body)
    if(message.author!=='you'&&!message.voiceProfiles&&!nearBottom())unread++
    if(message.author!=='you'&&message.reply&&!message.ongoing){
      if(!workerPhase(deliveryTimes.get(message.reply)?.at(-1)?.phase))delivery(message.reply,null)
      for(const [key,item] of activities)if(item.reply===message.reply&&(!fanoutLabel(message.reply)||matchingAgent(item,answerIdentity(message)))||(!item.reply&&item.label===names[message.author]))clearActivity(key)
    }
    history.push(message);changed=true}
   catch{toast('An unreadable message was skipped.')}
  }
  if(initialLoad&&!r.more){
    initialLoad=false;history.sort((a,b)=>a.seq-b.seq);draw(true);sizeDock();navigation?.restoreInitial()
    $('starting').hidden=true
    queueEarlier(430)
    void refreshReceipts()
  }else if(changed&&!initialLoad){history.sort((a,b)=>a.seq-b.seq);draw();if(returnTo&&$('find').value)find()}
  if(cursor>lastRead&&!document.hidden){lastRead=cursor;void api('seen',{seq:cursor}).catch(()=>{})}
  idle(r.more||socketWake?0:(liveInput||voiceReply)?140:realtime.ready()?30000:cursor?220:2000)
 }catch(e){
  if(e.status===401||e.status===409){
    if(trail.open)trail.close();readings.reset();agents.reset();notes.reset();recorded.reset();markVoice(null);clearSpoken();parallelMic?.cancel();reports.reset();outputs.reset();pictures.reset();computerApprovals.reset();realtime.stop();earlyVoiceDrafts.clear();settledVoiceRequests.clear();linked=false;history=[];forkRequests.clear();pending=[];tableAttachments=[];paintTableAttachments();recentDirectRoutes.clear();cursor=lastRead=0;keys=null;earlier.clear()
    for(const urls of photos.values())for(const url of urls)URL.revokeObjectURL(url)
    navigation?.reset();photos.clear();$('conversation').replaceChildren();$('text').value=''
    document.querySelectorAll('dialog[open]').forEach(d=>d.close())
    self=null;await clear();joinScreen();show('This installation is no longer connected.');return
  }
  if(!ctrl.signal.aborted){
    $('status').textContent='Reconnecting…'
    if(initialLoad){$('starting').textContent='Reconnecting…';setTimeout(()=>{if(initialLoad){$('starting').hidden=true;initialLoad=false;draw(true);navigation?.restoreInitial()}},5500)}
  }
  idle(ctrl.signal.aborted?80:5000)
 }finally{syncing=false;if(socketWake&&linked&&!document.hidden){socketWake=false;idle(0)}}
}
document.addEventListener('visibilitychange',()=>{if(document.hidden){realtime.stop();controller?.abort();clearTimeout(loop)}else{if(linked)realtime.start();if(pending.length)flush();void flushRecordings();idle(20);void refreshReceipts()}})
window.addEventListener('online',()=>{if(pending.length)flush();void flushRecordings();idle(25);void refreshReceipts()})
navigator.serviceWorker?.addEventListener('message',event=>{
 if(event.data==='openCards'&&!dictating&&linked)$('attention').click()
 controller?.abort();idle(15)
})
function canPush(){return 'Notification' in window&&'PushManager' in window&&'serviceWorker' in navigator}
async function notificationState(){
 const current=await (await reg)?.pushManager?.getSubscription().catch(()=>null)
 const enabled=!!current&&canPush()&&Notification.permission==='granted'
 $('enableBar').hidden=enabled||!canPush()||!!(await get('dismissed'))
 $('notify').disabled=!canPush()
 $('notify').textContent=enabled?'Turn notifications off':'Enable notifications'
 $('testPush').hidden=$('previewRow').hidden=!enabled
 $('pushState').textContent=enabled?'Notifications are on.':!canPush()?'Open the Home Screen app to enable notifications.':Notification.permission==='denied'?'Allow notifications for turtle-hares in device settings.':'Choose whether to receive messages with the app closed.'
 $('preview').checked=!!(await get('previews'))
 return current
}
const usage=usagePanel({
 seal:()=>keys.seal({kind:'pcUsageRequest',body:'PC usage'}),
 send:box=>api('live',box,AbortSignal.timeout(6000)),
 load:()=>get('pcUsage'),
 save:metrics=>put('pcUsage',metrics)
})
const hibernate=hibernatePanel({panel:$('preferences'),api})
const settingsHealth=settingsHealthPanel({seal:()=>keys.seal({kind:'settingsHealthRequest',body:'Settings health'}),send:box=>api('live',box,AbortSignal.timeout(6500)),release})
const automations=automationPanel({anchor:document.getElementById('mediaSourceSettings'),api,seal:payload=>keys.seal(payload),openEnvelope:packet=>keys.open(packet),agentRows:()=>agents.members()})
$('settings').onclick=()=>{$('preferences').openPage();usage.open();settingsHealth.open();hibernate.open();automations.open();nowPlaying.openSettings?.();notificationState();void askJarvis()}
$('jarvisEnabled').onchange=()=>void askJarvis($('jarvisEnabled').checked)
$('preferences').addEventListener('close',()=>{clearTimeout(jarvisRefresh);clearTimeout(jarvisTimer);jarvisRequest=null;jarvisKnown=false})
$('hideEnable').onclick=()=>{put('dismissed',true);$('enableBar').hidden=true}
async function changePush(e){
 if(!canPush())return
 const button=e.currentTarget;button.disabled=true
 try{
  const permission=Notification.permission==='default'?await Notification.requestPermission():Notification.permission
  if(permission!=='granted')throw Error('Allow notifications in Settings first.')
  const worker=await reg
  if(!worker)throw Error('Reopen the Home Screen app and try again.')
  const current=await worker.pushManager.getSubscription()
  if(current&&button===$('notify')){
    await api('subscribe',{subscription:null});await current.unsubscribe();await put('dismissed',true)
  }else{
    const sub=current||await worker.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:decode(self.vapid)})
    await api('subscribe',{subscription:await keys.seal({body:JSON.stringify(sub.toJSON())},'subscription')})
    await put('dismissed',false)
    toast('Notifications on. A test will arrive from your PC.')
  }
 }catch(err){$('pushState').textContent=err.message;toast(err.message)}
 finally{button.disabled=false;await notificationState()}
}
$('enable').onclick=$('notify').onclick=changePush
$('preview').onchange=e=>put('previews',e.target.checked)
$('testPush').onclick=async()=>{try{await api('push-test');$('pushState').textContent='Test requested. Your PC sends it when online.'}catch(e){$('pushState').textContent=e.message}}
$('disconnect').onclick=()=>$('confirm').showModal()
$('forget').onclick=async()=>{try{await api('disconnect');await disconnectHere()}catch{$('confirm').close();$('pushState').textContent='Could not disconnect. Check your connection.'}}
async function enter(){
 visibleCount=pageSize;olderBefore=0;clearTimeout(pageTimer)
 firstBatch=api('messages',{after:0,recent:true,wait:0,liveAfter:0,ackLive:false,appApprovals:true,localPictures:true,meters:true},AbortSignal.timeout(16000)).catch(initialError=>({initialError}))
 for(const [id,events] of (await get('messagePhases'))||[]){
   deliveryTimes.set(id,events)
   const last=events.filter(e=>!fanoutPhase(e.phase)).at(-1),multiple=fanoutLabel(id)
   if(multiple)receipts.set(id,multiple)
   else if(last&&!['idle','withdrawn'].includes(last.phase)&&(workerPhase(last.phase)||Date.now()-last.at<86400000))receipts.set(id,receiptLabel(last,id)+' · '+receiptTime(last.at))
 }
 initialLoad=true;$('starting').hidden=false;$('starting').textContent='Loading messages…'
 keys=await channel(self,self.desk,'phone',self.code)
 if(self.archive===undefined){
   const st=await api('status').catch(()=>null)
   if(st?.paired&&st.code===self.code){self.archive=st.archive||null;await put('device',self)}
 }
 earlier=await pastChannels(keys,self.archive)
 for(const p of (await get('out'))||[]){try{pending.push({...p,body:await keys.open(p.envelope)})}catch{}}
 linked=true;realtime.start();$('route').hidden=false;await readings.boot();void agents.preload();nowPlaying.start()
 if(window.location.hash==='#cards')navigation.visit('attention')
 void workspace.preload()
 void usage.preload()
 $('gate').hidden=true;$('settings').hidden=false;$('thread').hidden=false
 $('status').textContent='Connecting…'
 $('inlineDictation').checked=(await get('inlineDictation'))===false
 $('composer').toggleAttribute('data-inline',inlineMode())
 $('inlineDictation').onchange=async()=>{
   const enabled=inlineMode()
   $('composer').toggleAttribute('data-inline',enabled)
   try{await put('inlineDictation',enabled)}catch{toast('Could not save dictation preference.')}
 }
 const mode=await get('dictateMode')
 const tactile=ios&&('switch' in $('micSwitch')||/OS (18|19|2\d)_/.test(navigator.userAgent))
 $('clickSetting').hidden=!tactile
 $('useSwitch').checked=tactile&&((await get('useSwitch'))??true)
 $('useSwitch').onchange=()=>{void put('useSwitch',$('useSwitch').checked);fit()}
 $('dictateMode').options[0].disabled=!Recognizer
 $('dictateMode').value=Recognizer&&(mode==='browser'||(!ios&&mode!=='pc'))?'browser':'pc'
 dismissedQuestions=new Set(await get('dismissedQuestions')||[])
 pinned=await get('pin')||null;savedLater=new Set((await get('later'))||[])
 const draft=await get('reloadDraft')||await get('localDraft')
 const savedRoute=await get('preferredRoute')
 const recent=await get('recentDirectRoutes');recentDirectRoutes=new Map(Array.isArray(recent)?recent.filter(r=>Array.isArray(r)&&typeof r[0]==='string'&&Number.isFinite(r[1])).slice(0,100):[])
 preferredRoute=destination(savedRoute)
 route(preferredRoute,false)

 if(draft){
   try{
     const msg=await keys.open(draft);recoverDraft(msg,savedRoute)
     const savedParts=await get('draftRecordings')
     draftParts=(savedParts||[]).filter(p=>msg.clips?.includes(p.id))
   }catch{}
   await put('reloadDraft',null)
 }
 await restoreRecording()
 draw(true);fit();sizeDock()
 if(pending.length)flush()
 void flushRecordings()
 notificationState().catch(()=>{})
 void sync()
}
// Shared device-scoped workspace transport. Legacy peer enter()/sync()/keys remain unchanged.
async function enterSharedWorkspace(invitation=null){
 const transport=await sharedHarnessWorkspace(invitation)
 if(!transport)return false
 let page,board
 try{page=await transport.request('chat');board=await transport.request('board')}catch(e){transport.close();throw e}
 if(!Array.isArray(page?.entries)||!Array.isArray(board?.cards)||!Array.isArray(board?.plans)){transport.close();throw Error('Workspace unavailable')}
 // An already connected incumbent peer keeps its active UI and transport.
 if(linked){transport.close();return true}
 sharedWorkspace?.close();sharedWorkspace=transport;sharedOlder=page.before;sharedBoard=board;history=page.entries;visibleCount=history.length;initialLoad=false;filter=false
 sharedCapabilities=page.capabilities||{};if(sharedCapabilities.approvals)await mountSharedApprovals();sharedRecipients=sharedCapabilities.send===true?(await transport.request('recipients')).filter(r=>r.available&&r.supported):[];sharedTarget=sharedRecipients.some(r=>r.key==='auto')?'auto':sharedRecipients.length===1?sharedRecipients[0].key:null
 $('starting').hidden=true;$('gate').hidden=true;$('thread').hidden=false;$('settings').hidden=true;$('route').hidden=true
 // The current provider advertises reads only. Do not fake the legacy peer, send or approvals.
 $('composer').hidden=!sharedRecipients.length;setSharedStatus('Connected to housebot');$('reader').open&&$('reader').close();if(sharedRecipients.length)mountSharedComposer();mountSharedSearch();mountSharedBoardControls()
 const nav=$('tabs');for(const b of nav.querySelectorAll('button'))b.hidden=!['all','tasksTab',...(sharedApprovalUI?['attention']:[])].includes(b.id)
 const select=which=>{const chat=which==='all',cards=which==='attention';filter=cards;$('conversation').hidden=!(chat||cards);$('workspace').hidden=chat||cards;$('composer').hidden=!chat||!sharedRecipients.length;$('all').setAttribute('aria-pressed',String(chat));$('attention').setAttribute('aria-pressed',String(cards));$('tasksTab').setAttribute('aria-pressed',String(!chat&&!cards));if(chat||cards)draw(true);else renderSharedTaskView().catch(e=>toast(e.message))}
 $('all').onclick=()=>select('all');$('attention').onclick=()=>select('attention');$('tasksTab').onclick=()=>select('tasksTab');select('all');scheduleSharedRefresh()
 return true
}
// Keep the incumbent app's existing visible chat refresh cadence, with the shared device provider.
function scheduleSharedRefresh(){clearTimeout(sharedRefreshTimer);if(sharedWorkspace&&!document.hidden)sharedRefreshTimer=setTimeout(()=>void refreshSharedHistory(),3000)}
async function refreshSharedHistory(){
 if(sharedRefreshing||!sharedWorkspace||document.hidden)return
 sharedRefreshing=true;try{if(!sharedQuery){const page=await sharedWorkspace.request('chat'),seen=new Set(page.entries.map(m=>m.id));const next=[...history.filter(m=>!seen.has(m.id)),...page.entries];if(JSON.stringify(next)!==JSON.stringify(history)){history=next;visibleCount=history.length;draw(false)}}if(sharedApprovalUI)await refreshSharedApprovals()}
 catch{try{const prior=sharedWorkspace,transport=await sharedHarnessWorkspace();if(transport){sharedWorkspace=transport;prior.close()}}catch{}}
 finally{sharedRefreshing=false;scheduleSharedRefresh()}
}
window.addEventListener('pagehide',()=>{clearTimeout(sharedRefreshTimer);clearTimeout(sharedStatusTimer);sharedWorkspace?.close()})
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&sharedWorkspace){void refreshSharedHistory();if(sharedPending.size)void refreshSharedReceipt()}})
async function mountSharedApprovals(){sharedOwnerIdentity=await get('housebotDevice');if(!sharedOwnerIdentity)return
 sharedApprovalUI=appPermissions({identity:()=>sharedOwnerIdentity,api:(op,args)=>{if(op!=='board-app-decision')throw Error('Approval operation unavailable');return sharedWorkspace.approvalDecision(args)},notice:toast,changed:()=>{$('count').textContent=sharedApprovalUI.count()||'';if(filter)draw(false)}});await refreshSharedApprovals()
}
async function refreshSharedApprovals(){const pending=await sharedWorkspace.approvalPending();if(!Array.isArray(pending?.requests))throw Error('Approval requests unavailable');await sharedApprovalUI.receive(pending.requests)}
function setSharedStatus(value){const node=$('status');if(node)node.textContent=value}
function mountSharedComposer(){
 const input=$('text'),send=$('send'),routeButton=$('route')
 const refresh=()=>{fitText();send.hidden=false;send.disabled=sharedSending||!sharedTarget||!input.value.trim();$('to').textContent=sharedRecipients.find(r=>r.key===sharedTarget)?.name||'Choose agent';sizeDock()}
 sharedComposerRefresh=refresh;input.oninput=refresh;routeButton.hidden=false
 for(const id of ['attach','mic','switchMic'])$(id).hidden=true
 routeButton.onclick=()=>{const choices=$('directRoutes'),modes=$('routeModes');choices.replaceChildren();const auto=sharedRecipients.find(r=>r.key==='auto');modes.hidden=!auto;for(const button of modes.querySelectorAll('[data-to]')){button.hidden=button.dataset.to!=='auto'||!auto;if(!button.hidden)button.onclick=()=>{sharedTarget=auto.key;$('choices').close();refresh()}}for(const row of sharedRecipients.filter(r=>r.key!=='auto')){const b=el('button','',row.name);b.type='button';b.onclick=()=>{sharedTarget=row.key;$('choices').close();refresh()};choices.append(b)}$('choices').showModal()}
 $('cancelReply').onclick=()=>{sharedReply=null;$('quote').hidden=true}
 $('composer').onsubmit=async e=>{e.preventDefault();if(sharedSending||!sharedTarget||!input.value.trim())return
  const body=input.value.trim(),target=sharedTarget,reply=sharedReply?.id??null;const fingerprint=JSON.stringify([body,target,reply]);if(sharedDraftRequest?.fingerprint!==fingerprint)sharedDraftRequest={fingerprint,id:crypto.randomUUID()};const {id}=sharedDraftRequest;sharedSending=true;refresh()
  try{const receipt=await sharedWorkspace.request('message',{id,body,target,reply});if(receipt?.id!==id||!['accepted','delivered'].includes(receipt.stage))throw Error('Message acceptance unavailable');sharedPending.set(id,{receipt,body,reply,target});sharedReceiptLabels.set(id,'Accepted');sharedDraftRequest=null;if(!history.some(m=>m.id===id))history.push({id,body,reply,author:'you',at:receipt.acceptedAt});visibleCount=history.length;draw(false);input.value='';sharedReply=null;$('quote').hidden=true;setSharedStatus(receipt.stage==='delivered'?'Delivered':'Accepted by housebot');void refreshSharedReceipt()}
  catch(e){toast(e.message||'Message acceptance unavailable')}
  finally{sharedSending=false;refresh()}
 }
 refresh()
}
function chooseSharedReply(m){sharedReply=m;const target=[m.target,m.agentKey].find(key=>sharedRecipients.some(r=>r.key===key));if(target)sharedTarget=target;$('quote').hidden=false;$('replyBody').textContent=m.body||'';sharedComposerRefresh?.();$('text').focus()}
async function refreshSharedReceipt(){
 clearTimeout(sharedStatusTimer);if(!sharedWorkspace||!sharedPending.size)return
 for(const [id,entry] of sharedPending){try{const receipt=await sharedWorkspace.request('message.status',{id});if(receipt?.id!==id)throw Error('Message receipt unavailable');entry.receipt=receipt
  const replies=Array.isArray(receipt.responses)?receipt.responses:receipt.response?[{response:receipt.response,responseId:receipt.responseId}]:[]
  for(const r of replies){const m=r.response;if(!m||m.id!==r.responseId||m.reply!==id||typeof m.body!=='string'||!Number.isFinite(m.at))throw Error('Stored reply unavailable');if(!history.some(x=>x.id===m.id))history.push({...m,author:'agent',agentLabel:m.author?.id||m.target})}
  const expected=Array.isArray(receipt.recipients)?receipt.recipients.length:0,stage=receipt.stage,terminal=['delivered','partial','failed','cancelled'].includes(stage),label=stage==='delivered'?'Delivered':stage==='partial'?'Partially delivered':stage==='failed'?'Failed':stage==='cancelled'?'Cancelled':expected>1?'Replies '+replies.length+'/'+expected:'Accepted by housebot'
  sharedReceiptLabels.set(id,label);setSharedStatus(label);if(terminal)sharedPending.delete(id)
 }catch(e){setSharedStatus('Message status unavailable')}}
 try{const page=await sharedWorkspace.request('chat',{query:sharedQuery});const seen=new Set(page.entries.map(m=>m.id));history=[...history.filter(m=>!seen.has(m.id)),...page.entries];visibleCount=history.length;draw(false)}catch{}
 if(sharedPending.size&&!document.hidden)sharedStatusTimer=setTimeout(()=>void refreshSharedReceipt(),1500)
}
function mountSharedBoardControls(){
 const top=$('workspace').querySelector('.workTop');if(top)top.hidden=false
 $('workFilters').hidden=true;$('workComputers').hidden=true;$('workSummary').hidden=true
 for(const [id,mode] of [['cardsTab','cards'],['plansTab','plans'],['tableTab','table'],['tablesTab','tables']]){const button=$(id);button.hidden=(mode==='table'||mode==='tables')&&!sharedCapabilities.tableRead;button.onclick=()=>{sharedTaskView=mode;void renderSharedTaskView().catch(e=>toast(e.message))}}
}
async function renderSharedTaskView(){
 for(const [id,mode] of [['cardsTab','cards'],['plansTab','plans'],['tableTab','table'],['tablesTab','tables']])$(id).setAttribute('aria-pressed',String(sharedTaskView===mode))
 sharedTablePane?.dispose();sharedTablePane=null
 if(sharedTaskView==='table')return renderSharedTable(sharedTableId)
 if(sharedTaskView==='tables')return renderSharedTableDirectory()
 return renderSharedBoard()
}
function renderSharedBoard(){
 const body=$('workBody');body.replaceChildren();body.className=sharedTaskView==='plans'?'plans':'cards'
 const plans=sharedTaskView==='plans',items=plans?sharedBoard.plans:sharedBoard.cards,title=plans?'Plans':'Tasks';body.append(el('h3','',title))
 for(const item of items){const n=el('article','workCard');n.dataset.id=item.id;const title=messageButton(item.title||item.id,()=>openSharedTask(item.id).catch(e=>toast(e.message)));n.append(title);if(item.state)n.append(el('small','',item.state));body.append(n)}
 if(!items.length)body.append(el('p','boardEmpty','No '+title.toLowerCase()+'.'))
}
async function openSharedTask(id){
 const result=await sharedWorkspace.request('board.get',{id});const item=result?.task;if(!item||item.id!==id)throw Error('Task unavailable')
 const body=$('workBody');body.replaceChildren();body.append(messageButton('Back to tasks',renderSharedBoard),el('h3','',item.title))
 if(item.state)body.append(el('p','jobState',item.state));if(item.notes)body.append(el('p','',item.notes));if(item.goal?.objective)body.append(el('h4','','Objective'),el('p','',item.goal.objective));if(item.goal?.acceptance?.length){const list=el('ul');for(const text of item.goal.acceptance)list.append(el('li','',text));body.append(el('h4','','Acceptance criteria'),list)}
 for(const [title,list] of [['Parent',result.parent?[result.parent]:[]],['Children',result.children||[]],['Waiting on',result.waiting||[]],['Unlocks',result.unlocks||[]]])if(list.length){body.append(el('h4','',title));for(const m of list)if(m)body.append(messageButton(m.title||m.id,()=>openSharedTask(m.id).catch(e=>toast(e.message))))}
 if(sharedCapabilities.notes){const section=el('section','taskGroup');section.append(el('h4','','Notes'));body.append(section);const load=async before=>{const result=await sharedWorkspace.request('board.notes',{id,action:'list',...(before?{before}:{})});if(result.id!==id||!Array.isArray(result.notes))throw Error('Notes unavailable');section.querySelector('[data-shared-older]')?.remove();for(const note of result.notes){const row=el('article','taskNote');row.dataset.id=note.id;row.append(el('small','',note.author),el('p','',note.text));section.append(row)}if(result.before){const b=messageButton('Earlier notes',()=>load(result.before).catch(e=>toast(e.message)));b.dataset.sharedOlder='true';section.append(b)}};await load()}
}
async function sharedDirectory(){const tables=[];let offset=0;for(;;){const page=await sharedWorkspace.request('table.list',{offset});if(!Array.isArray(page.tables))throw Error('Table directory unavailable');tables.push(...page.tables);if(page.next===undefined)break;if(!Number.isSafeInteger(page.next)||page.next<=offset)throw Error('Invalid table cursor');offset=page.next}return tables}
async function renderSharedTableDirectory(){const tables=await sharedDirectory(),body=$('workBody');if(sharedTaskView!=='tables')return;body.replaceChildren();body.className='cards';for(const table of tables){const item=el('article','workCard');item.dataset.id=table.id;item.append(messageButton(table.name,()=>{sharedTableId=table.id;sharedTaskView='table';void renderSharedTaskView().catch(e=>toast(e.message))}),el('p','',table.description||''),el('small','',String(table.count??0)+' items'));body.append(item)}}
async function renderSharedTable(id){
 const tables=await sharedDirectory(),metadata=tables.find(t=>t.id===id);if(!metadata)throw Error('Table unavailable');const body=$('workBody');if(sharedTaskView!=='table'||id!==sharedTableId)return;body.replaceChildren();body.className='table';
 const tablePage=async search=>{let offset=0;const items=[];for(;;){const page=await sharedWorkspace.request('table.read',{table:id,offset,...(search?{search}:{})});if(page.table!==id||!Array.isArray(page.items))throw Error('Table unavailable');items.push(...page.items.map(row=>({...row,body:row.preview||''})));if(page.next===undefined)break;if(!Number.isSafeInteger(page.next)||page.next<=offset)throw Error('Invalid table cursor');offset=page.next}return items};const readSnapshot=async()=>({id,metadata,tables,items:await tablePage()});const readItem=async itemId=>{const full=await sharedWorkspace.request('table.read',{table:id,id:itemId});if(full.item?.id!==itemId||full.item.table!==id)throw Error('Table item unavailable');return full.item}
 sharedTablePane=createSharedTablePane({host:body,readSnapshot,readItem,searchItems:tablePage,loadCamera:key=>get('sharedTableCamera/'+key),saveCamera:(key,value)=>put('sharedTableCamera/'+key,value),notice:toast,onOpenTable:key=>{sharedTableId=key;void renderSharedTaskView().catch(e=>toast(e.message))},onBackToDirectory:()=>{sharedTaskView='tables';void renderSharedTaskView().catch(e=>toast(e.message))}});await sharedTablePane.refresh();const survey=await sharedWorkspace.request('table.survey',{table:id});$('workState').textContent=String(survey.count)+' items'
}
function mountSharedSearch(){
 const input=$('find');let timer
 // Reuse the existing search action on the shared device view instead of opening legacy-only settings.
 $('thread').insertBefore($('openSearch'),$('searchLine'));
 const search=async()=>{const generation=++sharedSearchGeneration,query=input.value.trim(),page=await sharedWorkspace.request('chat',{query});if(generation!==sharedSearchGeneration)return;sharedQuery=query;sharedOlder=page.before;history=page.entries;visibleCount=history.length;$('matches').textContent=page.entries.length+' on this page';draw(false)}
 $('openSearch').onclick=()=>{$('searchLine').hidden=false;input.focus();$('savedFilter').hidden=true;$('recallModes').hidden=true}
 $('closeSearch').onclick=()=>{clearTimeout(timer);input.value='';$('searchLine').hidden=true;void search().catch(e=>toast(e.message))}
 input.oninput=()=>{clearTimeout(timer);timer=setTimeout(()=>void search().catch(e=>toast(e.message)),250)}
 input.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();clearTimeout(timer);void search().catch(e=>toast(e.message))}else if(e.key==='Escape')$('closeSearch').click()}
}
async function olderSharedMessages(){
 if(!sharedWorkspace||!sharedOlder)return
 const page=await sharedWorkspace.request('chat',{before:sharedOlder,query:sharedQuery});const seen=new Set(history.map(m=>m.id));history=[...page.entries.filter(m=>!seen.has(m.id)),...history];sharedOlder=page.before;visibleCount=history.length;draw(false)
}
async function boot(){
 self=await get('device')
 if(self?.paired)await enter()
 else if(self?.code){$('starting').hidden=true;if(self.companion)void showCompanion();else drawCode();void check()}
 else{try{if(await enterSharedWorkspace())return}catch{}joinScreen()}
}
boot().catch(()=>{$('starting').hidden=true;show('Device storage is unavailable. Open this app in a regular Safari window.')})
const recorder=$('recorder')
const theme=document.querySelector('meta[name="theme-color"]')
const normalTheme=theme.content
let stopWave,stopInlineWave
function inlineMode(){return !$('inlineDictation').checked}
function foldInline(turn){
 if(turn!==dictationId||!voiceSend||recorder.open||$('composer').dataset.voice!=='finishing'||!$('retryVoice').hidden)return
 const bar=composerBar
 const from=bar.getBoundingClientRect().height
 $('composer').dataset.fold='true'
 bar.style.removeProperty('min-height')
 const target=bar.getBoundingClientRect().height
 const text=$('text')
 text.scrollTop=text.scrollHeight
 if(from>target+1){
   foldMotion=bar.animate([{height:from+'px'},{height:target+'px'}],{duration:300,easing:'cubic-bezier(.25,.65,.3,1)'})
 }
}
function unfoldInline(){
 foldMotion?.cancel();foldMotion=null
 delete $('composer').dataset.fold
}
function clearInlineWave(){
 unfoldInline()
 stopInlineWave?.();stopInlineWave=null
 $('inlineWave').hidden=true
 composerBar.style.removeProperty('min-height')
}
function recordingTheme(){
 const color=recorder.open?'#000000':normalTheme
 theme.content=color
 if(recorder.open)document.documentElement.style.setProperty('--record-chrome',color)
 else document.documentElement.style.removeProperty('--record-chrome')
}
recorder.onclose=()=>{
 if(recorder.open)return
 endBloom();stopWave?.();recordingTheme()
 if(!attached){$('recordAttachment').replaceChildren();$('recordAttachment').hidden=true}
}
function recordNotice(text=''){
 $('recordNotice').textContent=text
 $('recordNotice').hidden=!text
}
function syncRecorderPhoto(){
 const live=recorder.dataset.phase==='recording'
 $('recordRoute').textContent=displayRoute()
 $('recordAttach').hidden=!live&&recorder.dataset.phase!=='opening'
 $('recordAttach').setAttribute('aria-label',attached?'Add more photos':'Attach a photo')
 $('recordAttachment').hidden=!attached
 $('recordAttachment').inert=!live
 $('recordAttach').disabled=choosing
 $('endFull').disabled=choosing||!live
 $('stopSwitch').disabled=choosing||!live
}
$('recordAttach').onclick=()=>{
 if(!photoRoute()){
   recordNotice('Choose a model that accepts photos.')
   $('route').click()
   return
 }
 recordNotice()
 $('recordFile').value=''
 $('recordFile').click()
}
$('recordFile').onchange=()=>attachPhotos([...$('recordFile').files],dictationId)
$('recorder').addEventListener('paste',pastePhoto)

// Interpolate the same four cubic arcs from the composer to an ellipse
// and back to the screen corners. All four extrema travel in sync.
function expansionPath(box,w,h,t,roundness){
 const left=box.left*(1-t),top=box.top*(1-t)
 const right=w-(w-box.right)*(1-t),bottom=h-(h-box.bottom)*(1-t)
 const mid=(left+right)/2
 const rx=roundness*(right-left)/2+(box.rx||23)*(1-t)*(1-roundness)
 const ry=roundness*(bottom-top)/2+(box.ry||23)*(1-t)*(1-roundness)
 const dx=rx*.44771525,dy=ry*.44771525
 return 'path("M '+mid+' '+top+
   ' L '+(right-rx)+' '+top+' C '+(right-dx)+' '+top+' '+right+' '+(top+dy)+' '+right+' '+(top+ry)+
   ' L '+right+' '+(bottom-ry)+' C '+right+' '+(bottom-dy)+' '+(right-dx)+' '+bottom+' '+(right-rx)+' '+bottom+
   ' L '+(left+rx)+' '+bottom+' C '+(left+dx)+' '+bottom+' '+left+' '+(bottom-dy)+' '+left+' '+(bottom-ry)+
   ' L '+left+' '+(top+ry)+' C '+left+' '+(top+dy)+' '+(left+dx)+' '+top+' '+(left+rx)+' '+top+' Z")'
}
function expandRecorder(origin,waiting=false){
 if(!dictating||(!waiting&&!origin&&recorder.dataset.phase==='opening'))return
 if(recorder.open){
   if(origin&&recorder.hasAttribute('data-prepared')){
     // Keep the already-visible header, footer and transcript in place.
     $('recordWords').textContent=$('text').value
     origin.ready=origin.elapsed
     origin.expand()
   }
   return
 }
 recorder.toggleAttribute('data-opening',!!origin||waiting)
 recorder.toggleAttribute('data-prepared',waiting)
 if(waiting){
   $('recordWords').textContent='Waiting for microphone…'
 }else if(origin){
   origin.ready=origin.elapsed
   origin.expand()
 }else{
   const box=$('composer').querySelector('.bar').getBoundingClientRect()
   const w=window.innerWidth,h=window.innerHeight
   recorder.style.setProperty('--shape-start',expansionPath(box,w,h,0,0))
   recorder.style.setProperty('--shape-arch',expansionPath(box,w,h,.45,1))
   recorder.style.setProperty('--shape-crest',expansionPath(box,w,h,.85,.64))
   recorder.style.setProperty('--shape-end',expansionPath(box,w,h,1,0))
 }
 syncRecorderPhoto()
 if(!waiting)$('recordWords').textContent=$('text').value
 recorder.removeAttribute('data-staging')
 recorder.inert=false
 recorder.showModal()
 recordingTheme()
 followTranscript(true)
}
const collapseRecorder=()=>recorder.close()
$('collapseRecorder').onclick=collapseRecorder
$('micState').onclick=e=>{if(!e.target.closest('#retryVoice'))expandRecorder()}
$('cancelFull').onclick=()=>$('cancelMic').click()
$('endFull').onclick=()=>$('mic').click()
$('retryFull').onclick=()=>$('retryVoice').click()
let swipe
recorder.onpointerdown=e=>{
 if(!e.isPrimary||e.target.closest('button,.photoStrip'))return
 if(e.target===$('recordWords')&&e.target.scrollTop>0)return
 swipe={id:e.pointerId,x:e.clientX,y:e.clientY}
 recorder.setPointerCapture?.(e.pointerId)
}
recorder.onpointercancel=()=>{swipe=null}
recorder.onpointerup=e=>{
 if(swipe?.id!==e.pointerId)return
 const distance=e.clientY-swipe.y
 if(distance>58&&distance>Math.abs(e.clientX-swipe.x)*1.4)collapseRecorder()
 swipe=null
}
let elapsedTimer,startedAt
function showMicPhase(label){
 const live=label.startsWith('Listening')
 const mode=live?'recording':label.startsWith('Opening')?'opening':'finishing'
 const stage=$('micState')
 stage.hidden=mode==='opening'
 $('recording').hidden=mode==='opening'
 $('composer').dataset.voice=mode
 $('inlineDictation').disabled=true
 if(mode==='opening'&&!inlineMode())startBloom()
 else if(!live)endBloom()
 if(live){
   $('mic').classList.add('recording')
   $('mic').setAttribute('aria-label','End dictation and send')
   $('mic').title='End dictation and send'
   $('mic').querySelector('use').setAttribute('href','/icons.svg#paper-plane-tilt')
 }
 const visible=live?'Recording':mode==='finishing'?'Finalizing…':'Waiting'
 recorder.dataset.phase=mode
 recordingTheme()
 $('recordPhase').textContent=visible
 $('endFull').hidden=!live||$('useSwitch').checked
 $('endSwitch').hidden=!live||!$('useSwitch').checked
 $('stopSwitch').disabled=!live
 $('stopSwitch').checked=live
 $('retryFull').hidden=true
 $('cancelFull').hidden=false
 syncRecorderPhoto()
 if(mode==='opening'){if(!inlineMode())expandRecorder(null,true);recordNotice();$('recordTime').textContent='0:00';recorder.style.setProperty('--level','0')}
 if($('listening').textContent!==visible)$('listening').textContent=visible
 $('inputLevel').hidden=!live||$('dictateMode').value!=='pc'
 $('endHint').textContent=mode==='recording'?'End & send':mode==='opening'?'':''
 $('elapsed').hidden=!live
 $('text').placeholder=live?'Speak now…':mode==='opening'?(inlineMode()?'Waiting for microphone…':'Message…'):''
 if(live&&!elapsedTimer){
   startedAt=Date.now()
   const tick=()=>{
     const secs=Math.floor((Date.now()-startedAt)/1000)
     $('elapsed').textContent=Math.floor(secs/60)+':'+String(secs%60).padStart(2,'0')+($('dictateMode').value==='pc'?' / 10:00':'')
     $('recordTime').textContent=$('elapsed').textContent.split(' ')[0]
     if(secs>=570&&$('dictateMode').value==='pc')$('listening').textContent='Finishing at 10:00'
   }
   tick()
   elapsedTimer=setInterval(tick,250)
 }else if(!live){clearInterval(elapsedTimer);elapsedTimer=null}
}
function releaseMic(sendingVoice=false){
 endBloom()
 $('inlineDictation').disabled=false
 if(!sendingVoice)clearInlineWave()
 if(!sendingVoice&&recorder.open)recorder.close()
 clearTimeout(uploadRetry);$('retryVoice').hidden=true
 closeLive()
 for(const b of bars)b.style.height='2px'
 clearInterval(elapsedTimer);elapsedTimer=null;delete $('composer').dataset.voice
 $('micState').hidden=true;$('text').placeholder='Message…'
 speech=null;dictating=false;finishing=false;clearTimeout(voiceTimeout);clearTimeout(finishTimer)
 voiceSend=false;voiceClipped=false;$('inputLevel').setAttribute('aria-valuenow','0')
 $('recordFile').value=''
 $('recording').hidden=true;$('mic').disabled=false;$('text').readOnly=false
 $('mic').setAttribute('aria-label','Dictate');$('mic').title='Dictate'
 $('mic').firstElementChild.firstElementChild.setAttribute('href','/icons.svg#microphone')
 $('mic').classList.remove('recording')
 fit()
}
function followTranscript(follow){
 const panel=$('recordWords')
 panel.classList.toggle('scrollable',panel.scrollHeight>panel.clientHeight)
 if(follow)panel.scrollTop=panel.scrollHeight
}
function updateText(s){
 const box=$('text')
 const text=[baseText.trimEnd(),s.trim()].filter(Boolean).join(' ')
 voiceClipped=text.length>20000
 const next=text.slice(0,20000)
 if(box.value===next)return
 box.value=next
 const panel=$('recordWords'),follow=panel.scrollHeight-panel.clientHeight-panel.scrollTop<36
 const top=panel.scrollTop
 panel.textContent=next
 if(recorder.open){
   followTranscript(follow)
   if(!follow)panel.scrollTop=top
 }
 fitText();box.scrollTop=box.scrollHeight
}
let audioRecord=null,uploadRunning=false,uploadRetry
const earlyVoiceDrafts=new Map(),settledVoiceRequests=new Set()
function voiceReceiptKey(id){return self?.code+'/'+id}
function rememberSettledVoice(id){if(!id||!self?.code)return;settledVoiceRequests.add(voiceReceiptKey(id));if(settledVoiceRequests.size>12)settledVoiceRequests.delete(settledVoiceRequests.values().next().value)}
function clearVoiceDraft(message,owner=keys,device=self?.code){if(keys===owner&&self?.code===device)void api('clear-draft',{request:message.reply,response:message.id}).catch(()=>{})}
async function receiveVoiceDraft(message,row){
 const owner=keys,device=self?.code
 if(!owner||!device||row?.from!=='pc'||row.device!==device)return
 if(voiceReply?.id!==message.reply){
   if(settledVoiceRequests.has(voiceReceiptKey(message.reply))){clearVoiceDraft(message);return}
   earlyVoiceDrafts.set(voiceReceiptKey(message.reply),row);if(earlyVoiceDrafts.size>8)earlyVoiceDrafts.delete(earlyVoiceDrafts.keys().next().value);return
 }
 clearTimeout(voiceTimeout)
 if(message.failed){
   if(audioRecord){audioRecord.failed=true;try{await put('voicePending',audioRecord);clearVoiceDraft(message,owner,device)}catch{toast('Recording recovery could not be saved.')}}
   holdVoice('Saved - try again');return
 }
 if(await resolveVoiceReply(voiceReply,row,message.body))clearVoiceDraft(message,owner,device)
}
function holdVoice(label,retry=true){
  const visible=retry?label:'Finalizing…'
  if($('listening').textContent!==visible)$('listening').textContent=visible
  $('recordPhase').textContent=visible;$('retryFull').hidden=!retry
  $('retryVoice').hidden=!retry
  $('mic').disabled=true
  $('elapsed').hidden=true
}
async function sendVoice(bytes,turn,take,warning){
 const packet=liveInput,owner=keys
 streamChunk(packet,null,true)
 // Let the native final arrive while the local encrypted recovery record is being prepared.
 const candidatePromise=waitVerifiedFinal(packet,bytes.byteLength)
 const envelopePromise=owner.seal({kind:'voice',body:'Dictation',session:packet?.id}).then(async envelope=>({envelope,photo:await owner.photoSeal(bytes,envelope.id,'voice')}))
 const originalPromise=take?capturePart(owner,take,'','pc'):Promise.resolve(null)
 const metaPromise=owner.seal({body:'Voice draft',voiceProfile:noteVoice,base:baseText,spokenRanges,clips:draftParts.map(p=>p.id),send:voiceSend&&!warning,to:who,quote:draftQuote(),photo:!!attached})
 const [{envelope,photo},original,meta]=await Promise.all([envelopePromise,originalPromise,metaPromise])
 if(!dictating||turn!==dictationId)throw Error('Cancelled')
 const record={envelope,photo,meta,original,kind:'voice',at:Date.now()}
 await put('voicePending',record)
 if(!dictating||turn!==dictationId)throw Error('Cancelled')
 // The complete authenticated live final supplies the transcript without uploading
 // the same 16 kHz recording again. Keep the original local record for recovery.
 if(packet&&!packet.missing){
   const candidate=await candidatePromise
   if(!dictating||turn!==dictationId)throw Error('Cancelled')
   const final=packet.missing?null:candidate
   if(final){
     record.result=final.row
     // Reuse the original raw capture in memory to encode its final transcript once.
     // Keep the durable recovery record until the replacement has been committed.
     if(take&&record.original){try{
       // Reuse the native capture already sealed and durably saved. The
       // transcript annotation is small and stays encrypted. Finalize exact
       // clip bytes in recordingOut only after the text is acknowledged.
       record.original=await annotatePart(owner,record.original,final.body)
       record.originalComplete=true;delete record.photo
     }catch{}}
     if(owner!==keys||turn!==dictationId||!dictating)throw Error('Cancelled')
     audioRecord=record;await put('voicePending',record);return final.body
   }
 }
 if(!dictating||turn!==dictationId)throw Error('Cancelled')
 if(packet){if(owner!==keys||turn!==dictationId||!dictating)throw Error('Cancelled');const envelope=await owner.seal({kind:'voice',body:'Dictation',session:packet.id,streamStats:phoneMicStats(packet,release)},record.envelope.id);if(owner!==keys||turn!==dictationId||!dictating)throw Error('Cancelled');record.envelope=envelope;await put('voicePending',record)}
 if(owner!==keys||turn!==dictationId||!dictating)throw Error('Cancelled')
 return waitForRecording(record,packet,bytes.byteLength)
}
async function resolveVoiceReply(listener,row,body){
 if(voiceReply!==listener)return false
 const owner=keys,device=self?.code
 voiceReply=null;clearTimeout(voiceTimeout);clearTimeout(uploadRetry)
 let saved=false
 if(audioRecord){audioRecord.result=row;try{await put('voicePending',audioRecord);if(keys===owner&&self?.code===device){rememberSettledVoice(listener.id);saved=true}}catch{toast('Recording recovery could not be saved. Your transcript is preserved.')}}
 listener.resolve(body);return saved
}
function waitForRecording(record,packet,byteLength){
 audioRecord=record
 const pendingReply=new Promise((resolve,reject)=>{voiceReply={id:record.envelope.id,resolve,reject}})
 const listener=voiceReply,owner=keys,turn=dictationId
 // A late, authenticated, complete final can still finish this take even
 // after the durable fallback began. Exactly one result wins.
 if(packet&&!packet.missing)void packet.finalPromise.then(final=>{
   if(audioRecord===record&&voiceReply===listener&&keys===owner&&dictationId===turn&&liveInput===packet&&!packet.missing&&final?.bytes===byteLength)void resolveVoiceReply(listener,final.row,final.body)
 },()=>{})
 const receiptKey=voiceReceiptKey(listener.id),early=earlyVoiceDrafts.get(receiptKey)
 if(early){
   earlyVoiceDrafts.delete(receiptKey);void (async()=>{
     try{const message=await owner.open(early);if(keys===owner&&dictationId===turn&&voiceReply===listener&&message.kind==='draft'&&message.reply===listener.id&&early.from==='pc'&&early.device===self?.code){await receiveVoiceDraft(message,early);return}}catch{}
     if(keys===owner&&dictationId===turn&&voiceReply===listener&&audioRecord===record)void sendRecording()
   })()
 }else void sendRecording()
 return pendingReply
}
async function sendRecording(){
 const a=audioRecord
 if(!a||!voiceReply||uploadRunning||a.result)return
 clearTimeout(uploadRetry)
 if(!navigator.onLine&&navigator.onLine!==undefined){holdVoice('Saved · offline');return}
 uploadRunning=true
 try{
   if(a.failed){
     const raw=await keys.photoOpen(a.photo,a.envelope.id,'phone','voice')
     const env=await keys.seal({kind:'voice',body:'Dictation'})
     const encrypted=await keys.photoSeal(raw,env.id,'voice')
     if(a!==audioRecord||!voiceReply)return
     Object.assign(a,{envelope:env,photo:encrypted,failed:false,uploaded:false,sent:false})
     voiceReply.id=env.id
     await put('voicePending',a)
   }
   holdVoice(a.sent?'Waiting for PC…':'Sending audio…',false)
   if(!a.uploaded){
     await upload(self,a)
     if(a!==audioRecord||!voiceReply)return
     a.uploaded=true;await put('voicePending',a)
   }
   if(!a.sent)await api('send',a.envelope,AbortSignal.timeout(18000))
   if(a!==audioRecord||!voiceReply||a.result||a.failed)return
   a.sent=true;await put('voicePending',a)
   if(a!==audioRecord||!voiceReply)return
   holdVoice('Transcribing…',false)
   controller?.abort();idle(10)
   clearTimeout(voiceTimeout)
   voiceTimeout=setTimeout(()=>{if(a===audioRecord&&voiceReply){a.failed=true;holdVoice('Saved · PC timed out')}},680000)
 }catch{
   if(a===audioRecord&&voiceReply){
     holdVoice('Audio saved · retrying')
     uploadRetry=setTimeout(()=>{if(!document.hidden)void sendRecording()},4500)
   }
 }finally{uploadRunning=false}
}
$('retryVoice').onclick=()=>sendRecording()
window.addEventListener('online',()=>{if(audioRecord&&voiceReply)void sendRecording()})
window.addEventListener('pageshow',()=>{if(audioRecord&&voiceReply&&!audioRecord.sent)void sendRecording()})
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&audioRecord&&voiceReply&&!audioRecord.sent&&!audioRecord.failed)void sendRecording()})
async function keepAndSettle(last,error,turn){
 if(turn!==dictationId)return
 const browser=parallelMic,owner=keys
 parallelMic=null
 try{
   if(!error&&last?.trim()&&(audioRecord||browser)){
     const full=audioRecord?.original
     const complete=!!(full&&audioRecord.originalComplete)
     const raw=complete?null:full?readRecording(await owner.photoOpen(full.box,full.id,'phone','dictation')):audioRecord?await owner.photoOpen(audioRecord.photo,audioRecord.envelope.id,'phone','voice'):await browser.finish()
     if(owner!==keys||turn!==dictationId)return
     if(complete||raw){
       const captured=complete?full:await capturePart(owner,raw,last,browser?'browser':'pc')
       if(owner!==keys||turn!==dictationId)return
       draftParts.push(captured)
       await put('draftRecordings',draftParts)
     }else toast('No audio was available for this dictation.')
   }else browser?.cancel()
 }catch{toast('Recording unavailable. The transcript is preserved.')}
 if(voiceSend&&last?.trim()&&!error&&!browser&&!audioRecord&&navigator.mediaDevices?.getUserMedia)toast('No audio was available for this dictation.')
 settleVoice(last,error,turn)
}
async function commitVoiceDraft(turn,owner,body,routeAtStop,onQueued){
 const until=Date.now()+3500,version=draftVersion,replyAtStop=quote?.id,voiceAtStop=noteVoice,photosAtStop=attached,refsAtStop=JSON.stringify(tableAttachments)
 const current=()=>turn===dictationId&&keys===owner&&linked&&$('text').value===body&&who===routeAtStop&&draftVersion===version&&quote?.id===replyAtStop&&noteVoice===voiceAtStop&&attached===photosAtStop&&JSON.stringify(tableAttachments)===refsAtStop
 while((busy||choosing)&&Date.now()<until){
   if(!current())return false
   await new Promise(resolve=>setTimeout(resolve,80))
 }
 if(busy||choosing||!current())return false
 return await submitMessage(true,onQueued)
}
function settleVoice(last,error,turn){
 if(turn!==dictationId)return
 const spoken=!!last?.trim()
 if(spoken){
   updateText(last)
   const start=baseText.trimEnd().length
   draftText=$('text').value
   if(draftText.slice(start).trim())spokenRanges.push([start?start+1:0,draftText.length])
 }
 else{$('text').value=baseText;voiceClipped=false}
 const commit=voiceSend&&spoken&&!error&&!voiceClipped
 if(error)toast(error)
 if(!spoken&&!error)toast('No words detected.')
 if(voiceClipped)toast('Long recording. Check the end before sending.')
 if(commit){
   const owner=keys,body=$('text').value,routeAtStop=who
   const preserve=queued=>{if(!queued&&turn===dictationId&&keys===owner){toast('Dictation saved as draft. Tap Send to retry.');saveDraft()}}
   // Leave the selectable transcript intact until durable outbox commit.
   if(!recorder.open){
     $('cancelMic').disabled=true
     const resetInline=()=>{
       if(turn!==dictationId||!voiceSend)return
       $('cancelMic').disabled=false
       releaseMic()
     }
     void commitVoiceDraft(turn,owner,body,routeAtStop,resetInline).then(queued=>{resetInline();preserve(queued)},()=>{resetInline();preserve(false)})
     return
   }
   releaseMic(true)
   recorder.dataset.phase='sending'
   $('composer').dataset.voice='sending'
   $('recordPhase').textContent='Finalizing…';$('cancelFull').hidden=true
   const reset=()=>{
     if(turn!==dictationId||$('composer').dataset.voice!=='sending')return
     clearInlineWave()
     delete $('composer').dataset.voice
     if(recorder.open)recorder.close()
   }
   void Promise.all([commitVoiceDraft(turn,owner,body,routeAtStop),new Promise(resolve=>setTimeout(resolve,250))]).then(([queued])=>{reset();preserve(queued)},()=>{reset();preserve(false)})
 }
 else{
   releaseMic()
   if(audioRecord){audioRecord=null;void put('voicePending',null)}
   saveDraft()
 }
}
async function restoreRecording(){
 const a=await get('voicePending')
 if(!a)return
 const meta=await keys.open(a.meta)
 const turn=++dictationId
 markVoice(meta.voiceProfile)
 baseText=meta.base||'';$('text').value=baseText
 restoreSpoken(meta,baseText)
 if(meta.clips)draftParts=(await get('draftRecordings')||[]).filter(p=>meta.clips.includes(p.id))
 route(restoreCardRecipient(meta)??meta.to,false)
 if(meta.quote){quote=meta.quote;$('replyBody').textContent=names[quote.author]+' · '+quote.body;$('quote').hidden=false}
 dictating=finishing=true;voiceSend=meta.send&&!meta.photo
 $('recording').hidden=false;$('text').readOnly=true
 showMicPhase('Restoring audio…');fit()
 if(meta.photo)toast('Reattach your photo before sending the transcript.')
 if(a.result){audioRecord=a;await keepAndSettle((await keys.open(a.result)).body,'',turn);return}
 void waitForRecording(a).then(last=>keepAndSettle(last,'',turn)).catch(()=>{})
}
$('dictateMode').onchange=()=>put('dictateMode',$('dictateMode').value)
// Paint immediately without changing the hit target or starting capture before activation.
let micPress,pressReleaseTimer,ignoreMicClick=false
// Keep the gold surface moving while getUserMedia occupies the UI thread.
// The main canvas stays available for browsers without a worker frame clock.
let painter,workerCanvas,drawId=0
function warmBloom(){
 if(!window.Worker||!window.OffscreenCanvas||!$('micBloom').transferControlToOffscreen)return
 try{
   const node=el('canvas')
   node.id='workerBloom';node.setAttribute('aria-hidden','true')
   const worker=new Worker('/bloom.mjs',{type:'module'})
   worker.onerror=()=>{
     if(painter===worker){painter=null;bloom?.fallback?.()}
     worker.terminate();node.remove()
   }
   worker.onmessage=({data})=>{
     if(data.ready){$('micBloom').after(node);workerCanvas=node;painter=worker}
     else if(data.unsupported)worker.terminate()
     else if(bloom?.id===data.id)bloom.workerStats=data
   }
   const canvas=node.transferControlToOffscreen()
   worker.postMessage({canvas},[canvas])
 }catch{}
}
warmBloom()
// Allocate the recording canvas before the first audio callback so it can
// immediately inherit the button's perimeter on the handoff frame.
function warmRecordSurface(){
 if(bloom||recorder.open||!window.CanvasRenderingContext2D)return
 const surface=$('recordBloom'),ratio=Math.min(1.5,window.devicePixelRatio||1)
 surface.width=Math.ceil(window.innerWidth*ratio)
 surface.height=Math.ceil(window.innerHeight*ratio)
 surface.getContext('2d')?.clearRect(0,0,surface.width,surface.height)
}
if(window.requestIdleCallback)window.requestIdleCallback(warmRecordSurface,{timeout:1500})
else window.setTimeout(warmRecordSurface,500)
let bloom
function startBloom(control){
 if(bloom)return
 const bar=$('composer').querySelector('.bar').getBoundingClientRect()
 const target=(control||($('useSwitch').checked?$('switchMic'):$('mic'))).getBoundingClientRect()
 const x=target.width?target.left+target.width/2:bar.right-32
 const y=target.height?target.top+target.height/2:bar.bottom-32
 const spec={bar:{width:bar.width,height:bar.height,left:bar.left,top:bar.top},x,y,w:window.innerWidth,h:window.innerHeight,ratio:Math.min(1.5,window.devicePixelRatio||1)}
 const shape=geometry(spec),blob=$('micBloom')
 const flight=bloom={elapsed:0,ready:null,id:++drawId}
 const began=window.performance.now()
 // Display the final layout without intercepting the pointer. A valid click
 // promotes this same dialog to modal. Drag cancellation never starts audio.
 recorder.dataset.phase='opening'
 recorder.toggleAttribute('data-staging',true)
 recorder.inert=true
 $('recordWords').textContent='Waiting for microphone…'
 $('recordPhase').textContent='Waiting'
 $('recordTime').textContent='0:00'
 $('endFull').hidden=$('endSwitch').hidden=$('retryFull').hidden=true
 $('cancelFull').hidden=false
 recordNotice()
 syncRecorderPhoto()
 if(recorder.animate){
   const frames=shape.mask()
   flight.mask=recorder.animate(frames,{duration:400,easing:'linear',fill:'backwards'})
   recorder.toggleAttribute('data-masking',true)
   flight.mask.onfinish=()=>{if(bloom===flight)recorder.removeAttribute('data-masking')}
   flight.mask.currentTime=window.performance.now()-began
 }
 let previous=began,ctx,full
 flight.expand=()=>{
   if(flight.worker||flight.covered){
     flight.worker?.postMessage({stop:true})
     flight.ready=flight.elapsed=window.performance.now()-began
     previous=window.performance.now()
     flight.frame=window.requestAnimationFrame(grow)
   }
   if(!window.CanvasRenderingContext2D)return
   full=shape.setup($('recordBloom'),true)
   shape.draw(full,flight.elapsed,flight.ready)
   recorder.toggleAttribute('data-growing',true)
 }
 const stats=()=>({count:0,total:0,late:0,worst:0})
 const wait=stats(),expand=stats()
 let start=null
 function grow(now){
   if(start!==null&&now>previous){
     const ms=now-previous,s=flight.ready===null?wait:expand
     s.count++;s.total+=ms;s.worst=Math.max(s.worst,ms)
     if(ms>22)s.late++
   }else if(now>previous)start=now
   const dt=Math.max(0,Math.min(32,now-previous))
   previous=Math.max(previous,now)
   const t=flight.elapsed+=dt
   const q=shape.draw(flight.ready===null?ctx:full,t,flight.ready)
   // Like the worker, park the fallback after the entire viewport is white.
   // A late audio callback resumes the color change from this resting surface.
   if(flight.ready===null&&q>=.997){flight.covered=true;return}
   if(q>.996&&flight.ready!==null){
     endBloom()
     // Aggregate frame intervals only, encrypted to the paired PC. No audio or text.
     if(keys&&linked&&!document.hidden){
       const report=s=>[s.count,Math.round(s.total),s.late,Math.round(s.worst)]
       void keys.seal({kind:'micFrames',body:'Dictate',release,worker:!!flight.workerStats,wait:report(flight.workerStats||wait),expand:report(expand)})
         .then(box=>api('live',box,AbortSignal.timeout(4000))).catch(()=>{})
     }
     return
   }
   flight.frame=window.requestAnimationFrame(grow)
 }
 flight.fallback=()=>{
   if(flight.ready!==null)return
   flight.worker=null
   $('composer').removeAttribute('data-offscreen')
   blob.style.height=shape.height+'px'
   if(window.CanvasRenderingContext2D)ctx=shape.setup(blob)
   grow(previous)
 }
 if(painter){
   workerCanvas.style.height=shape.height+'px'
   flight.worker=painter
   $('composer').toggleAttribute('data-offscreen',true)
   painter.postMessage({id:flight.id,spec,start:performance.timeOrigin+began})
 }else flight.fallback()
}
function endBloom(){
 if(!bloom)return
 bloom.mask?.cancel()
 recorder.removeAttribute('data-masking')
 recorder.removeAttribute('data-staging')
 recorder.inert=false
 if(bloom.worker&&bloom.ready===null)bloom.worker.postMessage({stop:true})
 if(bloom.frame!==undefined)window.cancelAnimationFrame(bloom.frame)
 bloom=undefined
 $('composer').removeAttribute('data-offscreen')
 recorder.removeAttribute('data-growing')
}
function showMicPress(id,control,event){
 if(!linked||busy||choosing||dictating||finishing||stopInlineWave||$('mic').disabled||attached&&who==='local')return
 ignoreMicClick=false
 micPress={id,control,x:event.clientX,y:event.clientY}
 if(!inlineMode()){
   $('composer').toggleAttribute('data-mic-press',true)
   startBloom(control)
 }
}
function clearMicPress(cancel=false){
 if(cancel&&micPress)ignoreMicClick=true
 micPress=undefined
 $('composer').removeAttribute('data-mic-press')
 if(bloom?.ready===null&&$('composer').dataset.voice!=='opening')endBloom()
}
function finishPress(){
 micPress=undefined
 // Keep the same animation running across pointerup, native click and change.
 clearTimeout(pressReleaseTimer)
 pressReleaseTimer=setTimeout(()=>{if(!micPress)clearMicPress()},360)
}
for(const control of [$('mic'),$('switchMic')]){
 control.addEventListener('pointerdown',e=>{
   if(e.isPrimary&&e.button===0)showMicPress(e.pointerId,control,e)
 },{passive:true})
 control.addEventListener('keydown',e=>{
   if(!e.repeat&&(e.key===' '||e.key==='Enter'))showMicPress('key',control,e)
 })
 control.addEventListener('keyup',()=>{if(micPress?.id==='key')finishPress()})
 control.addEventListener('focusout',()=>{if(micPress?.id==='key')clearMicPress(true)})
 // A captured touch or native switch can still synthesize a click after a drag.
 control.addEventListener('click',e=>{
   if(ignoreMicClick&&!dictating){e.preventDefault();e.stopImmediatePropagation()}
 },true)
}
for(const type of ['pointermove','pointerup','pointercancel'])window.addEventListener(type,e=>{
 if(!micPress||e.pointerId!==micPress.id)return
 const {control,x,y}=micPress,box=control.getBoundingClientRect()
 const outside=e.clientX<box.left||e.clientX>=box.right||e.clientY<box.top||e.clientY>=box.bottom
 if(type==='pointercancel'||outside||Math.hypot(e.clientX-x,e.clientY-y)>12)clearMicPress(true)
 else if(type==='pointerup')finishPress()
},true)
window.addEventListener('blur',()=>clearMicPress(true))
document.addEventListener('visibilitychange',()=>{if(document.hidden)clearMicPress(true)})
function toggleDictation(){
 if(speech){
   if($('composer').dataset.voice==='opening'){$('cancelMic').click();return}
   if(choosing||voiceSend||$('composer').dataset.voice!=='recording')return
   const compact=!recorder.open
   const button=compact?($('useSwitch').checked?'switchMic':'mic'):($('useSwitch').checked?'endSwitch':'endFull')
   const origin=$(button).getBoundingClientRect()
   if(compact){
     composerBar.style.minHeight=composerBar.getBoundingClientRect().height+'px'
   }
   voiceSend=true
   $('mic').disabled=true;finishing=true;showMicPhase('Finishing…');fit()
   const surface=$(compact?'inlineWave':'sendWave')
   if(!compact)stopWave?.()
   surface.hidden=false
   try{
     const turn=dictationId
     const stop=ripple(surface,origin,compact?()=>foldInline(turn):undefined)
     if(compact)stopInlineWave=stop
     else stopWave=stop
   }catch{surface.hidden=true;if(compact)foldInline(dictationId)}
   const current=speech
   if(speech===current&&voiceSend)current.stop()
   return
 }
 if(!linked||busy||choosing||stopInlineWave)return
 if((attached&&!photoRoute()||noteVoice&&!desktopRoute())){$('route').click();return}
 baseText=$('text').value
 $('text').blur();$('text').readOnly=true
 const turn=++dictationId
 voiceSend=false;dictating=true
 $('mic').setAttribute('aria-label','Cancel microphone startup')
 $('micSwitch').setAttribute('aria-label','Cancel microphone startup')
 const live=$('dictateMode').value==='pc'?openLive(turn):null
 const callbacks={publish:updateText,language:navigator.language||'en-US',upload:(bytes,take,warning)=>sendVoice(bytes,turn,take,warning),
   level(value){if(turn===dictationId)paintLevel(value)},
   chunk(bytes,tail){if(live&&liveInput===live)streamChunk(live,bytes,false,tail)},
   phase(label){
    if(turn!==dictationId||!dictating)return
    const opening=$('composer').dataset.voice==='opening'
    const origin=opening&&label.startsWith('Listening')&&bloom
    finishing=label.startsWith('Finishing')||label.startsWith('Transcribing')
    showMicPhase(label)
    $('mic').disabled=voiceSend||finishing
    fit()
    if(origin&&!voiceSend)expandRecorder(origin)
   },
   finished(last,error){void keepAndSettle(last,error,turn)}}
 try{
   const byBrowser=$('dictateMode').value==='browser'&&Recognizer
   if(byBrowser&&navigator.mediaDevices?.getUserMedia&&window.AudioContext)parallelMic=parallelCapture()
   speech=byBrowser?browserSpeech(Recognizer,callbacks):pcSpeech(callbacks)
   speech.start()
 }catch{releaseMic();toast('Could not start dictation. Try another method in Settings.')}
 finally{clearMicPress()}
}
$('mic').onclick=toggleDictation
$('micSwitch').onchange=()=>{
 if($('micSwitch').checked!==dictating&&(dictating||!ignoreMicClick&&!micPress))toggleDictation()
 $('micSwitch').checked=dictating&&!voiceSend
}
$('stopSwitch').onchange=()=>{if(dictating&&!$('stopSwitch').checked)toggleDictation()}

$('cancelMic').onclick=()=>{
 ++dictationId
 parallelMic?.cancel();parallelMic=null
 audioRecord=null;void put('voicePending',null)
 speech?.cancel();if(voiceReply){voiceReply.reject(Error('Cancelled'));voiceReply=null}
 $('text').value=baseText;releaseMic()
}
let checking=false
async function checkVersion(force=false){
 if(checking||document.hidden)return
 checking=true
 try{
   const r=await fetch('/release.json?check='+Date.now(),{cache:'no-store',credentials:'omit'})
   if(!r.ok)throw Error()
   const latest=(await r.json()).version
   $('update').hidden=!latest||latest===release
   if(!$('update').hidden&&!linked&&!document.querySelector('dialog[open]')&&latest.localeCompare(release,'en',{numeric:true})>0){
     if(sessionStorage.getItem('triedUpdate')!==latest){sessionStorage.setItem('triedUpdate',latest);location.reload()}
   }
   if(force)$('checkVersion').textContent=$('update').hidden?'Up to date · '+release:'Reload available'
   if(!$('update').hidden)(await reg)?.update().catch(()=>{})
 }catch{if(force)$('checkVersion').textContent='Could not check. Try again.'}
 finally{checking=false}
}
$('checkVersion').onclick=async()=>{await checkVersion(true);if(!$('update').hidden)$('preferences').close()}
$('reload').onclick=async()=>{
 if(dictating||attached||busy||choosing){toast('Finish your recording or photo first.');return}
 if($('text').value||quote||noteVoice||tableAttachments.length)await put('reloadDraft',await keys.seal({body:'draft',voiceProfile:noteVoice,draft:$('text').value,tableRefs:tableAttachments,spokenRanges,clips:draftParts.map(p=>p.id),to:who,quote:draftQuote()}))
 location.reload()
}
document.addEventListener('visibilitychange',()=>{if(document.hidden)speech?.stop();else void checkVersion()})
window.addEventListener('pageshow',()=>checkVersion())
setInterval(()=>checkVersion(),90000)

// Each destination has one mounted view. Closing an actual child dialog and
// switching tabs are different operations. Parking a root never runs close().
function installWorkspaceTabs(){
 const nav=$('tabs'),thread=$('thread')
 const ids=['all','attention','tasksTab','openAgents','ratings','outputs','settings']
 const roots={openAgents:$('agents'),ratings:$('scores'),outputs:$('outputGallery'),settings:$('preferences')}
 const enter=Object.fromEntries(ids.map(id=>[id,$(id).onclick]))
 const mounted=new Set(['all']),positions=new Map(),positionKey='th-panel-scroll-v1'
 let current='all',activeFeed='all',pendingPosition=null,tryingPosition=false,positionFrame=0,hydratedPositions=false
 function readPositions(){if(hydratedPositions)return;hydratedPositions=true;try{for(const [id,value] of Object.entries(JSON.parse(localStorage.getItem(positionKey)||'{}')))if(ids.includes(id)&&value!==null&&(typeof value==='number'&&Number.isFinite(value)||typeof value==='object'&&Number.isFinite(value.scroll)))positions.set(id,value)}catch{}}
 function writePositions(){try{localStorage.setItem(positionKey,JSON.stringify(Object.fromEntries(positions)))}catch{}}
 const isFeed=id=>id==='all'||id==='attention'
 const feedState=new Map()
 const scroller=id=>{
   if(isFeed(id))return $('conversation')
   if(id==='tasksTab'){
     const body=$('workBody')
     if(!body.classList.contains('cards'))return body
     return [...body.querySelectorAll('.workLane')].sort((a,b)=>Math.abs(a.getBoundingClientRect().left)-Math.abs(b.getBoundingClientRect().left))[0]||body
   }
   if(id==='openAgents')return document.querySelector('#agents.agentActivityMode .agentPublicLog')||$('agentList')
   if(id==='ratings')return $('scoreBody')
   if(id==='outputs')return $('outputGrid')
   return roots[id]
 }
 function measure(){
   const page=roots[current]
   if(!page)return
   const foot=nav.getBoundingClientRect(),bounds=thread.getBoundingClientRect()
   if(foot.height&&bounds.width){
     page.style.setProperty('--page-bottom',Math.round(foot.top)+'px')
     page.style.setProperty('--page-width',Math.round(bounds.width)+'px')
   }
 }
 function paint(){
   for(const id of ids)$(id).setAttribute('aria-pressed',String(id===current))
   thread.dataset.activeTab=current
   thread.toggleAttribute('data-page',!!roots[current])
   measure()
 }
 function remember(id,explicit=false){
   if(!linked||initialLoad||!hydratedPositions||!explicit&&pendingPosition?.id===id)return
   const node=scroller(id)
   if(!node||!node.clientHeight)return
   if(isFeed(id)){
     const {pane,...point}=reading?.pane===node&&reading.end&&Date.now()>scrollIntent&&!returnTo?{pane:node,scroll:node.scrollTop,end:true}:readingPosition(node)
     positions.set(id,{...point,visibleCount})
   }else positions.set(id,node.scrollTop)
   writePositions()
 }
 function saveCurrent(explicit=false){if(explicit)pendingPosition=null;remember(current,explicit)}
 function schedulePosition(){if(!pendingPosition||positionFrame)return;positionFrame=requestAnimationFrame(()=>{positionFrame=0;restorePending()})}
 function restorePending(){
   if(tryingPosition||!pendingPosition||!linked||initialLoad)return false
   const {id,pos}=pendingPosition;if(id!==current)return false
   const node=scroller(id);if(!node?.clientHeight)return false
   tryingPosition=true
   try{
     if(isFeed(id)){
       if(pos.end){pendingPosition=null;reading=null;scrollEnd();remember(id,true);return true}
       if(pos.id&&!node.querySelector('article[id="'+CSS.escape(pos.id)+'"]')){
         const at=pictures.merge(history).findIndex(m=>(m.localPicture?'image-':'m-')+m.id===pos.id)
         if(!filter&&at>=0){visibleCount=Math.max(visibleCount,history.length-at+pending.length+32,pos.visibleCount||0);draw()}
         if(!node.contains($(pos.id))&&!filter&&olderBefore){queueEarlier(0);return false}
       }
       pendingPosition=null;reading=null;restoreReading(node,pos);remember(id,true);return true
     }
     if(node.scrollHeight-node.clientHeight+1<pos)return false
     pendingPosition=null;node.scrollTop=pos;remember(id,true);return true
   }finally{tryingPosition=false}
 }
 function restore(id){
   readPositions();const pos=positions.get(id);pendingPosition=pos===undefined?null:{id,pos}
   if(pendingPosition){restorePending();schedulePosition()}
 }
 function restoreInitial(){readPositions();if(isFeed(current)&&!positions.has(current)){scrollEnd();remember(current,true)}else restore(current)}
 const userScrollIntent=e=>{const node=scroller(current);if(pendingPosition&&node&&(e.target===node||e.target instanceof Node&&node.contains(e.target))){pendingPosition=null;remember(current,true)}}
 document.addEventListener('scroll',e=>{if(e.target===scroller(current))saveCurrent()},true)
 for(const kind of ['pointerdown','wheel','touchstart','keydown'])document.addEventListener(kind,userScrollIntent,{capture:true,passive:true})
 window.addEventListener('pagehide',()=>saveCurrent())
 document.addEventListener('visibilitychange',()=>{if(document.hidden)saveCurrent();else schedulePosition()})
 new MutationObserver(schedulePosition).observe(thread,{subtree:true,childList:true})
 new ResizeObserver(schedulePosition).observe(thread)
 function showFeed(id,refresh){
   // Jump to latest can retire the old scrolling element to stop iOS momentum.
   const feed=$('conversation')
   // Deep links and action buttons enter through the same path as a tab tap.
   // Always reconcile the visible pane, even when the feed was already warm.
   if(workspace.visible())workspace.park()
   if(reference.visible())reference.close()
   $('workspace').hidden=true
   thread.removeAttribute('data-board')
   filter=id==='attention'
   if(activeFeed!==id){
     // Move the existing rows as a unit so expanded details and player
     // controls survive. Only a changed history needs a new draw.
     const rows=document.createDocumentFragment()
     while(feed.firstChild)rows.append(feed.firstChild)
     feedState.set(activeFeed,{rows,stamp:feedStamp,expanded:visibleCount})
     const saved=feedState.get(id)
     activeFeed=id;reading=null
     if(saved){
       feed.append(saved.rows);visibleCount=saved.expanded
       feedState.delete(id)
       if(saved.stamp!==signature()||filter||!feed.childElementCount)draw()
       else{
         rowSizes?.disconnect()
         if(rowSizes)for(const row of feed.querySelectorAll('article[id]'))rowSizes.observe(row)
         if(filter)computerApprovals.render(feed)
       }
     }else{draw(true);if(filter)feed.scrollTop=0}
   }
   if(refresh){
     controller?.abort();idle(0);draw(true)
     if(id==='attention')feed.scrollTop=0
   }
   sizeDock()
 }
 const signature=()=>[history.length,history.at(-1)?.id,pending.length,dismissedQuestions.size,chatActionCount].join('|')
 let feedStamp=signature()
 function leave(){
   remember(current);pendingPosition=null
   if(roots[current])roots[current].open=false
   if(current==='tasksTab')workspace.park()
   if(thread.contains(document.activeElement))document.activeElement.blur()
 }
 function present(id){
   if(current!==id){leave();current=id}
   const sheet=roots[id]
   if(!sheet.open)sheet.open=true
   mounted.add(id);paint()
 }
 function visit(id,refresh=false){
   if(!linked||!ids.includes(id)||$(id).hidden)return
   if(dictating&&id!==current){toast('Finish dictating first.');return}
   // A send also visits Chat while it is open. Its live position takes
   // precedence over the snapshot from the last time we left this tab.
   const switching=id!==current,returning=switching&&mounted.has(id)&&!refresh
   if(id!==current){leave();current=id}
   else if(!refresh&&!isFeed(id))return
   paint()
   if(isFeed(id))showFeed(id,refresh)
   else if(id==='tasksTab'){
     if(refresh)workspace.close()
     enter[id]()
   }else if(!returning){
     if(refresh&&id==='outputs')outputs.reset()
     enter[id]()
   }else{
     present(id)
     if(id==='settings')enter.settings()
     if(id==='openAgents')agents.resumePage()
     if(id==='outputs')outputs.refresh()
   }
   mounted.add(id)
   if(refresh){pendingPosition=null;positions.delete(id);writePositions()}
   if(switching&&!refresh)restore(id)
   paint()
 }
 function choose(id){
   if(current!==id){visit(id);return}
   const node=scroller(id)
   if(!node)return
   const home=id==='all'?Math.max(0,node.scrollHeight-node.clientHeight):0
   if(Math.abs(node.scrollTop-home)>2){
     node.scrollTo({top:home,behavior:'smooth'})
     return
   }
   visit(id,true)
 }
 for(const [id,sheet] of Object.entries(roots)){
   sheet.classList.add('workspacePage')
   sheet.openPage=()=>present(id)
   sheet.addEventListener('close',()=>{
     if(!sheet.open&&current===id){mounted.delete(id);visit('all')}
   })
 }
 for(const id of ids)$(id).onclick=()=>choose(id)
 window.addEventListener('hashchange',()=>{
   if(location.hash==='#cards')visit('attention')
   if(location.hash.startsWith('#task/'))visit('tasksTab')
 })
 const observer=new ResizeObserver(measure)
 observer.observe(nav);observer.observe(thread)
 window.visualViewport?.addEventListener('resize',measure)
 window.addEventListener('resize',measure)
 paint()
 return {paint,visit,saveCurrent,restoreInitial,restorePending,mark(){feedStamp=signature();schedulePosition()},reset(){
   feedState.clear();positions.clear();pendingPosition=null;hydratedPositions=false;try{localStorage.removeItem(positionKey)}catch{};mounted.clear()
   for(const sheet of Object.values(roots))sheet.open=false
   current=activeFeed='all';filter=false;mounted.add('all');paint()
 }}
}
navigation=installWorkspaceTabs()






