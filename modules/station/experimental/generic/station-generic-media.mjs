function mediaArtReference(source,metadataState,art,state){

 if(typeof art!=='string'||art.length>1200||/[\x00-\x20\x7f\\]/.test(art)||!/^https?:\/\//i.test(art))return null

 if(source==='webcast'&&metadataState!=='aligned'&&!(metadataState==='broadcast-current'&&['paused','stopped'].includes(state)))return null

 try{const u=new URL(art);return ['http:','https:'].includes(u.protocol)&&u.hostname&&!u.username&&!u.password?art:null}catch{return null}

}

// Keep a previously loaded cover only for one bounded transition window.

function createAlbumArtGrace({getCover,getEmpty,makeImage,delay=setTimeout,cancelDelay=clearTimeout}){

 let source=null,wanted=undefined,shown=null,pending=null,timer=null;

 const stopTimer=()=>{if(timer!==null){cancelDelay(timer);timer=null}};

 function drop(){const cover=getCover();cover.hidden=true;getEmpty().hidden=false;cover.removeAttribute('src');shown=null}

 function cancelPending(){if(pending){pending.onload=null;pending.onerror=null;pending.removeAttribute('src');pending=null}}

 function update(key,url){

  // A known source/station change never carries over someone else's artwork.

  if(key!==null&&source!==key){stopTimer();cancelPending();drop();source=key;wanted=undefined}

  if(url===wanted)return;

  wanted=url;cancelPending();

  if(url&&url===shown){stopTimer();return}

  if(shown&&timer===null){timer=delay(()=>{timer=null;drop()},3000)}

  if(!url)return;

  const next=makeImage();pending=next;

  next.onload=()=>{

   if(pending!==next||wanted!==url||!(next.naturalWidth>0))return;

   pending=null;next.onload=null;next.onerror=null;stopTimer();

   const cover=getCover();next.id=cover.id;next.alt=cover.alt;next.hidden=false;

   // The actual loaded element becomes visible; no second image request/flicker.

   cover.replaceWith(next);getEmpty().hidden=true;shown=url;

  };

  next.onerror=()=>{if(pending===next){pending=null;next.onload=null;next.onerror=null}}

  next.src=url;

 }

 return {update};

}


export{mediaArtReference,createAlbumArtGrace};
