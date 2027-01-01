import {mountArchive} from './archive-view.mjs';
import {mountCalls} from './calls-view.mjs';
export function mountHistory(root,options){
 const wrapper=document.createElement('section'),tabs=document.createElement('div'),panes={},mounts={},buttons={};tabs.className='history-tabs';tabs.setAttribute('role','tablist');
 let selected='archive',closed=false,visible=true;try{const saved=localStorage.getItem('hb-owner-history-view');if(['archive','calls'].includes(saved))selected=saved}catch{}
 for(const [id,label] of [['archive','Archive'],['calls','Calls']]){const button=document.createElement('button');button.type='button';button.textContent=label;button.setAttribute('role','tab');button.onclick=()=>select(id);buttons[id]=button;tabs.append(button);const pane=document.createElement('section');pane.className='history-pane';pane.setAttribute('role','tabpanel');pane.hidden=true;panes[id]=pane}
 wrapper.append(tabs,panes.archive,panes.calls);root.append(wrapper);
 function select(id){if(closed||!panes[id])return;for(const key of Object.keys(panes)){if(key!==id)mounts[key]?.hide?.();panes[key].hidden=key!==id;buttons[key].setAttribute('aria-selected',String(key===id))}
  selected=id;try{localStorage.setItem('hb-owner-history-view',id)}catch{}
  if(!mounts[id])mounts[id]=(id==='archive'?mountArchive:mountCalls)(panes[id],options);else if(visible)mounts[id].show?.();return mounts[id]?.ready}
 const ready=Promise.resolve(select(selected));
 return {ready,show(){visible=true;mounts[selected]?.show?.()},hide(){visible=false;mounts[selected]?.hide?.()},refresh(){return mounts[selected]?.refresh?.()},close(){closed=true;for(const m of Object.values(mounts))m.close?.();wrapper.remove()}};
}
