/* Independent Housebot cloud display; the original local console keeps its own DOM, state and polling. */
const house=document.getElementById('station-housebot-view'),room=document.getElementById('hb-room-scene'),title=house?.querySelector('.hb-main .hb-head h2')
const key='th.station.housebot.thinking.cloud.v1',ns='http://www.w3.org/2000/svg'
const regular='M160,40A88.09,88.09,0,0,0,81.29,88.67,64,64,0,1,0,72,216h88a88,88,0,0,0,0-176Zm0,160H72a48,48,0,0,1,0-96c1.1,0,2.2,0,3.29.11A88,88,0,0,0,72,128a8,8,0,0,0,16,0,72,72,0,1,1,72,72Z'
const filled='M160.06,40A88.1,88.1,0,0,0,81.29,88.67h0A87.48,87.48,0,0,0,72,127.73,8.18,8.18,0,0,1,64.57,136,8,8,0,0,1,56,128a103.66,103.66,0,0,1,5.34-32.92,4,4,0,0,0-4.75-5.18A64.09,64.09,0,0,0,8,152c0,35.19,29.75,64,65,64H160a88.09,88.09,0,0,0,87.93-91.48C246.11,77.54,207.07,40,160.06,40Z'
function icon(path,cls){const s=document.createElementNS(ns,'svg');s.setAttribute('viewBox','0 0 256 256');s.setAttribute('width','18');s.setAttribute('height','18');s.style.width='18px';s.style.height='18px';s.setAttribute('fill','currentColor');s.setAttribute('aria-hidden','true');s.classList.add(cls);const p=document.createElementNS(ns,'path');p.setAttribute('d',path);s.append(p);return s}
function el(tag,cls,text){const e=document.createElement(tag);e.className=cls;if(text!=null)e.textContent=text;return e}
// Logical output chunks are first joined by the caller. Wrap by words, only
// splitting a genuinely overlong token at Unicode grapheme boundaries.
export function wrapTerminalText(text,width,measure){
 const graphemes=typeof Intl.Segmenter==='function'?new Intl.Segmenter(undefined,{granularity:'grapheme'}):null
 const rows=[];let row=''
 const emit=()=>{rows.push(row);row=''}
 for(const token of String(text).replaceAll('\r\n','\n').replaceAll('\r','\n').match(/\n|[^\S\n]+|[^\s]+/gu)||[]){
   if(token==='\n'){emit();continue}
   if(/^\s+$/u.test(token)){
      for(const char of Array.from(token)){const spaces=char==='\t'?' '.repeat(4-Array.from(row).length%4):char;for(const space of Array.from(spaces)){if(row&&measure(row+space)>width)emit();row+=space}}
      continue
   }
   if(row&&measure(row+token)>width)emit()
   const clean=token
   if(measure(clean)<=width){row+=clean;continue}
   // A URL or single unbroken word may exceed even an empty physical row.
   for(const part of graphemes?Array.from(graphemes.segment(clean),x=>x.segment):Array.from(clean)){
      if(row&&measure(row+part)>width)emit()
      row+=part
   }
 }
 if(row||!rows.length)emit()
 return rows
}
export function createTerminalRing(host,{lineClass='hb-cloud-line'}={}){
 let groups=[],slots=[],occupied=new Map(),known=new Set(),cursor=0,geometry='',size=0,frame=null
 const doc=host.ownerDocument,win=doc.defaultView,canvas=doc.createElement('canvas'),ctx=canvas.getContext('2d')
 function clear(i){const slot=slots[i];if(!slot)return;if(slot.key!==null)occupied.delete(slot.key);slot.key=null;slot.node.textContent='';delete slot.node.dataset.kind;delete slot.node.dataset.transient;delete slot.node.dataset.rowKey}
 function write(i,line){clear(i);const slot=slots[i];slot.key=line.key;slot.node.textContent=line.text;slot.node.dataset.kind=line.kind;if(line.kind==='progress')slot.node.dataset.transient='progress';slot.node.dataset.rowKey=line.key;occupied.set(line.key,i)}
 function append(line){write(cursor,line);cursor=(cursor+1)%size;if(size>1)clear(cursor)}
 function measure(){
   if(!host.getClientRects().length||host.clientWidth<=0||host.clientHeight<=0)return null
   const probe=doc.createElement('div');probe.className=lineClass;probe.textContent='Mg';probe.style.visibility='hidden';probe.style.position='absolute';host.append(probe)
   const style=win.getComputedStyle(probe),height=parseFloat(style.lineHeight)||probe.getBoundingClientRect().height
   const font=style.font||[style.fontStyle,style.fontWeight,style.fontSize,style.fontFamily].join(' ');probe.remove()
   if(!height||!ctx)return null
   ctx.font=font
   // Use real layout dimensions, with a tiny tolerance against a fractional
   // CSS line-height that would otherwise leave a clipped last line.
   const bounds=host.getBoundingClientRect(),width=Math.max(1,host.clientWidth-1)
   const count=Math.floor((bounds.height+.001)/height)
   if(count<1)return null
   return {height,width,count,font}
 }
 function rebuild(g){
   host.replaceChildren();slots=[];occupied.clear();known.clear();cursor=0;size=g.count
   for(let i=0;i<size;i++){const node=doc.createElement('div');node.className=lineClass;node.dataset.slot=String(i);node.style.height=g.height+'px';node.style.minHeight=g.height+'px';node.style.maxHeight=g.height+'px';node.style.whiteSpace='pre';node.style.flex='0 0 '+g.height+'px';host.append(node);slots.push({node,key:null})}
 }
 function render(){
   const g=measure();if(!g)return
   const nextGeometry=[g.width,g.height,g.count,g.font].join('|')
   const lines=groups.flatMap(x=>wrapTerminalText(x.text,g.width,text=>{ctx.font=g.font;return ctx.measureText(text).width}).map((text,i)=>({key:x.id+':'+i,kind:x.kind,text})))
   const ids=new Set(lines.map(x=>x.key))
   if(nextGeometry!==geometry){geometry=nextGeometry;rebuild(g)}
   // Preserve row identity for existing output; updates to the unfinished
   // current logical line do not advance or scroll the ring.
   for(const [id,i] of occupied)if(!ids.has(id))clear(i)
   for(const line of lines){
      const i=occupied.get(line.key)
      if(i!==undefined){const node=slots[i].node;if(node.textContent!==line.text)node.textContent=line.text;if(node.dataset.kind!==line.kind)node.dataset.kind=line.kind}
      else if(!known.has(line.key))append(line)
   }
   known=ids
   host.dataset.capacity=String(size);host.dataset.nextRow=String(cursor)
 }
 function schedule(){if(frame!==null)return;frame=win.requestAnimationFrame(()=>{frame=null;render()})}
 const observer=new win.ResizeObserver(schedule);observer.observe(host)
 if(doc.fonts?.ready)doc.fonts.ready.then(schedule)
 return {set(next){groups=next;render()},refresh:schedule,dispose(){observer.disconnect();if(frame!==null)win.cancelAnimationFrame(frame)}}
}
export function createCloudDisplay({house,room,title,request=fetch,storage=localStorage}){
 const button=el('button','hb-cloud-toggle');button.type='button';button.setAttribute('aria-label','Housebot cloud activity');const outline=icon(regular,'hb-cloud-outline'),solid=icon(filled,'hb-cloud-filled');button.append(outline,solid);Object.assign(button.style,{boxSizing:'border-box',width:'30px',height:'30px',minWidth:'30px',maxWidth:'30px',flex:'0 0 30px',padding:'5px',display:'grid',placeItems:'center',border:'1px solid #414655',borderRadius:'4px',cursor:'pointer'});function styleSelection(active){button.style.color=active?'#67a5ff':'#a9abb5';button.style.background=active?'#273442':'#151923b8';button.style.borderColor=active?'#67a5ff':'#414655';outline.style.display=active?'none':'block';solid.style.display=active?'block':'none'}styleSelection(false);/* Mount exclusively in the measured room viewer control group. */
 const watched=new WeakSet();function mountControl(){const frame=room.querySelector('iframe.hb-splat-frame');if(!frame)return;if(!watched.has(frame)){watched.add(frame);frame.addEventListener('load',mountControl)}try{const doc=frame.contentDocument,controls=doc?.getElementById('controls');if(!controls)return;if(controls.firstElementChild!==button)controls.prepend(button)}catch{}}

 const observer=new MutationObserver(()=>{mountControl();if(consoleEl.parentNode!==room)room.append(consoleEl)});observer.observe(room,{childList:true});mountControl();

 const consoleEl=el('section','hb-cloud-console');consoleEl.hidden=true;consoleEl.setAttribute('aria-label','Housebot cloud public activity');const lines=el('div','hb-cloud-lines');lines.setAttribute('role','log');const footer=el('div','hb-cloud-footer');consoleEl.append(lines,footer);room.append(consoleEl)
 const ring=createTerminalRing(lines);let selected=false,timer=null,controller=null,lastStatus=null;
 const events=new Map(),maxRows=160,maxAge=1800000;let streamRun=null,streamSource=null;
 try{selected=storage.getItem(key)==='true'}catch{}
 const onscreen=()=>selected&&!house.hidden&&document.documentElement.dataset.crtSuspended!=='true'&&!document.hidden;
 function refreshVisibility(){if(consoleEl.parentNode!==room)room.append(consoleEl);consoleEl.hidden=!selected||events.size===0; if(onscreen())ring.refresh()}
 function statusTitle(){button.title=!selected?'Show Housebot cloud activity':!lastStatus?.available?'Housebot cloud activity unavailable':lastStatus.active?'Housebot cloud activity (selected)':'Housebot cloud activity (idle)'}
 function expire(now){for(const [id,row] of events){if(now-row.at>=maxAge||events.size>maxRows)events.delete(id)}}
 function renderGroups(){
   const next=[];for(const [id,row] of events){const prev=next.at(-1);if(prev&&prev.kind===row.kind&&prev.run===row.run&&['output','progress'].includes(row.kind)){prev.text+=row.text;continue}next.push({id,kind:row.kind,run:row.run,text:row.text})}
   ring.set(next)
 }
 function render(d){
   if(!['gpt-6.2-sol','gpt-6.1-terra','gpt-6-luna','housebot-profile'].includes(d?.source)){lastStatus=null;statusTitle();return}
   lastStatus=d;statusTitle();
   const rows=d.available===true&&Array.isArray(d.events)?d.events.filter(x=>['output','tool','status','progress'].includes(x?.kind)&&typeof x.id==='string'&&Number.isFinite(x.at)&&typeof x.text==='string'&&x.text.length>0):[];
   let changed=false;if(streamSource!==d.source){events.clear();streamRun=null;streamSource=d.source;changed=true;}
   if(d.run&&d.run!==streamRun)streamRun=d.run;else if(!streamRun&&rows.length)streamRun='idle:'+rows[0].at;
   const visibleProgress=new Set(rows.filter(x=>x.kind==='progress').map(x=>streamRun+':'+x.id));
   for(const [id,row] of events)if(row.run===streamRun&&row.kind==='progress'&&!visibleProgress.has(id)){events.delete(id);changed=true}
   for(const x of rows){const id=streamRun+':'+x.id,old=events.get(id);if(!old||old.text!==x.text||old.at!==x.at){events.set(id,{run:streamRun,at:x.at,kind:x.kind,text:x.text});changed=true}}
   const before=events.size;expire(Date.now());refreshVisibility();if(changed||events.size!==before)renderGroups();
   if(rows.length&&footer.textContent!==(d.label||'Housebot'))footer.textContent=d.label||'Housebot';
   refreshVisibility();if(changed&&onscreen())ring.refresh();
 }
 // One persistent background poll: view changes never cancel the stream or clear its received rows.
 async function poll(){if(controller)return;const c=new AbortController();controller=c;try{const r=await request('/api/housebot/cloud-activity',{cache:'no-store',signal:AbortSignal.any([c.signal,AbortSignal.timeout(2500)])});if(!r.ok)throw Error();render(await r.json())}catch{lastStatus=null;statusTitle()}finally{controller=null;timer=setTimeout(()=>{timer=null;void poll()},750)}}
 function sync(){button.setAttribute('aria-pressed',String(selected));styleSelection(selected);room.dataset.cloudActivity=String(selected);statusTitle();refreshVisibility();if(!controller&&!timer)void poll()}
 button.addEventListener('click',()=>{selected=!selected;try{storage.setItem(key,String(selected))}catch{};sync()})
 document.addEventListener('station-housebot-view',sync);document.addEventListener('station-display-power',sync);document.addEventListener('visibilitychange',sync);sync();return{button,consoleEl,sync,render}
}
if(house&&room&&title)createCloudDisplay({house,room,title})


