// Mounted within the authenticated Housebot owner Settings route, not Guest portal.
export function mountGuestOwnerSettings(root,{request,origin=location.origin}){
 const el=(tag,text,cls)=>{const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x};
 const panel=el('section',undefined,'panel');panel.setAttribute('aria-label','Housebot Guest owner invitations');
 const title=el('h2','Housebot Guest'),desc=el('p','Create a named, one-use link to share selected access. The access period starts when you create the link, not when it is accepted.','muted');
 const name=el('input');name.type='text';name.required=true;name.maxLength=96;name.placeholder='Guest name';name.autocomplete='off';
 const redeem=el('input');redeem.type='number';redeem.min='1';redeem.max='1440';redeem.step='1';redeem.value='15';redeem.inputMode='numeric';
 const duration=el('input');duration.type='number';duration.min='0.02';duration.step='any';duration.value='24';duration.inputMode='decimal';
 const preset=el('select');preset.disabled=true;const full=el('option','Full Trust');full.value='full-trust';preset.append(full);
 const field=(label,control)=>{const d=el('div',undefined,'settings-row'),l=el('label',label);l.append(document.createElement('br'),control);d.append(l);return d};
 const allowed=el('ul'),intercom=el('p','','muted'),timing=el('p','','muted'),status=el('p','','muted'),linkBox=el('div'),list=el('div'),create=el('button','Create invitation','settings-row'),refresh=el('button','Refresh invitations','settings-row');
 create.type='button';create.disabled=true;refresh.type='button';status.setAttribute('aria-live','polite');
 const when=t=>Number.isFinite(t)?new Date(t).toLocaleString():'Not recorded (legacy)';
 let closed=false,busy=false,loaded=false,chosen=null;
 function show(msg){if(!closed)status.textContent=msg}
 function updateTiming(){const now=Date.now(),red=Number(redeem.value)*60000,access=Math.round(Number(duration.value)*3600000);timing.textContent=Number.isSafeInteger(red)&&Number.isSafeInteger(access)&&red>0&&access>=red?'Redeem until approximately '+when(now+red)+'. Access ends approximately '+when(now+access)+'.':'Access duration must cover the full redeem window.'}
 function setBusy(on){busy=on;create.disabled=on||!loaded||closed;refresh.disabled=on||closed}
 for(const c of [name,redeem,duration])c.addEventListener('input',updateTiming);updateTiming();
 async function listInvites(){const rows=await request('guest.owner.invitations');if(closed)return;list.replaceChildren();if(!rows.length){list.append(el('p','No invitations yet.','muted'));return}
  for(const g of rows){const d=el('div',undefined,'settings-row');d.append(el('b',g.name||'Legacy invitation'),el('p',g.state+' · Created '+when(g.createdAt)+' · Redeem until '+when(g.redeemExpires)+' · Access ends '+when(g.accessExpires),'muted'));
   if(g.state==='available'||['pending','accepted'].includes(g.state)&&g.grantId){const b=el('button',g.state==='available'?'Cancel invitation':'Revoke access');b.type='button';b.onclick=async()=>{if(busy||closed)return;setBusy(true);try{await request(g.state==='available'?'guest.owner.cancel':'guest.owner.revoke',g.state==='available'?{inviteId:g.inviteId}:{grantId:g.grantId});show(g.state==='available'?'Invitation canceled.':'Access revoked.');await listInvites()}catch{show('Could not update invitation.')}finally{setBusy(false)}};d.append(b)}list.append(d)}
 }
 async function load(){if(busy||closed)return;setBusy(true);try{const items=await request('guest.owner.presets');if(closed)return;chosen=items.find(x=>x.id==='full-trust');if(!chosen)throw Error('Unavailable');allowed.replaceChildren(...chosen.capabilities.map(c=>el('li',c.label)));intercom.textContent=chosen.intercomAvailable?'Room microphone is shared only during an accepted intercom call.':'Intercom is not currently available and will not be granted.';loaded=true;await listInvites();show('')}catch{loaded=false;show('Owner Guest invitations are currently unavailable.')}finally{setBusy(false)}}
 create.onclick=async()=>{if(!loaded||busy||closed)return;const red=Number(redeem.value)*60000,access=Math.round(Number(duration.value)*3600000),label=name.value.trim();
  if(!label||label.length>96||!Number.isSafeInteger(red)||red<60000||red>86400000||!Number.isSafeInteger(access)||access<red){show('Enter a guest name and valid durations.');return}
  setBusy(true);linkBox.replaceChildren();try{const invited=await request('guest.owner.invite',{name:label,preset:preset.value,redeemWindowMs:red,accessDurationMs:access});if(closed)return;
   if(!/^[A-Za-z0-9_-]{43}$/.test(invited.secret||''))throw Error('Invalid invite receipt');
   const link=new URL('/housebot/guest/',origin);link.hash='invite='+invited.secret;
   const output=el('input');output.type='text';output.readOnly=true;output.value=link.href;output.setAttribute('aria-label','One-use invitation link');
   const copy=el('button','Copy one-use link');copy.type='button';copy.onclick=async()=>{try{await navigator.clipboard.writeText(output.value);show('Invitation copied.')}catch{output.focus();output.select();show('Select and copy the invitation link.')}};
   linkBox.append(el('p',invited.name+' · Redeem until '+when(invited.redeemExpires)+' · Access ends '+when(invited.accessExpires),'muted'),output,copy);name.value='';show('Invitation created. Send the link only to its intended guest.');await listInvites();
  }catch{show('Invitation was not confirmed. Refresh the list before creating another.')}finally{setBusy(false)}};
 refresh.onclick=load;
 panel.append(title,desc,field('Name',name),field('Redeem window (minutes)',redeem),field('Access duration (hours from creation)',duration),field('Permission preset',preset),allowed,intercom,timing,create,status,linkBox,el('h3','Invitations'),refresh,list);
 root.append(panel);const ready=load();return {ready,close(){closed=true;linkBox.replaceChildren();create.disabled=true;refresh.disabled=true;}};
}
