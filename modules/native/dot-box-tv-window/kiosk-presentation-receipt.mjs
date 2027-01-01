// Exact owned controller page metadata only. Does not inspect arbitrary websites,
// capture media, change browser navigation, permissions or renderer content.
import {writeFile,rename,unlink} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
export function startKioskPresentationReceipt({page,getMode,filename,clock=Date.now,intervalMs=250,onReceipt=()=>{}}){
 let stopped=false,busy=false,generation=0,lastWrite=0,lastSignature='',writing=null,pendingWrite=null;
 // A sharing violation can reject the atomic rename on Windows while an
 // existing reader holds the destination. Keep the committed receipt intact,
 // remove only this attempt's temp, and retry at the normal next heartbeat.
 async function drain(){while(pendingWrite){const r=pendingWrite;pendingWrite=null;const temp=filename+'.'+randomUUID()+'.tmp';try{await writeFile(temp,JSON.stringify(r));await rename(temp,filename)}catch{try{await unlink(temp)}catch{}}}}
 function kick(){if(!writing&&pendingWrite)writing=drain().finally(()=>{writing=null;if(pendingWrite)kick()})}
 async function settled(){while(writing)await writing}
 function queue(p,force=false){const sig=JSON.stringify(p),at=clock();if(!force&&sig===lastSignature&&at-lastWrite<1000)return;lastSignature=sig;lastWrite=at;
 const receipt={...p,observedAt:at};onReceipt(receipt);
 if(filename){pendingWrite=receipt;kick()}
 }
 const fallback=(mode='unknown')=>({mode:['foreground','browser','intercom'].includes(mode)?mode:'unknown',unified:false});
 async function sample(){if(stopped||busy)return;busy=true;const g=generation;let p=fallback();try{
 const mode=getMode(),url=page.url(),isUnified=url==='http://127.0.0.1:18776/'||url==='http://127.0.0.1:18776';
 if(mode==='background'&&isUnified){
  const v=await page.evaluate(()=>{if(location.origin!=='http://127.0.0.1:18776'||location.pathname!=='/')return null;const f=document.getElementById('view'),d=f?.contentDocument;
  const declared=document.documentElement.dataset.mode??null;const framePath=f?.getAttribute('src')??null;
  const childPath=d?.location?.pathname??null;const routeMode={'/music':'music','/art2d':'2d','/art3d':'3d','/artsim':'sim','/artslide':'slide','/foreground':'foreground'}[childPath]??null;
  const mode=routeMode&&(!declared||declared===routeMode)?routeMode:null;
  const rendered=mode==='music'&&framePath==='/music'&&childPath==='/music'&&Number(d.documentElement.dataset.frames)>0;
  return {mode,framePath,rendered}});
  const m=['music','2d','3d','sim','slide','foreground'].includes(v?.mode)?v.mode:'unknown';p={mode:m,unified:true,framePath:m==='music'&&v.framePath==='/music'?'/music':null,rendered:v.rendered===true};
 }else p=fallback(mode);
 }catch{}finally{busy=false;if(!stopped&&g===generation)queue(p)}}
 const nav=()=>{generation++;queue(fallback(getMode()),true);void sample()};
 page.on('framenavigated',nav);const timer=setInterval(sample,intervalMs);timer.unref?.();void sample();
 return {close(){if(stopped)return;stopped=true;generation++;clearInterval(timer);page.off('framenavigated',nav);queue(fallback(),true);return settled()}};
}