// Keep the original local renderer on a measured, visually hidden host when neither
// of its normal panes is displayed. Its event state, DOM, renderer and styles stay intact.
export function preserveLocalConsoleMount({room,house,art,storage=sessionStorage}){
 if(!art||!room||!house)return;
 const key='th.station.local-console.host-size.v1';let last=null,park=null,observer=null;
 try{const x=JSON.parse(storage.getItem(key)||'null');if(x&&x.w>0&&x.h>0&&x.w<=window.innerWidth&&x.h<=window.innerHeight)last=x}catch{}
 const hostVisible=h=>h&&h.clientWidth>0&&h.clientHeight>0&&h.getClientRects().length>0;
 function remember(host){if(hostVisible(host)){last={w:host.clientWidth,h:host.clientHeight};try{storage.setItem(key,JSON.stringify(last))}catch{}}}
 function sync(){
   const original=document.querySelector('.glimmer-console');if(!original)return;
   const host=!house.hidden&&hostVisible(room)?room:hostVisible(art)?art:null;
   if(host){remember(host);if(original.parentNode!==host)host.append(original);return}
   if(!last)return; // Never invent a visible pane measurement.
   if(!park){park=document.createElement('div');park.setAttribute('aria-hidden','true');Object.assign(park.style,{position:'fixed',left:'-10000px',top:'0',visibility:'hidden',pointerEvents:'none',overflow:'hidden'});document.body.append(park)}
   park.style.width=last.w+'px';park.style.height=last.h+'px';
   if(original.parentNode!==park)park.append(original)
 }
 document.addEventListener('station-housebot-view',sync);document.addEventListener('station-display-power',sync);
 if(typeof ResizeObserver!=='undefined'){observer=new ResizeObserver(sync);observer.observe(art);observer.observe(room)}
 sync();return{sync}
}
if(house&&room)preserveLocalConsoleMount({house,room,art:document.getElementById('art-frame')});

