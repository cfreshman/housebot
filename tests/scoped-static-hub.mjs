import assert from 'node:assert/strict';import {mkdtempSync,mkdirSync,writeFileSync,readFileSync,rmSync} from 'node:fs';import {join,dirname} from 'node:path';import {tmpdir} from 'node:os';import {createHash} from 'node:crypto';import {installStaticRelease} from '../modules/desktop/messages/static-release.mjs';
const sha=b=>createHash('sha256').update(b).digest('hex'),d=mkdtempSync(join(tmpdir(),'housebot-static-scope-')),root=join(d,'root'),stage=join(d,'stage');
const put=(p,b)=>{mkdirSync(dirname(p),{recursive:true});writeFileSync(p,b)};
try{
 const stamps={'site/public/app.mjs':"const release='2027.01.01.307';",'site/shell.html':'<script src="/app.mjs?v=2027.01.01.307"></script>','site/public/worker.js':"const cache='th-shell-307';",'site/public/release.json':'{"version":"2027.01.01.307"}'};
 for(const [n,b]of Object.entries(stamps))put(join(root,n),b);
 const names=['shared-room-camera.css','shared-room-camera.mjs','app.mjs','root-app.mjs','index.html','root.html'].map(n=>'site/public/housebot/'+n),rows=names.map((target,i)=>({target,before:sha('old'+i),after:sha('new'+i)}));
 for(let i=0;i<rows.length;i++){put(join(root,rows[i].target),'old'+i);put(join(stage,'static-payload',rows[i].target),'new'+i)}
 const lock=()=>{const b=JSON.stringify(rows);put(join(stage,'static-manifest.json'),b);return sha(b)};
 const manifestSha=lock(),opts={stage,root,scope:'housebot-existing',manifestSha};
 assert.throws(()=>installStaticRelease({stage,root}),/release stamp/);
 assert.throws(()=>installStaticRelease({...opts,manifestSha:'0'.repeat(64)}),/sha mismatch/);
 assert.deepEqual(installStaticRelease(opts),{mode:'check',files:6});
 put(join(root,rows[0].target),'drift');assert.throws(()=>installStaticRelease(opts),/CAS mismatch/);put(join(root,rows[0].target),'old0');
 const original=rows[0].target;rows[0].target='site/public/app.mjs';assert.throws(()=>installStaticRelease({...opts,manifestSha:lock()}),/existing Housebot/);rows[0].target=original;
 rows[0].before=null;assert.throws(()=>installStaticRelease({...opts,manifestSha:lock()}),/existing Housebot/);rows[0].before=sha('old0');assert.equal(lock(),manifestSha);
 assert.equal(installStaticRelease({...opts,mode:'activate'}).files,6);assert(rows.every(r=>sha(readFileSync(join(root,r.target)))===r.after));
 assert.equal(installStaticRelease({...opts,mode:'restore'}).files,6);assert(rows.every(r=>sha(readFileSync(join(root,r.target)))===r.before));
 for(const[n,b]of Object.entries(stamps))assert.equal(readFileSync(join(root,n),'utf8'),b);
 console.log('PASS named hub existing six-file scope, original full-mode refusal, pinned hash, stale CAS, stamp/addition refusal, activation and exact rollback; all global stamps unchanged');
}finally{rmSync(d,{recursive:true,force:true})}