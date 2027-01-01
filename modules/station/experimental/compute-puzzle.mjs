const $=id=>document.getElementById(id), KEY='th.compute-puzzle.draft.v1';
const colors={sensing:'#94b9ff',speech:'#c8b2ff',infra:'#a1b2c5',vision:'#fabf88',reasoning:'#d1f77b',geometry:'#eaafcf',generation:'#81d9ce'};
const phases=[['always','Always only'],['burst-a','Burst A'],['burst-b','Burst B'],['overnight','Overnight']];
const labels=Object.fromEntries([...phases,['inventory','Unassigned']]);
const blank=()=>({schema:1,placements:{},edits:{},removed:[],phase:'burst-a'});
const initial=await fetch('/compute-puzzle/catalog.json',{cache:'no-store'}).then(r=>{if(!r.ok)throw Error('Catalog unavailable');return r.json()});
let draft=blank(),selected=null,telemetry=null,editorId=null,toastTimer=null;
try{const v=JSON.parse(localStorage.getItem(KEY));if(v?.schema===1)draft=normalize(v)}catch{}
function normalize(v){
 const out=blank();if(phases.some(([k])=>k===v.phase))out.phase=v.phase;
 if(v.placements&&typeof v.placements==='object')for(const [id,x] of Object.entries(v.placements)){if(typeof id==='string'&&x&&typeof x==='object'&&(!x.host||initial.hosts.some(h=>h.id===x.host))&&Object.hasOwn(labels,x.slot))out.placements[id]={host:x.host??null,slot:x.slot}}
 if(v.edits&&typeof v.edits==='object')for(const [id,x] of Object.entries(v.edits))if(validItem(x)&&x.id===id)out.edits[id]=x;
 if(Array.isArray(v.removed))out.removed=v.removed.filter(x=>typeof x==='string');
 return out;
}
function validItem(x){return x&&typeof x.id==='string'&&typeof x.title==='string'&&typeof x.group==='string'&&typeof x.description==='string'&&typeof x.status==='string'&&(x.weightBytes===null||Number.isFinite(x.weightBytes)&&x.weightBytes>=0)&&Array.isArray(x.options)&&x.options.every(o=>initial.hosts.some(h=>h.id===o.host)&&o.pools&&typeof o.pools==='object'&&Object.entries(o.pools).every(([id,m])=>initial.hosts.find(h=>h.id===o.host).pools.some(p=>p.id===id)&&m&&(m.mib==null||Number.isFinite(m.mib)&&m.mib>=0)&&['measured','reported','estimate','unknown'].includes(m.basis)))}
function save(){
 try{localStorage.setItem(KEY,JSON.stringify(draft));$('save-state').textContent='Draft saved locally'}catch{$('save-state').textContent='Draft not saved; export it'}
}
function notify(text){$('toast').textContent=text;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').textContent='',3000)}
function getItems(){const all=new Map(initial.items.map(x=>[x.id,x]));for(const [id,x] of Object.entries(draft.edits))all.set(id,x);return [...all.values()].filter(x=>!draft.removed.includes(x.id)).map(x=>({...x,assignment:draft.placements[x.id]??x.assignment??{host:null,slot:'inventory'}}))}
const item=id=>getItems().find(x=>x.id===id);
const host=id=>initial.hosts.find(h=>h.id===id);
const color=x=>colors[x.group]??'#c3d0e2';
const option=(it,id)=>it.options.find(o=>o.host===id);
const active=it=>!!it.assignment.host&&(it.assignment.slot==='always'||it.assignment.slot===draft.phase);
const fmt=(mib,decimal=1)=>Number.isFinite(mib)?(mib>=1024?(mib/1024).toFixed(decimal).replace(/\.0$/,'')+' GiB':Math.round(mib)+' MiB'):'unknown';
const bytes=b=>Number.isFinite(b)?(b>=1e9?(b/1e9).toFixed(2).replace(/0$/,'').replace(/\.$/,'')+' GB':(b/1e6).toFixed(1).replace(/\.0$/,'')+' MB'):'unknown';
const qualifier=b=>b==='measured'?'measured':b==='reported'?'reported':b==='estimate'?'estimate':'unknown';
function el(tag,cls,text){let n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n}
function dot(it){let d=el('i','tiny-dot');d.style.setProperty('--dot',color(it));return d}
function button(text,cls,fn){let b=el('button',cls,text);b.type='button';if(fn)b.addEventListener('click',fn);return b}
function setText(id,t){$(id).textContent=t}
function choose(id){selected=id;render();if(id&&innerWidth>700)$('detail').scrollIntoView({block:'nearest',behavior:'smooth'})}
function place(it,h,which){
 if(!it)return;
 if(h&&!option(it,h)){notify('No listed eligibility for '+(host(h)?.name??h)+'. Edit evidence if a port is being considered.');return}
 if(!h||which==='inventory'){h=null;which='inventory'}
 draft.placements[it.id]={host:h,slot:which};selected=it.id;save();render();notify(h?it.title+' placed on '+host(h).name+' · '+labels[which]:'Returned to inventory')
}
function drop(it,h){place(it,h,it.assignment.slot==='inventory'?draft.phase:it.assignment.slot)}
function drag(node,it){node.draggable=true;node.addEventListener('dragstart',e=>{e.dataTransfer.setData('text/plain',it.id);e.dataTransfer.effectAllowed='move';setTimeout(()=>{document.querySelectorAll('.host').forEach(c=>c.classList.toggle('selected-target',!!option(it,c.dataset.host)))},0)});node.addEventListener('dragend',()=>document.querySelectorAll('.host').forEach(c=>c.classList.remove('dragover')))}
function renderPhases(){
 $('phases').replaceChildren(...phases.map(([k,n])=>{let b=button(n,'',()=>{draft.phase=k;save();render()});b.setAttribute('aria-pressed',String(draft.phase===k));return b}));
 setText('phase-note',draft.phase==='always'?'Only always-resident work is counted.':'Always-resident work + '+labels[draft.phase]+'. Other windows do not share this memory budget.')
}
function sampleFor(h){return h.id==='box'?telemetry?.box:initial.recentSnapshots?.[h.id]}
function renderSummary(){
 const cards=initial.hosts.map(h=>{
  const c=el('article','summary-card'),sample=sampleFor(h);
  const title=el('div','summary-title');title.append(el('span','',h.name),el('small','',h.id==='box'&&sample?'LIVE AGGREGATE':'OBSERVED / STATIC'));c.append(title)
  for(const p of h.pools){
   const d=sample?.pools?.[p.id];let valid=d&&Number.isFinite(d.totalMiB)&&Number.isFinite(d.availableMiB);
   const names=el('div','meter-label');names.append(el('span','',p.name),el('b','',fmt(p.capacityMiB)));c.append(names)
   if(valid){let used=Math.max(0,d.totalMiB-d.availableMiB);let track=el('div','actual-track'),fill=el('div','actual-used');fill.style.width=Math.min(100,100*used/d.totalMiB)+'%';track.append(fill);c.append(track);let label=el('div','meter-label');label.append(el('span','',fmt(used)+' occupied'),el('span','',fmt(d.availableMiB)+' available'));c.append(label)}
   else {let t=el('div','actual-track');c.append(t,el('div','unknown-live','Current system availability not measured.'))}
  }
  const age=sample?.at?Date.now()-Date.parse(sample.at):null;
  const time=sample?.at?new Date(sample.at).toLocaleTimeString([], {hour:'numeric',minute:'2-digit'}):'';
  const stale=h.id==='box'&&(!Number.isFinite(age)||age>15000)
  let text=sample?.note|| (sample?.at?(`${stale?'Stale sample':'Sampled'} ${time} · aggregate includes OS / existing workloads.`):'Physical capacity verified; no live available-memory sample.');
  if(h.id==='box'&&telemetry?.box?.cpuPct!=null)text+=' CPU '+Math.round(telemetry.box.cpuPct)+'%.'
  c.append(el('div','summary-foot',text));return c
 });$('summary').replaceChildren(...cards)
}
function poolRows(h,p,its){
 const live=its.filter(active),entries=live.map(it=>({it,m:option(it,h.id)?.pools?.[p.id]})).filter(x=>x.m!==undefined);
 const measured=entries.filter(x=>Number.isFinite(x.m?.mib)),unknown=entries.filter(x=>!Number.isFinite(x.m?.mib));
 const known=measured.reduce((a,b)=>a+b.m.mib,0),over=known>p.capacityMiB;
 const exclusive=live.filter(it=>it.exclusivePool===p.id);
 const area=el('div','pool'),line=el('div','pool-line');line.append(el('span','pool-name',p.name),el('span','pool-size',fmt(known)+' known / '+fmt(p.capacityMiB)+(unknown.length?' + '+unknown.length+' unknown':'')));area.append(line);
 const bar=el('div','puzzle-track');bar.setAttribute('aria-label',p.name+' planned '+fmt(known)+' known, '+unknown.length+' unknown parts');
 const denom=Math.max(known,p.capacityMiB,1);
 for(const {it,m} of measured){if(!m.mib)continue;let x=button(it.title,'puzzle-block '+m.basis,()=>choose(it.id));x.style.width=(100*m.mib/denom)+'%';x.style.backgroundColor=color(it);x.title=it.title+' · '+fmt(m.mib)+' '+qualifier(m.basis)+' · '+m.note;bar.append(x)}
 area.append(bar);
 if(!measured.length&&!unknown.length)area.append(el('div','unknown-count','No parts assigned in this window.'));
 if(unknown.length)area.append(el('div','unknown-count','? '+unknown.length+' unknown footprint'+(unknown.length===1?'':'s')+' — not counted as zero.'));
 if(over)area.append(el('div','overflow-text','Over capacity by '+fmt(known-p.capacityMiB)+' even before unknowns.'));
 else if(measured.length)area.append(el('div','unknown-count',fmt(p.capacityMiB-known)+' remaining from known sum only; not free RAM.'));
 if(exclusive.length&&entries.length>1)area.append(el('div','overflow-text','⚠ '+exclusive.map(x=>x.title).join(', ')+' needs a separate '+p.name+' window.'));
 return {area,over:over||exclusive.length>0&&entries.length>1}
}
function renderHosts(its){
 $('hosts').replaceChildren(...initial.hosts.map(h=>{
  const assigned=its.filter(x=>x.assignment.host===h.id),c=el('article','host');c.dataset.host=h.id;
  let header=el('div','host-head'),left=el('div');left.append(el('div','host-name',h.name),el('div','host-sub',h.sub));header.append(left,el('div','capacity',h.pools.map(p=>fmt(p.capacityMiB)).join(' · ')));c.append(header);
  for(const p of h.pools){const q=poolRows(h,p,assigned);c.append(q.area);if(q.over)c.classList.add('over')}
  const tray=el('div','host-parts');
  for(const it of assigned){
   let chip=button('','host-part'+(active(it)?'':' inactive')+(selected===it.id?' selected':''),()=>choose(it.id));chip.dataset.id=it.id;chip.append(dot(it),el('b','',it.title),el('span','size',labels[it.assignment.slot]));drag(chip,it);tray.append(chip)
  }
  if(!assigned.length)tray.append(el('div','empty','No parts placed here.'));
  c.append(tray,el('p','host-note',h.note),el('div','drop-note','DROP A COMPATIBLE PART HERE'));
  const sel=item(selected);if(sel&&option(sel,h.id)){c.classList.add('selected-target');let b=button('Place selected part here','subtle host-place',()=>drop(sel,h.id));b.dataset.placeHost=h.id;c.append(b)}
  c.addEventListener('dragover',e=>{e.preventDefault();c.classList.add('dragover')});c.addEventListener('dragleave',()=>c.classList.remove('dragover'));c.addEventListener('drop',e=>{e.preventDefault();c.classList.remove('dragover');drop(item(e.dataTransfer.getData('text/plain')),h.id)});
  return c
 }))
}
function renderInventory(its){
 const search=$('search').value.toLowerCase(),f=$('filter').value;
 const shown=its.filter(x=>(f==='all'||f==='weight'||f==='unassigned'&&!x.assignment.host||x.status===f)&&(!search||(x.title+' '+x.group+' '+x.description+' '+x.note).toLowerCase().includes(search)));
 if(f==='weight')shown.sort((a,b)=>(b.weightBytes??-1)-(a.weightBytes??-1));
 setText('inventory-note',shown.length+' of '+its.length+' workloads · drag or tap to place'+(f==='weight'?' · bar scale = 24 GB disk':''));
 $('inventory-list').replaceChildren(...shown.map(it=>{
  const c=el('article','part'+(selected===it.id?' selected':''));c.dataset.id=it.id;c.tabIndex=0;c.role='button';c.setAttribute('aria-label','Select '+it.title);
  const n=el('div','part-name');n.append(dot(it),el('span','',it.title));c.append(n);
  const tags=el('div','part-tags');tags.append(el('span','badge '+it.status,it.status),el('span','',it.assignment.host?host(it.assignment.host)?.name+' · '+labels[it.assignment.slot]:'Unassigned'));c.append(tags);
  const ms=it.options.flatMap(o=>Object.values(o.pools)).filter(m=>Number.isFinite(m?.mib));
  const has=ms.length?fmt(Math.max(...ms.map(m=>m.mib)))+' runtime evidence':'Runtime ?';
  c.append(el('div','part-desc',has+' · '+(Number.isFinite(it.weightBytes)?bytes(it.weightBytes)+' disk weight':'Weight unknown')));
  c.append(el('div','part-desc','Eligible: '+(it.options.map(o=>host(o.host).name).join(' / ')||'not evaluated')));
  if(Number.isFinite(it.weightBytes)){const small=el('div','part-mini'),fill=el('span');fill.style.setProperty('--dot',color(it));fill.style.width=Math.min(100,it.weightBytes/24e9*100)+'%';small.title='Disk weight scale (24 GB), not runtime RAM';small.append(fill);c.append(small)}
  c.onclick=()=>choose(it.id);c.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();choose(it.id)}};drag(c,it);
  return c
 }));if(!shown.length)$('inventory-list').append(el('div','empty','No workloads match.'));
}
function renderDetail(){
 const it=item(selected),d=$('detail');d.hidden=!it;if(!it)return;
 setText('detail-title',it.title);setText('detail-desc',it.description);setText('detail-note',it.note||'');
 const facts=el('div','fact-grid');facts.append(el('span','fact','Disk weights: '+bytes(it.weightBytes)+' · '+(it.weightBasis||'unknown')))
 for(const o of it.options){const text=Object.entries(o.pools).map(([k,m])=>host(o.host)?.pools.find(p=>p.id===k)?.name+': '+(Number.isFinite(m?.mib)?fmt(m.mib)+' '+qualifier(m.basis):'runtime unknown')).join(' · ');const n=el('span','fact',host(o.host)?.name+' — '+text);n.title=Object.values(o.pools).map(m=>m.note).filter(Boolean).join(' / ');facts.append(n)}
 if(it.source?.startsWith('https://')){const a=el('a','fact','Source ↗');a.href=it.source;a.target='_blank';a.rel='noopener';facts.append(a)}
 $('detail-facts').replaceChildren(facts);
 $('assign-host').replaceChildren(new Option('Unassigned',''),...it.options.map(o=>new Option(host(o.host).name,o.host)));$('assign-host').value=it.assignment.host??'';
 $('assign-slot').value=it.assignment.host?it.assignment.slot:draft.phase;
}
function render(){const its=getItems();renderPhases();renderSummary();renderHosts(its);renderInventory(its);renderDetail()}
$('assign-form').onsubmit=e=>{e.preventDefault();place(item(selected),$('assign-host').value,$('assign-slot').value)};
$('close-detail').onclick=()=>{selected=null;render()};
$('search').oninput=()=>renderInventory(getItems());$('filter').onchange=()=>renderInventory(getItems());
$('reset').onclick=()=>{if(confirm('Restore initial assignments and evidence? This only resets this local draft.')){draft=blank();save();selected=null;render();notify('Draft reset')}};
$('export').onclick=()=>{const b=new Blob([JSON.stringify({catalogVersion:initial.version,draft},null,2)],{type:'application/json'});const u=URL.createObjectURL(b),a=el('a');a.href=u;a.download='compute-puzzle-draft.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)};
$('import').onchange=async e=>{try{const f=e.target.files[0];if(!f)return;const q=JSON.parse(await f.text());if(q?.draft?.schema!==1)throw Error('Not a compute draft');draft=normalize(q.draft);selected=null;save();render();notify('Draft imported')}catch{notify('Could not import that draft')}finally{e.target.value=''}};
function openEdit(it){
 editorId=it?.id??null;$('edit-title').textContent=it?'Edit workload':'Add workload';$('edit-name').value=it?.title??'';$('edit-group').value=it?.group??'vision';$('edit-status').value=it?.status??'candidate';$('edit-description').value=it?.description??'';$('edit-weight').value=it?.weightBytes??'';$('edit-weight-basis').value=it?.weightBasis??'unknown';$('edit-source').value=it?.source??'';$('edit-note').value=it?.note??'';$('delete').hidden=!it;
 $('edit-options').replaceChildren(...initial.hosts.map(h=>{
  let div=el('div','elig');div.dataset.host=h.id;const head=el('label','elig-head'),chk=el('input');chk.type='checkbox';chk.className='eligible';chk.checked=!!option(it??{options:[]},h.id);head.append(chk,el('span','',h.name));div.append(head);
  for(const p of h.pools){let row=el('div','pool-edit');row.dataset.pool=p.id;const m=option(it??{options:[]},h.id)?.pools?.[p.id];let l=el('label','',p.name+' (MiB)'),value=el('input');value.className='mib';value.type='number';value.min='0';value.step='1';value.placeholder='Unknown';value.value=m?.mib??'';l.append(value);let k=el('label','','Evidence'),select=el('select','basis');select.append(...['unknown','measured','reported','estimate'].map(x=>new Option(x,x)));select.value=m?.basis??'unknown';k.append(select);let n=el('label','','Evidence note'),i=el('input','note');i.value=m?.note??'';n.append(i);row.append(l,k,n);div.append(row)}
  return div
 }));
 $('editor').showModal()
}
$('add').onclick=()=>openEdit(null);$('edit').onclick=()=>openEdit(item(selected));$('editor-close').onclick=()=>$('editor').close();
$('delete').onclick=()=>{if(editorId&&confirm('Remove this workload from the draft inventory?')){draft.removed=[...new Set([...draft.removed,editorId])];delete draft.placements[editorId];delete draft.edits[editorId];selected=null;save();$('editor').close();render()}};
$('edit-form').onsubmit=e=>{
 e.preventDefault();let prev=item(editorId),id=editorId??crypto.randomUUID(),opts=[];
 for(const h of $('edit-options').querySelectorAll('.elig'))if(h.querySelector('.eligible').checked){const pools={};for(const row of h.querySelectorAll('.pool-edit')){const value=row.querySelector('.mib').value,basis=row.querySelector('.basis').value,note=row.querySelector('.note').value.trim();if(value||note||basis!=='unknown')pools[row.dataset.pool]={mib:value===''?null:Number(value),basis:value===''?'unknown':basis==='unknown'?'estimate':basis,note:note||'User draft value; runtime provenance not supplied.'}}
 if(!Object.keys(pools).length){for(const p of host(h.dataset.host).pools)pools[p.id]={mib:null,basis:'unknown',note:'Not measured.'}}
 opts.push({host:h.dataset.host,pools})
 }
 const w=$('edit-weight').value;
 const it={...prev,id,title:$('edit-name').value.trim(),group:$('edit-group').value.trim()||'other',status:$('edit-status').value,description:$('edit-description').value.trim(),weightBytes:w===''?null:Number(w),weightBasis:w===''?'unknown':$('edit-weight-basis').value,source:$('edit-source').value.trim(),note:$('edit-note').value.trim(),options:opts,assignment:prev?.assignment??{host:null,slot:'inventory'}};
 if(!validItem(it)){notify('Check the values and eligible devices.');return}
 if(it.assignment.host&&!option(it,it.assignment.host))draft.placements[id]={host:null,slot:'inventory'};
 draft.edits[id]=it;draft.removed=draft.removed.filter(x=>x!==id);selected=id;save();$('editor').close();render();notify('Draft evidence saved')
}
async function refresh(){try{const r=await fetch('/api/compute-puzzle/telemetry',{cache:'no-store'});if(!r.ok)throw Error();telemetry=await r.json()}catch{telemetry=null}renderSummary()}
render();refresh();setInterval(refresh,10000);
