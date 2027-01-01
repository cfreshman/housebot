const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
const icon=name=>{const s=document.createElementNS('http://www.w3.org/2000/svg','svg'),u=document.createElementNS(s.namespaceURI,'use');s.setAttribute('aria-hidden','true');u.setAttribute('href','/icons.svg#'+name);s.append(u);return s};
const valid=x=>x&&typeof x.id==='string'&&/^[a-z0-9][a-z0-9-]{0,79}$/.test(x.id)&&typeof x.label==='string'&&x.label.trim()&&['video','preview'].includes(x.mode)&&x.ready===true;
// Owner RPC permits one in-flight request per connection. Serialize close
// behind an active pull; even a hidden pane mid-open closes the real session.
export function serialOwnerCameraClient(factory){
 const base=factory();let tail=Promise.resolve(),closed=false,session=null;
 function request(op,input){if(closed)return Promise.reject(Error('Camera client closed'));const run=tail.then(async()=>{const out=await base.request(op,input);if(op==='camera.stream.open')session=out.id;if(op==='camera.stream.close')session=null;return out});tail=run.catch(()=>{});return run}
 return {request,close(){if(closed)return;closed=true;void tail.then(async()=>{try{if(session)await base.request('camera.stream.close',{id:session})}catch{}finally{base.close()}})}}
}
export function mountOwnerCameraGallery(root,{newClient,attachCameraStream,attachSampledCamera,compact=false,onCount=()=>{}}){
 const shell=el('section',null,'owner-camera-gallery'),grid=el('div',null,compact?'owner-camera-strip':'owner-camera-grid'),empty=el('p','No cameras are streaming.','owner-camera-empty');
 const dialog=el('dialog',null,'owner-camera-dialog'),head=el('div',null,'owner-camera-dialog-head'),title=el('strong'),close=el('button',null,'icon');close.type='button';close.setAttribute('aria-label','Close camera');close.append(icon('x'));head.append(title,close);const detail=el('div',null,'owner-camera-detail'),detailStatus=el('small');dialog.append(head,detail,detailStatus);shell.append(grid,empty,dialog);root.append(shell);
 let mounted=true,visible=false,expanded=null;const cards=new Map();
 const showStatus=(t,state)=>{t.state.textContent=state;t.state.dataset.state=state.toLowerCase();if(expanded===t)detailStatus.textContent=state;t.placeholder.hidden=state==='Live'||state==='Preview';t.placeholder.lastChild.textContent=state==='Offline'?'Feed unavailable':state==='Tap to play'?'Tap to play':'Connecting';};
 function stop(t){t.generation++;t.handle?.close();t.handle=null;clearTimeout(t.retry);clearTimeout(t.stale);t.retry=t.stale=null;t.video.onplaying=t.video.ontimeupdate=t.video.onwaiting=null;t.image.onload=null;t.video.hidden=true;t.image.hidden=true;showStatus(t,'Connecting')}
 function arm(t,g){clearTimeout(t.stale);t.stale=setTimeout(()=>{if(visible&&t.generation===g&&t.handle){stop(t);showStatus(t,'Offline');t.retry=setTimeout(()=>{t.retry=null;start(t)},2000)}},10000)}
 function start(t){if(!mounted||!visible||document.hidden||t.handle||t.retry||!cards.has(t.data.id))return;const g=++t.generation;showStatus(t,'Connecting');
  const current=()=>mounted&&visible&&t.generation===g;const fail=()=>{if(!current())return;stop(t);showStatus(t,'Offline');t.retry=setTimeout(()=>{t.retry=null;start(t)},2500)};
  if(t.data.mode==='video'){t.video.hidden=false;t.image.hidden=true;t.video.muted=true;t.video.autoplay=true;t.video.playsInline=true;t.video.disableRemotePlayback=true;
    const frame=()=>{if(current()&&t.video.readyState>=2&&t.video.videoWidth&&!t.video.paused){showStatus(t,'Live');arm(t,g)}};
    t.video.onplaying=t.video.ontimeupdate=frame;t.video.onwaiting=()=>{if(current()&&t.state.textContent!=='Live')showStatus(t,'Connecting')};
    t.handle=attachCameraStream(t.video,serialOwnerCameraClient(newClient),t.data.id,text=>{if(!current())return;if(/unavailable|error|ended/i.test(String(text)))fail();else if(t.video.paused&&t.video.readyState>=2)showStatus(t,'Tap to play')});
  }else{t.video.hidden=true;t.image.hidden=true;t.image.onload=()=>{if(current()&&t.image.naturalWidth){showStatus(t,'Preview');arm(t,g)}};t.handle=attachSampledCamera(t.image,serialOwnerCameraClient(newClient),t.data.id,text=>{if(current()&&/unavailable|error/i.test(String(text))&&t.state.textContent!=='Preview')showStatus(t,'Connecting')},{rate:t.data.rate})}
  arm(t,g);
 }
 function make(data){const card=el('button',null,'owner-camera-tile');card.type='button';card.setAttribute('aria-label','Expand '+data.label);const media=el('div',null,'owner-camera-media'),video=el('video'),image=el('img'),placeholder=el('div',null,'owner-camera-placeholder');video.hidden=image.hidden=true;video.setAttribute('aria-label',data.label+' video');image.alt=data.label+' camera preview';placeholder.append(icon('desktop'),el('span','Connecting'));media.append(video,image,placeholder);
 const caption=el('div',null,'owner-camera-caption'),name=el('strong',data.label),state=el('small','Connecting','owner-camera-status');caption.append(name,state,icon('arrows-out'));card.append(media,caption);const t={data,card,media,video,image,placeholder,name,state,generation:0,handle:null,retry:null,stale:null};card.onclick=()=>open(t);return t}
 function open(t){if(!mounted||!cards.has(t.data.id)||dialog.open)return;expanded=t;title.textContent=t.data.label;detail.append(t.media);detailStatus.textContent=t.state.textContent;dialog.showModal();if(t.video.paused)void t.video.play().catch(()=>{})}
 dialog.addEventListener('close',()=>{const t=expanded;expanded=null;if(t&&cards.has(t.data.id))t.card.prepend(t.media)});close.onclick=()=>dialog.close();
 function refresh(rows){if(!mounted)return;const next=new Map((Array.isArray(rows)?rows:[]).filter(valid).map(c=>[c.id,c]));for(const [id,t] of cards){if(!next.has(id)){if(expanded===t)dialog.close();stop(t);t.card.remove();cards.delete(id)}}for(const [id,data] of next){let t=cards.get(id);if(!t){t=make(data);cards.set(id,t);grid.append(t.card)}else{if(t.data.mode!==data.mode)stop(t);t.data=data;t.name.textContent=data.label;t.card.setAttribute('aria-label','Expand '+data.label)}if(visible)start(t)}empty.hidden=cards.size>0;onCount(cards.size)}
 function hide(){visible=false;if(dialog.open)dialog.close();for(const t of cards.values())stop(t)}
 function show(){visible=true;for(const t of cards.values())start(t)}
 return {refresh,show,hide,has:id=>cards.has(id),openById(id){const t=cards.get(id);if(t)open(t)},close(){mounted=false;hide();cards.clear();shell.remove()},count:()=>cards.size};
}
