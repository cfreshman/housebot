// Reuse existing Home player and the single Station presenter.
const one=(s,a,b)=>{if(s.split(a).length!==2)throw Error("Review Home summary anchor "+a.slice(0,80));return s.replace(a,()=>b)};
export function homeSummaryJS(s){
 s=one(s,"import {radioUrl,radioRecent} from '/radio-url.mjs';\n","import {radioUrl,radioRecent} from '/radio-url.mjs';\nimport {mountHomeStationSummary,mountHomePacePreference} from './home-station-summary-281.mjs';\n");
 s=one(s," const holder=el('div');holder.innerHTML=HARN_DETAIL;const card=holder.firstElementChild;root.append(card);\n"," const holder=el('div');holder.innerHTML=HARN_DETAIL;const card=holder.firstElementChild;root.append(card);const summary=mountHomeStationSummary(root,{request,active});\n");
 s=one(s," function show(){if(disposed)return;showing=true;store.start();clearInterval(timer);clearInterval(roomTimer);timer=setInterval(position,1000);}\n function hide(){showing=false;store.halt();clearInterval(timer);clearInterval(roomTimer)}\n function close(){disposed=true;hide();unsubscribe();grace.reset()}\n show();return {ready:Promise.resolve(),show,hide,close,async refresh(){await store.refresh()}}\n"," function show(){if(disposed)return;showing=true;store.start();clearInterval(timer);clearInterval(roomTimer);summary.show();timer=setInterval(()=>{position();summary.tick()},1000);}\n function hide(){showing=false;summary.hide();store.halt();clearInterval(timer);clearInterval(roomTimer)}\n function close(){disposed=true;hide();summary.close();unsubscribe();grace.reset()}\n show();return {ready:Promise.resolve(),show,hide,close,async refresh(){await Promise.all([store.refresh(),summary.refresh()])}}\n");
 s=one(s," const wrap=el('section','','home-music-settings');wrap.id='homeMusicSettings';wrap.innerHTML=HARN_SOURCE;root.prepend(wrap);const $=id=>wrap.querySelector('#'+id);\n"," const wrap=el('section','','home-music-settings');wrap.id='homeMusicSettings';wrap.innerHTML=HARN_SOURCE;root.prepend(wrap);mountHomePacePreference(wrap);const $=id=>wrap.querySelector('#'+id);\n");
 return s
}
export const homeSummaryApp=s=>one(s,"./housebot-home-279.mjs","./housebot-home-281.mjs");
export const homeSummaryVersion=s=>one(s,"2027.01.01.280","2027.01.01.281");
export const homeSummaryHTML=s=>homeSummaryVersion(one(s,"/housebot/housebot-home-279.css","/housebot/housebot-home-281.css"));
export const homeSummaryWorker=s=>one(s,"th-shell-new-host-280","th-shell-new-host-281");
