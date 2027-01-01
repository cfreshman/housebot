// Exact verified QR290 follow-up. Existing static stamp logic owns shell/app/worker/release markers.
import {readFileSync,writeFileSync} from 'node:fs'
import {join} from 'node:path'
import {createHash} from 'node:crypto'
const sha=x=>createHash('sha256').update(x).digest('hex')
export function applyOwnerQr290(root,base,site,brand){
 const spec=JSON.parse(readFileSync(join(root,'tools/ui-releases/290/owner-qr-patches.json'),'utf8'));const old='2027.01.01.289',next='2027.01.01.290';
 const read=p=>readFileSync(p,'utf8');const one=(s,a,b)=>{if(s.split(a).length!==2)throw Error('Review owner QR source anchor');return s.replace(a,()=>b)};
 const put=(key,value)=>{writeFileSync(join(site,key),value);brand.push(key)};
 for(const [key,row] of Object.entries(spec.expected)){if(row.before!==null&&sha(readFileSync(join(base,key)))!==row.before)throw Error('Review QR release prior '+key)}
 for(const [key,patches] of Object.entries(spec.patches)){
  let s=read(join(base,key));for(const [a,b] of patches)s=one(s,a,b);if(key==='public/harness-app.mjs')s=one(s,old,next);put(key,s)
 }
 const precache=s=>{const a='  assets.push("/ingress-safety.mjs", "/dot-rococo-avatar.jpg");';return one(s,a,a+'\n  assets.push("/housebot-owner-qr.mjs", "/shared-harness-workspace.mjs");')};
 put('public/worker.js',precache(read(join(base,'public/worker.js'))));
 put('public/host-layout-worker.js',precache(one(read(join(base,'public/host-layout-worker.js')),'th-shell-new-host-289','th-shell-new-host-290')));
 for(const key of ['public/harness-new-shell.html','public/housebot/index.html','public/housebot/root.html']){
  const s=read(join(base,key));if(!s.includes(old))throw Error('Review QR shell generation');put(key,s.replaceAll(old,next));
 }
 for(const [key,file] of [['public/housebot-owner-qr.mjs','packages/enrollment/owner-qr.mjs'],['public/shared-harness-workspace.mjs','modules/client-harness/shared-harness-workspace.mjs']]){const b=readFileSync(join(root,file));if(sha(b)!==spec.expected[key].after)throw Error('Review QR module');writeFileSync(join(site,key),b,{flag:'wx'});brand.push(key)}
 return spec.expected;
}
export function verifyOwnerQr290(site,expected){for(const [key,r] of Object.entries(expected))if(sha(readFileSync(join(site,key)))!==r.after)throw Error('Review QR release post '+key)}
