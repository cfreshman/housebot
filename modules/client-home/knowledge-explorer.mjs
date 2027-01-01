// Private Housebot knowledge graph, no separate store or inference.
const NS='http://www.w3.org/2000/svg'
const el=(t,text,cls)=>{const n=document.createElement(t);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n}
const sv=(t,attrs={})=>{const n=document.createElementNS(NS,t);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));return n}
const human=s=>String(s??'unknown').replace(/[-_]/g,' ')
const when=s=>Number.isFinite(Date.parse(s))?new Date(s).toLocaleString(undefined,{dateStyle:'medium',timeStyle:'short'}):'Unknown'
const clip=(s,n)=>String(s).length>n?String(s).slice(0,n-1)+'…':String(s)
function lines(s,n=20){const words=String(s).split(/\s+/),rows=[];let row='';for(const word of words){if((row+' '+word).trim().length>n&&row){rows.push(row);row=word}else row=(row+' '+word).trim()}if(row)rows.push(row);return [clip(rows[0]??'',n),...(rows.length>1?[clip(rows.slice(1).join(' '),n)]:[])]}
function kv(parent,label,value){const p=el('div',null,'kb-kv');p.append(el('small',label),el('span',String(value??'Unknown')));parent.append(p)}
function details(parent,label,value){const d=el('details');d.append(el('summary',label),el('pre',JSON.stringify(value,null,2)));parent.append(d)}
function mapGraph(data,onSelect,selected,highlight){
 const g=data?.graph||{nodes:[],edges:[]},nodes=g.nodes||[],edges=g.edges||[],byId=new Map(nodes.map(n=>[n.id,n]))
 if(!nodes.length)return el('p','No matching records in this archive.','kb-empty')
 const entities=nodes.filter(x=>x.kind==='entity'),episodes=nodes.filter(x=>x.kind==='episode'),positions=new Map();let y=16
 for(const e of entities){
   const children=edges.filter(x=>x.kind==='has-assertion'&&x.from===e.id).map(x=>byId.get(x.to)).filter(Boolean)
   const h=Math.max(59,children.length*55);positions.set(e.id,{x:10,y:y+(h-48)/2,w:132,h:48})
   children.forEach((a,i)=>positions.set(a.id,{x:190,y:y+i*55,w:160,h:48}));y+=h+10
 }
 for(const e of episodes){positions.set(e.id,{x:10,y,w:340,h:48});y+=58}
 const scene=sv('svg',{viewBox:'0 0 360 '+(y+4),width:'100%',role:'group','aria-label':'Knowledge evidence relationship map'})
 scene.classList.add('kb-graph')
 for(const e of edges){
   const a=positions.get(e.from),b=positions.get(e.to);if(!a||!b)continue
   let path,extra={}
   if(e.kind==='has-assertion')path='M'+(a.x+a.w)+' '+(a.y+a.h/2)+' C '+(a.x+a.w+20)+' '+(a.y+a.h/2)+', '+(b.x-20)+' '+(b.y+b.h/2)+', '+b.x+' '+(b.y+b.h/2)
   else{path='M'+(a.x+a.w)+' '+(a.y+a.h/2)+' Q 358 '+((a.y+b.y)/2+a.h/2)+' '+(b.x+b.w)+' '+(b.y+b.h/2);extra={'stroke-dasharray':'3 3'}}
   scene.append(sv('path',{d:path,fill:'none',class:'kb-edge '+e.kind,...extra}))
 }
 for(const n of nodes){
   const p=positions.get(n.id);if(!p)continue
   const hit=sv('g',{tabindex:0,role:'button','aria-label':n.label+', '+human(n.status??n.kind),'aria-pressed':String(selected===n.id),'data-node':n.kind})
   hit.classList.add('kb-node',n.kind);if(n.status)hit.classList.add(n.status)
   if(selected===n.id)hit.classList.add('selected');if(highlight)hit.classList.add('match')
   hit.append(sv('rect',{x:p.x,y:p.y,width:p.w,height:p.h,rx:6}),sv('circle',{cx:p.x+10,cy:p.y+12,r:3,class:'kb-marker'}))
   const labelLines=lines(n.label,n.kind==='episode'?42:n.kind==='entity'?17:22)
   const text=sv('text',{x:p.x+17,y:p.y+(labelLines.length>1?14:20),class:'kb-node-label'})
   labelLines.forEach((line,i)=>{const t=sv('tspan',{x:p.x+17,dy:i?'13':'0'});t.textContent=line;text.append(t)});hit.append(text)
   const stat=sv('text',{x:p.x+8,y:p.y+p.h-5,class:'kb-node-state'});stat.textContent=clip(n.status?human(n.status):n.kind==='entity'?(n.entityKind==='mapped-candidate'?'mapped':'source-local'):'archived receipt',25);hit.append(stat)
   hit.addEventListener('click',()=>onSelect(n));hit.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();onSelect(n)}});scene.append(hit)
 }
 return scene
}
export function mountKnowledge(root,client){
 let closed=false,busy=false,data=null,selected=null,activeQuery=''
 const wrap=el('section',null,'kb-wrap'),form=el('form',null,'kb-searchbar')
 const input=el('input');input.type='search';input.placeholder='Search knowledge';input.setAttribute('aria-label','Search knowledge');input.autocomplete='off'
 const submit=el('button','Search');submit.type='submit'
 const reset=el('button','×','kb-clear');reset.type='button';reset.setAttribute('aria-label','Clear search');form.append(input,submit,reset)
 const temporal=el('details',null,'kb-time'),asof=el('input');asof.type='datetime-local';asof.setAttribute('aria-label','Observation time as of');temporal.append(el('summary','Time filter'),asof,el('small','Only receipts observed by this time.'))
 const msg=el('p','Loading knowledge…','kb-message');msg.setAttribute('role','status')
 const summary=el('div',null,'kb-summary'),map=el('div',null,'kb-map'),info=el('section',null,'kb-info'),core=el('section',null,'kb-core')
 const legend=el('div',null,'kb-legend');legend.append(el('span','● Entity','entity'),el('span','● Supported','supported'),el('span','● Hypothesis','proposed'),el('span','● Receipt','episode'))
 wrap.append(form,temporal,msg,summary,legend,map,info,core);root.append(wrap)
 const timeArg=()=>asof.value?{asof:new Date(asof.value).toISOString()}:{}
 const request=(kind,fields={})=>client.request('knowledge.explore',{kind,...fields,...timeArg()})
 function paintMap(){map.replaceChildren(mapGraph(data,choose,selected,!!activeQuery))}
 function evidence(parent,a){
   if(!a.evidence?.length){parent.append(el('small','No receipt available.'));return}
   parent.append(el('h3','Evidence'))
   for(const e of a.evidence){const item=el('div',null,'kb-receipt');kv(item,'Source',human(e.source_kind));kv(item,'Observed',when(e.observedAt));kv(item,'Recorded',when(e.recordedAt));kv(item,'Receipt',e.source_id);kv(item,'SHA-256',e.receipt_sha);if(e.metadata)details(item,'Receipt metadata',e.metadata);parent.append(item)}
 }
 function renderDetail(result){
   info.replaceChildren()
   if(result.assertion){
      const a=result.assertion;info.append(el('h2',a.label));kv(info,'Assertion',human(a.predicate));kv(info,'Status',human(a.status));kv(info,'Context',a.scope);kv(info,'Observed',when(a.observedAt));kv(info,'Current presence','Unknown');details(info,'Recorded value',a.value);evidence(info,a)
   }else if(result.entity){
      const e=result.entity;info.append(el('h2',e.label));kv(info,'Entity kind',human(e.kind));kv(info,'Current presence','Unknown')
      for(const a of result.assertions||[]){const b=el('button',null,'kb-result');b.append(el('span',human(a.predicate)),el('small',human(a.status)+' · '+when(a.observedAt)));b.onclick=()=>choose({kind:'assertion',ref:a.id,id:'assertion:'+a.id});info.append(b)}
      if(result.graph?.nodes?.length){const b=el('button','Show all related records','kb-expand');b.onclick=()=>{data=result;selected='entity:'+e.id;activeQuery='';paintMap()};info.append(b)}
   }else if(result.episode){
      const e=result.episode;info.append(el('h2',human(e.kind)));kv(info,'Source',e.source);kv(info,'Period',when(e.startAt)+' → '+when(e.observedAt));kv(info,'Description',e.description);kv(info,'Receipt',e.sourceId);kv(info,'SHA-256',e.receiptSha256);details(info,'Receipt metadata',e.evidence)
   }
 }
 async function choose(n){
   if(closed||busy)return
   busy=true;selected=n.id;paintMap();info.replaceChildren(el('p','Reading receipt…','kb-message'))
   try{const res=await request(n.kind==='entity'?'entity':n.kind==='assertion'?'assertion':'episode',{id:n.ref,limit:16});if(!closed){renderDetail(res);info.scrollIntoView({block:'nearest',behavior:'smooth'})}}
   catch{if(!closed)info.replaceChildren(el('p','Evidence unavailable. Try again.','kb-message'))}finally{busy=false}
 }
 async function load(query=''){
   if(closed||busy)return
   busy=true;submit.disabled=true;reset.disabled=true;selected=null;activeQuery=query;msg.textContent=query?'Searching recorded evidence…':'Loading measured knowledge…';info.replaceChildren();core.replaceChildren()
   try{
     const result=await request(query?'search':'overview',{...(query?{query}:{}),limit:query?8:6})
     if(closed)return
     data=result;paintMap();summary.replaceChildren()
     if(result.counts){const c=result.counts;summary.append(el('span',c.entities+' entities'),el('span',c.assertions+' assertions'),el('span',c.episodes+' archived events'))}
     else summary.append(el('span',((result.assertions?.length||0)+(result.episodes?.length||0))+' matching records'))
     msg.textContent='Recorded evidence · current presence unknown'
     for(const c of result.core||[]){const d=el('details',null,'kb-core-block');d.append(el('summary',human(c.key)),el('p',typeof c.value==='string'?c.value:JSON.stringify(c.value,null,2)));core.append(d)}
     if(result.core?.length)core.prepend(el('h3','Core memory'))
     info.append(el('p','Select a node to inspect its dates, status, and source receipt.','kb-message'))
   }catch{if(!closed){msg.textContent='Knowledge unavailable. Try refreshing.';map.replaceChildren();summary.replaceChildren()}}
   finally{busy=false;submit.disabled=false;reset.disabled=false}
 }
 form.onsubmit=e=>{e.preventDefault();load(input.value.trim())};reset.onclick=()=>{input.value='';load('')};asof.onchange=()=>load(input.value.trim())
 return {ready:load(''),close(){closed=true;client.close()}}
}

