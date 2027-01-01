// Existing Settings pane only. Persist through the already paired owner
// request transport; do not read or keep a separate browser preference.
import {mountHostViewSettings} from './host-view-settings.mjs';
export function mountIntercomAudioSettings(root,{request}){
 const panel=document.createElement('section');panel.className='panel';panel.setAttribute('aria-label','Intercom audio preferences');
 const h=document.createElement('h2'),note=document.createElement('p'),mix=document.createElement('label'),select=document.createElement('select'),ambient=document.createElement('label'),check=document.createElement('input'),status=document.createElement('p'),save=document.createElement('button');h.textContent='Intercom audio';note.className='muted';note.textContent='Applies to the next call, whether answered by voice, phone or Station.';mix.className='row';select.style.maxWidth='60%';mix.append(document.createTextNode('Room return mix'),select);
 for(const [value,text]of [['call-only','Room ambience'],['all-known','Remove speaker playback']]){const option=document.createElement('option');option.value=value;option.textContent=text;select.append(option)}
 ambient.className='row';check.type='checkbox';ambient.append(document.createTextNode('Ambient noise reduction'),check);save.textContent='Save';status.className='muted';status.setAttribute('role','status');select.disabled=check.disabled=save.disabled=true;panel.append(h,note,mix,save,status);root.append(panel);
 let closed=false,current=null,busy=false;const choice=()=>({policy:select.value,denoise:check.checked});
 const update=()=>{const v=choice();save.disabled=busy||!current||v.policy===current.policy&&v.denoise===current.denoise};
 const show=r=>{if(!r?.preferences||!['call-only','all-known'].includes(r.preferences.policy)||typeof r.preferences.denoise!=='boolean')throw Error('Invalid owner preferences');current={...r.preferences};select.value=current.policy;check.checked=current.denoise;select.disabled=check.disabled=false;status.textContent=r.source==='unreadable'?'Saved settings unreadable; using defaults.':'';update()};
 select.onchange=check.onchange=update;
 save.onclick=async()=>{if(closed||busy||!current)return;busy=true;select.disabled=check.disabled=true;update();try{const r=await request('intercom.owner.settings.set',choice());if(!closed){show(r);status.textContent='Saved.'}}catch{if(!closed)status.textContent='Unable to save. Try again.'}finally{if(!closed){busy=false;select.disabled=check.disabled=false;update()}}};
 const ready=(async()=>{try{const r=await request('intercom.owner.settings.get',{});if(!closed)show(r)}catch{if(!closed)status.textContent='Intercom audio settings unavailable.'}})();
 const hostView=mountHostViewSettings(root,{request});return {ready:Promise.all([ready,hostView.ready]),close(){closed=true;hostView.close();panel.remove()}};
}