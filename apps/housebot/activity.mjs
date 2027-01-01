import {esc,ib,btn} from '../../packages/ui/components.mjs'
// Original housebot series ranges and coverage interpretation. The provider's
// numeric samples remain authoritative, including gaps in coverage.
const periods=[[7,'Week','day'],[30,'Month','week'],[365,'Year','month']]
function seriesOptions(eventTypes,selected){
 return eventTypes.map(t=>`<option value="${esc(t.type)}" ${selected===t.type?'selected':''}>${esc(t.label||t.type)}</option>`).join('')
}
export async function activity(ctx){
 const state=ctx.activity??={days:7,event:null}
 const period=periods.find(([n])=>n===state.days)
 const read=input=>ctx.read('stats',input)
 const end=Date.now()
 const range={start:new Date(end-state.days*86400000).toISOString(),end:new Date(end).toISOString()}
 const taxonomy=(await read({kind:'taxonomy',...range})).taxonomy
 const category=taxonomy.find(t=>t.type===state.event)??taxonomy[0]
 if(!category)return {title:'Activity',eyebrow:'Station',html:'<p>No registered event types.</p>'}
 state.event=category.type
 const response=await read({kind:'series',...range,event:state.event,bucket:period[2]})
 const bins=response.bins
 const total=bins.reduce((n,b)=>n+(b.confirmedCount||0),0)
 const covered=bins.some(b=>b.coverageSampleCount>0)
 const max=Math.max(1,...bins.map(b=>b.confirmedCount||0))
 const label=b=>b.coverageSampleCount>0?String(b.confirmedCount??0):'Unmeasured'
 return {title:'Activity',eyebrow:'Station · '+(response.timezone||'Reporting time'),tools:ib('reload','Refresh activity','rotate'),
 html:`<div class="dual"><section class="stack"><label>Observation<select id="eventType">${seriesOptions(taxonomy,state.event)}</select></label>
 <label>Range<select id="period">${periods.map(([n,title])=>`<option value="${n}" ${n===state.days?'selected':''}>${title}</option>`).join('')}</select></label>
 <p class="small">${esc(category.meaning)}</p>
 <h2>Confirmed observations · ${covered?total:'Unmeasured'}</h2>
 <div class="chart">${bins.map(b=>`<i class="${b.coverageSampleCount>0?'':'unknown'}" title="${esc(b.label)} · ${label(b)}" style="height:${Math.max(3,(b.confirmedCount||0)/max*100)}%"></i>`).join('')}</div>
 <small>Counts reflect observed intervals. Gaps leave activity unknown.</small>
 ${btn('records','View recent reports','clock')}
 <div id="records"></div></section>
 <section class="section"><h2>Coverage</h2>${bins.map(b=>`<div class="spread metric"><span>${esc(b.label)}</span>
  <strong>${label(b)} · ${esc(b.coverageStatus||'unknown')}</strong></div>`).join('')}</section></div>`,
 mount(root){
  const swap=()=>{state.days=Number(root.querySelector('#period').value);state.event=root.querySelector('#eventType').value;ctx.refresh()}
  root.querySelector('#period').onchange=swap
  root.querySelector('#eventType').onchange=swap
  const show=root.querySelector('[data-do=records]'),records=root.querySelector('#records')
  show.onclick=async e=>{
    e.stopPropagation()
    show.disabled=true
    try{
     const r=await read({kind:'events',...range,event:category.type,limit:30})
     records.innerHTML=`<h2>Recent reports · ${r.events.length} of ${r.total}</h2>`+r.events.map(v=>`<div class="spread metric">
       <span>${esc(v.status||'Recorded')}</span><strong>${esc(new Date(v.observedAt||v.startAt).toLocaleString())}</strong></div>`).join('')
    }catch{records.textContent='Report history unavailable.'}finally{show.disabled=false}
  }
 }}
}
