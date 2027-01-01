// Reviewed 253→254 owner/shared-room follow-up. No runtime or private deployment state.
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
const digest=s=>createHash('sha256').update(s).digest('hex');
export const ownerWorkspace='#1B142D';
const old='2027.01.01.253',next='2027.01.01.254';
const one=(s,a,b)=>{if(s.split(a).length!==2)throw Error('Review exact map recovery point '+a.slice(0,60));return s.replace(a,()=>b)};
export function verifyMapPreimage(s,expected){if(digest(s)!==expected)throw Error('Review exact 253 preimage');return s}
export function mapRecoveryShared(s){
 s=verifyMapPreimage(s,'3a97937bbdd7c27995ba5d0345ea571b6b955f82e19bf2a548ca7c2283b7f052');
 s=one(s,'guest-media.mjs?v=guest-roomview1','guest-media.mjs?v='+next);
 s=one(s,'shared-room-camera.css?v='+old,'shared-room-camera.css?v='+next);
 s=one(s,'function markTile(t,text,playing=false){','function cameraPresence(t,playing=false){t.button.dataset.sourceState=t.intentionallyOff||t.publishing===false?"offline":t.publishing===true||playing?"online":"unknown"}\nfunction markTile(t,text,playing=false){cameraPresence(t,playing);');
 return one(s,"if(typeof receipt.publishing==='boolean')t.publishing=receipt.publishing;if(t.intentionallyOff)","if(typeof receipt.publishing==='boolean')t.publishing=receipt.publishing;cameraPresence(t);if(t.intentionallyOff)");
}
export function mapRecoveryCSS(s){
 verifyMapPreimage(s,'3fed811fc316d19ed635a847d4209b4c7695f2e917cbfec833ad4b961517b78c');
 return s+'\n/* Source presence is independent of decoder playback. */\n:host .hb-feeds .camera[data-source-state=online] .caption small {background:var(--status-good);border:0;width:7px;height:7px;animation:none}\n:host .hb-feeds .camera[data-source-state=offline] .caption small {background:var(--status-bad);border:0;width:7px;height:7px;animation:none}\n:host .hb-feeds .camera[data-source-state=unknown] .caption small {background:var(--muted);border:0;width:7px;height:7px;animation:none}\n';
}
export const mapRecoveryImport=s=>one(s,'shared-room-camera.mjs?v='+old,'shared-room-camera.mjs?v='+next);
export const mapRecoveryEntry=(s,asset)=>one(s,asset+'?v='+old,asset+'?v='+next);
export function mapRecoveryOwnerHTML(s,asset){
 return one(one(mapRecoveryEntry(s,asset),'html:root,html body{background-color:#130D21!important;color-scheme:dark}','html:root{--workspace:'+ownerWorkspace+'}html:root,html body{background-color:var(--workspace)!important;color-scheme:dark}'),'content="#130D21"','content="'+ownerWorkspace+'"');
}
export function mapRecoveryOwnerManifest(s){
 const m=JSON.parse(s);if(m.theme_color!=='#130D21'||m.background_color!=='#130D21')throw Error('Review owner manifest palette');
 return s.replaceAll('#130D21',ownerWorkspace);
}
export function mapRecoveryMedia(s){
 verifyMapPreimage(s,'f6816de0c8ee82c3649258e65992346155a4a8d6731f470d9df4dc27cbfc5bff');
 const value=readFileSync(new URL('./ui-releases/254/guest-media.mjs',import.meta.url),'utf8');
 if(digest(value)!=='9aa183654da559b304543c03810ca86b07e0969b69171fb7b03d8bdac2d33573')throw Error('Reviewed media source changed');
 return value;
}
export const mapRecoveryVersion=s=>one(s,old,next);
export const mapRecoveryWorker=s=>one(s,'th-shell-new-host-253','th-shell-new-host-254');
