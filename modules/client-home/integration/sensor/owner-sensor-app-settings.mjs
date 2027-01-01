// Existing owner sensor inventory is the only target list. These are app preferences, not OS settings.
export function mountSensorAppControls(entry,host,{request,onChange=()=>{}}){
 if(!host?.endpoints?.some(e=>e.kind==='display'))return;
 const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
 const settings=host.appSettings??{},actual=settings.actual,section=el('div',null,'sensor-app-controls');section.style.cssText='display:grid;gap:6px;padding:0 0 10px 12px';
 const wake=el('button',settings.keepAwake===true?'Allow display sleep':'Keep display awake','settings-row');wake.type='button';wake.setAttribute('aria-pressed',String(settings.keepAwake===true));
 const kiosk=el('button',settings.kiosk===false?'Turn Kiosk on':'Turn Kiosk off','settings-row');kiosk.type='button';kiosk.setAttribute('aria-pressed',String(settings.kiosk!==false));
 const reload=el('button','Reload sensor app','settings-row');reload.type='button';
 const label={held:'Wake lock held',hidden:'Display hidden; lock released',released:'Wake lock not held',unsupported:'Screen wake lock unsupported',unavailable:'Wake lock unavailable','not-requested':'Display sleep allowed'};
 const status=el('small',actual?`${actual.revision===settings.revision&&actual.keepAwake===settings.keepAwake&&actual.kiosk===settings.kiosk?'Reported':'Settings pending · last reported'}: ${label[actual.wakeState]??'Wake status unavailable'} · ${new Date(actual.observedAt).toLocaleTimeString([],{hour:'numeric',minute:'2-digit'})}`:'No app setting receipt yet','muted');status.setAttribute('role','status');
 const reloadStatus=el('small',host.reload?`Reload ${host.reload.state}`:'','muted');reloadStatus.setAttribute('role','status');
 async function change(button,patch){button.disabled=true;try{await request('sensor.names.settings.set',{hostId:host.id,patch});status.textContent='Preference saved. Waiting for sensor receipt.';onChange()}catch{status.textContent='Setting could not be updated. Check sensor connection.'}finally{button.disabled=false}}
 wake.onclick=()=>void change(wake,{keepAwake:settings.keepAwake!==true});kiosk.onclick=()=>void change(kiosk,{kiosk:settings.kiosk===false});
 reload.onclick=async()=>{reload.disabled=true;try{await request('sensor.names.settings.reload',{hostId:host.id});reloadStatus.textContent='Reload requested. Waiting for reconnect.';onChange()}catch{reloadStatus.textContent='Reload not confirmed. Check the sensor connection.'}finally{reload.disabled=false}};
 section.append(wake,status,kiosk,reload,reloadStatus);entry.append(section);
}
