/* Station public observable cognition status. Never display private model traces. */
const house=document.getElementById('station-housebot-view'),room=document.getElementById('hb-room-scene'),art=document.getElementById('art-frame')
const key='th.station.housebot.public-activity.v2',ns='http://www.w3.org/2000/svg'
const regular='M160,40A88.09,88.09,0,0,0,81.29,88.67,64,64,0,1,0,72,216h88a88,88,0,0,0,0-176Zm0,160H72a48,48,0,0,1,0-96c1.1,0,2.2,0,3.29.11A88,88,0,0,0,72,128a8,8,0,0,0,16,0,72,72,0,1,1,72,72Z'
const filled='M160.06,40A88.1,88.1,0,0,0,81.29,88.67h0A87.48,87.48,0,0,0,72,127.73,8.18,8.18,0,0,1,64.57,136,8,8,0,0,1,56,128a103.66,103.66,0,0,1,5.34-32.92,4,4,0,0,0-4.75-5.18A64.09,64.09,0,0,0,8,152c0,35.19,29.75,64,65,64H160a88.09,88.09,0,0,0,87.93-91.48C246.11,77.54,207.07,40,160.06,40Z'
function icon(path,cls){const s=document.createElementNS(ns,'svg');s.setAttribute('viewBox','0 0 256 256');s.setAttribute('width','18');s.setAttribute('height','18');s.style.width='18px';s.style.height='18px';s.setAttribute('fill','currentColor');s.setAttribute('aria-hidden','true');s.classList.add(cls);const p=document.createElementNS(ns,'path');p.setAttribute('d',path);s.append(p);return s}
function el(tag,cls,text){const e=document.createElement(tag);e.className=cls;if(text!=null)e.textContent=text;return e}
// Merge only proven per-call identities in one selected public run. A terminal
// receipt updates the initial row, preserving its actual arguments and order.
export function reduceStationCallRows(previous,rows,run){
 const next=new Map(previous);
 const validId=x=>typeof x==='string'&&/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(x);
 const plain=(x,key)=>{const row={run,at:x.at,orderAt:x.at,kind:x.kind,text:x.text};next.set(key,row);};
 for(const x of rows){
  const eventKey=run+':event:'+x.id;
  if(x.kind!=='tool'||!validId(x.callId)||!(/^[a-z][a-z0-9_]{0,63}$/.test(x.toolName||''))||!['running','complete','failed'].includes(x.toolState)){plain(x,eventKey);continue}
  const key=run+':call:'+x.callId,prior=next.get(key),running=x.toolState==='running';
  // Missing IDs or conflicting actual names/start IDs/terminal outcomes are not
  // evidence of a shared call. Keep those individual events instead.
  if(prior&&(prior.toolName!==x.toolName||running&&prior.startEventId&&prior.startEventId!==x.id||!running&&prior.terminalEventId&&(prior.terminalEventId!==x.id||prior.toolState!==x.toolState))){plain(x,eventKey);continue}
  let preview=prior?.argumentPreview??null;
  if(running&&preview===null&&typeof x.argumentPreview==='string'&&x.argumentPreview.length<=160&&!/[\r\n]/.test(x.argumentPreview))try{const v=JSON.parse(x.argumentPreview);if(v&&typeof v==='object'&&!Array.isArray(v))preview=x.argumentPreview}catch{}
  const toolState=prior?.terminalEventId?prior.toolState:x.toolState;
  const orderAt=running?Math.min(prior?.orderAt??x.at,x.at):prior?.orderAt??x.at;
  const text=(toolState==='running'?'Running ':toolState==='failed'?'Failed ':'')+x.toolName+'('+(preview??'\u2026')+')';
  next.set(key,{run,kind:'tool',at:Math.max(prior?.at??x.at,x.at),orderAt,text,toolName:x.toolName,toolState,argumentPreview:preview,startEventId:running?x.id:prior?.startEventId,terminalEventId:running?prior?.terminalEventId:x.id});
 }
 // Stable sort by the actual initial event timestamp; ties retain native order.
 return new Map([...next].sort((a,b)=>(a[1].orderAt??a[1].at)-(b[1].orderAt??b[1].at)));
}
export function createCloudDisplay({house,room,art=null,request=fetch,storage=localStorage}){
 const consoleEl=el('section','hb-cloud-console');consoleEl.hidden=true;consoleEl.setAttribute('aria-label','Housebot public activity');const lines=el('div','hb-cloud-lines');lines.setAttribute('role','log');const writeHead=el('div','hb-cloud-writehead');writeHead.hidden=true;writeHead.setAttribute('aria-hidden','true');lines.append(writeHead);consoleEl.append(lines);room.append(consoleEl)
 let selected=true,timer=null,controller=null;
 let events=new Map();const slots=new Map(),seen=new Set(),maxAge=900000;let cursor=0,geometry=null;
 const activeHost=()=>document.documentElement.dataset.crtSuspended==='true'?null:!house.hidden?room:art&&!document.querySelector('.body-grid')?.hidden?art:null;
 const onscreen=()=>selected&&!!activeHost()&&!document.hidden;
 function erase(id){slots.get(id)?.node.remove();slots.delete(id)}
 function expire(now){for(const [id,row] of events)if(now-row.at>=maxAge){events.delete(id);seen.delete(id);erase(id)}}
 function refreshVisibility(){const host=activeHost();if(host&&consoleEl.parentNode!==host)host.append(consoleEl);consoleEl.hidden=!selected||!host||events.size===0;}
 function layout(){
  if(consoleEl.hidden||!onscreen()){writeHead.hidden=true;return;}
  const probe=el('div','hb-cloud-line','M');probe.style.visibility='hidden';lines.append(probe);
  const lineHeight=parseFloat(getComputedStyle(probe).lineHeight);probe.remove();
  const capacity=Math.floor(lines.clientHeight/lineHeight);if(!(capacity>0)){writeHead.hidden=true;return;}
  const width=lines.clientWidth,changed=!geometry||geometry.capacity!==capacity||geometry.width!==width||geometry.lineHeight!==lineHeight;
  const old=changed?[...slots].sort((a,b)=>a[1].start-b[1].start).map(([id])=>id):[];
  if(changed){for(const id of slots.keys())erase(id);cursor=0;geometry={capacity,width,lineHeight}}
  const span=node=>Math.max(1,Math.min(capacity,Math.ceil((node.getBoundingClientRect().height-.01)/lineHeight)));
  function place(id,at=null){const row=events.get(id);if(!row)return;let slot=slots.get(id);const node=slot?.node??el('div','hb-cloud-line');node.dataset.kind=row.kind;node.textContent=row.text;
   node.style.top='0px';node.style.maxHeight='none';if(!slot)lines.append(node);const count=span(node);
   let start=at??cursor;if(start+count>capacity)start=0;
   const end=start+count;
   for(const [other,x] of slots)if(other!==id&&x.start<end&&x.start+x.count>start)erase(other);
   node.style.top=(start*lineHeight)+'px';node.style.maxHeight=(count*lineHeight)+'px';slots.set(id,{node,start,count,text:row.text});
   if(at===null){cursor=end%capacity; // Erase the next old text row as the terminal cursor advances, without scrolling.
    if(cursor!==0)for(const [other,x] of slots)if(other!==id&&x.start<=cursor&&x.start+x.count>cursor)erase(other);
   }
  }
  if(changed)for(const id of old)if(events.has(id))place(id);
  for(const [id,row] of events){const slot=slots.get(id);if(slot){if(slot.text!==row.text)place(id,slot.start);continue}if(seen.has(id))continue;seen.add(id);place(id)}
  // Only the actual empty rollover row between newly written and older text.
  const gap=cursor>0&&[...slots.values()].some(x=>x.start>cursor)&&![...slots.values()].some(x=>x.start<=cursor&&x.start+x.count>cursor);
  writeHead.hidden=!gap;if(gap)writeHead.style.top=((cursor+.5)*lineHeight)+'px';
 }
 function render(d){
   const now=Date.now();
   if(d?.schema!=='station-public-activity-v2'||!['gpt-6.2-sol','gpt-6.1-terra','gpt-6-luna','glimmer','neutrino-2','housebot-profile'].includes(d.source)){expire(now);refreshVisibility();layout();return}
   const rows=d.available===true&&Array.isArray(d.events)?d.events.filter(x=>['tool','status','output'].includes(x?.kind)&&typeof x.id==='string'&&Number.isFinite(x.at)&&now-x.at<maxAge&&x.at<=now+5000&&typeof x.text==='string'&&x.text.trim()&&!(x.id==='status'&&!d.run)):[];
   if(rows.length)events=reduceStationCallRows(events,rows,d.source+':'+(d.run||'current'));
   expire(now);refreshVisibility();layout();
 }
 async function poll(){if(controller)return;const c=new AbortController();controller=c;try{const r=await request('/api/housebot/cloud-activity',{cache:'no-store',signal:AbortSignal.any([c.signal,AbortSignal.timeout(2500)])});if(!r.ok)throw Error();render(await r.json())}catch{expire(Date.now());refreshVisibility();layout()}finally{controller=null;timer=setTimeout(()=>{timer=null;if(onscreen())void poll()},2500)}}
 function sync(){room.dataset.cloudActivity='true';if(art)art.dataset.cloudActivity='true';expire(Date.now());refreshVisibility();layout();if(onscreen()&&!controller&&!timer)void poll()}
 const resize=new ResizeObserver(()=>layout());resize.observe(lines);
 document.addEventListener('station-housebot-view',sync);document.addEventListener('station-display-power',sync);document.addEventListener('visibilitychange',sync);sync();return{consoleEl,sync,render}
}
if(house&&room)createCloudDisplay({house,room,art})


