// Existing numeric Kiosk features, without PCM, media metadata or assets.
export const KIOSK_DATA_TYPE='kiosk-data';
export const MUSIC_RENDERER='kiosk.music.v1';
export const MODES=Object.freeze({
 music:{renderer:MUSIC_RENDERER,latencySensitive:true,delivery:'local'},
 '2d':{renderer:null,latencySensitive:false,delivery:'stream'},
 '3d':{renderer:null,latencySensitive:false,delivery:'stream'},
 sim:{renderer:null,latencySensitive:false,delivery:'stream'},
 slide:{renderer:null,latencySensitive:false,delivery:'stream'},
 foreground:{renderer:null,latencySensitive:false,delivery:'stream'},
 browser:{renderer:null,latencySensitive:false,delivery:'stream'},
 intercom:{renderer:null,latencySensitive:true,delivery:'stream'},
 unknown:{renderer:null,latencySensitive:false,delivery:'stream'}
});
const finite=(x,min,max)=>Number.isFinite(x)&&x>=min&&x<=max;
export function cleanMusicFeatures(f){
 if(typeof f?.playing!=='boolean'||!Array.isArray(f.bands)||f.bands.length!==6||!f.bands.every(x=>finite(x,0,1)))return null;
 const v={playing:f.playing,bands:f.playing?[...f.bands]:[0,0,0,0,0,0]};
 if(Number.isSafeInteger(f.seq)&&f.seq>=0&&Number.isSafeInteger(f.sampleAt)&&f.sampleAt>0){v.seq=f.seq;v.sampleAt=f.sampleAt}
 if(['spotify','webcast','radio'].includes(f.source))v.source=f.source;
 if(f.playing&&finite(f.visual?.rms,0,1)){v.visual={rms:f.visual.rms};if(finite(f.visual.centroid,0,5))v.visual.centroid=f.visual.centroid}
 return v
}
export function cleanPresentation(p,now=Date.now()){
 if(!p||!Number.isSafeInteger(p.observedAt)||now-p.observedAt<0||now-p.observedAt>2500)return {mode:'unknown'};
 if(p.mode==='music')return p.unified===true&&p.framePath==='/music'&&p.rendered===true?{mode:'music'}:{mode:'unknown'};
 return {mode:Object.hasOwn(MODES,p.mode)?p.mode:'unknown'}
}
export function validDataPacket(p,sourceId){
 return p?.ok===true&&p.type===KIOSK_DATA_TYPE&&p.sourceId===sourceId&&typeof p.epoch==='string'&&Number.isSafeInteger(p.sequence)&&p.sequence>=0&&Object.hasOwn(MODES,p.mode)&&typeof p.observedAt==='number'&&typeof p.serverNow==='number'&&p.renderer===(p.data?MODES[p.mode].renderer:null)&&(!p.data||p.renderer===MUSIC_RENDERER&&!!cleanMusicFeatures(p.data));
}

