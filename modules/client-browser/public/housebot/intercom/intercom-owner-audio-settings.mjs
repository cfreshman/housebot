// Existing Settings pane only. Persist through the already paired owner
// request transport; do not read or keep a separate browser preference.
import {mountHostViewSettings} from './host-view-settings.mjs';
export function mountIntercomAudioSettings(root,{request}){
 const panel=document.createElement('section');panel.className='panel';panel.setAttribute('aria-label','Intercom audio preferences');
 const h=document.createElement('h2'),note=document.createElement('p'),mix=document.createElement('label'),select=document.createElement('select'),status=document.createElement('p');h.textContent='Intercom audio';note.className='muted';note.textContent='Applies to the next call, whether answered by voice, phone or Station.';mix.className='row';select.style.maxWidth='60%';mix.append(document.createTextNode('Room return mix'),select);
 for(const [value,text]of [['call-only','Room ambience'],['all-known','Remove speaker playback']]){const option=document.createElement('option');option.value=value;option.textContent=text;select.append(option)}
 status.className='muted';status.setAttribute('role','status');status.hidden=true;select.disabled=true;panel.append(h,note,mix,status);root.append(panel);
 let closed=false,current=null,confirmed=false,desired=null,revision=0,draining=false;
 const showStatus=text=>{if(!closed){status.textContent=text;status.hidden=!text}};
 const accept=r=>{if(!r?.preferences||!['call-only','all-known'].includes(r.preferences.policy)||typeof r.preferences.denoise!=='boolean')throw Error('Invalid owner preferences');current={...r.preferences};confirmed=true;return r};
 const reflect=()=>{if(!closed&&current)select.value=current.policy};
 // The UI only changes policy. The provider requires its other current value
 // (denoise), which is intentionally not an editable control in this pane.
 // Serialize the exact existing mutation; a newer user choice supersedes any
 // pending intermediate selection, and a late reply never rewinds the control.
 async function drain(){
  if(draining)return;draining=true;
  if(!closed)select.setAttribute('aria-busy','true');
  try{while(desired!==null){const at=revision,wanted=desired;
   try{
    if(!confirmed)accept(await request('intercom.owner.settings.get',{}));
    if(at!==revision)continue;
    if(wanted!==current.policy){const r=accept(await request('intercom.owner.settings.set',{policy:wanted,denoise:current.denoise}));if(r.preferences.policy!==wanted)throw Error('Preference not saved')}
    if(at===revision){desired=null;reflect();showStatus('')}
   }catch{
    // A lost reply does not prove that the provider failed to persist. Re-read
    // the same authoritative preference before reporting failure or retrying.
    confirmed=false;try{accept(await request('intercom.owner.settings.get',{}))}catch{}
    if(at!==revision)continue;
    desired=null;reflect();showStatus(confirmed?(current.policy===wanted?'':'Could not save. Choose again to retry.'):'Could not verify. Choose again to retry.')
   }
  }}finally{draining=false;if(!closed)select.removeAttribute('aria-busy')}
 }
 select.onchange=()=>{if(closed||!current||!['call-only','all-known'].includes(select.value))return;desired=select.value;revision++;showStatus('');void drain()};
 const ready=(async()=>{try{const r=accept(await request('intercom.owner.settings.get',{}));if(!closed){reflect();select.disabled=false;showStatus(r.source==='unreadable'?'Saved settings unreadable; using defaults.':'')}}catch{showStatus('Intercom audio settings unavailable.')}})();
 const hostView=mountHostViewSettings(root,{request});return {ready:Promise.all([ready,hostView.ready]),close(){closed=true;hostView.close();panel.remove()}};
}