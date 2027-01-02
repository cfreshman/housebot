import {readFileSync,writeFileSync,realpathSync,lstatSync,mkdirSync,copyFileSync,constants,chmodSync,chownSync,renameSync,existsSync,unlinkSync} from 'node:fs';
import {createHash,randomUUID} from 'node:crypto';
import {resolve,join,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
const files=['public/app.mjs','shell.html','public/worker.js','public/release.json'];
const format=/^\d{4}\.\d{2}\.\d{2}\.\d+$/;
const app=/\bconst release=(['"])([\d.]+)\1/;
const shell=/(\bsrc=["']\/app\.mjs\?v=)([\d.]+)(["'])/;
const worker=/\b(?:var|const|let) cache\s*=\s*(['"])th-shell-(\d+)\1/;
const once=(s,re,label)=>{const matches=[...s.matchAll(new RegExp(re.source,'g'))];if(matches.length!==1)throw Error(label+' requires exactly one version stamp; found '+matches.length);return matches[0]};
export function inspectStaticRelease(data){const marker=JSON.parse(data['public/release.json']).version;if(!format.test(marker))throw Error('Invalid marker version');const found={marker,app:once(data['public/app.mjs'],app,'app.mjs release literal')[2],shell:once(data['shell.html'],shell,'shell app URL')[2],worker:once(data['public/worker.js'],worker,'compiled worker namespace')[2]};if(found.app!==marker||found.shell!==marker||found.worker!==marker.split('.').at(-1))throw Error('Release disagreement: '+JSON.stringify(found));return found}
export function stampStaticRelease(data,version){if(!format.test(version))throw Error('Invalid release version');const a=once(data['public/app.mjs'],app,'app.mjs release literal'),s=once(data['shell.html'],shell,'shell app URL'),w=once(data['public/worker.js'],worker,'compiled worker namespace');const next={...data,'public/app.mjs':data['public/app.mjs'].replace(app,(_,q)=>'const release='+q+version+q),'shell.html':data['shell.html'].replace(shell,(_,p,v,q)=>p+version+q),'public/worker.js':data['public/worker.js'].replace(worker,(_,q)=>w[0].replace(/th-shell-\d+/,'th-shell-'+version.split('.').at(-1))),'public/release.json':JSON.stringify({version})+'\n'};inspectStaticRelease(next);return next}
const readSite=site=>Object.fromEntries(files.map(f=>[f,readFileSync(join(site,f),'utf8')]));
export async function verifyStaticRelease(origin,expected){const data={};for(const f of files){const url=new URL(f==='shell.html'?'/':'/'+f.slice(7),origin);url.searchParams.set('release-preflight',Date.now());const r=await fetch(url,{cache:'no-store',redirect:'error',signal:AbortSignal.timeout(15000)});if(!r.ok)throw Error(f+' HTTP '+r.status);data[f]=await r.text()}const status=inspectStaticRelease(data);if(expected&&status.marker!==expected)throw Error('Expected '+expected+' but actual '+status.marker);return status}
// Exact vendor-independent static overlay installer. Payload contains only public assets.
export function installStaticRelease({stage,root,mode='check',scope='full',manifestSha=null}){
 stage=resolve(stage);root=resolve(root);if(!['check','activate','restore'].includes(mode))throw Error('Invalid install mode');
 const manifest=readFileSync(join(stage,'static-manifest.json')),rows=JSON.parse(manifest),names=Array.isArray(rows)?rows.map(r=>r.target):[];
 if(!Array.isArray(rows)||!rows.length||new Set(names).size!==names.length)throw Error('Invalid static manifest scope');
 if(!['full','housebot-existing'].includes(scope))throw Error('Unknown static release scope');
 const scoped=scope==='housebot-existing';
 if(scoped){
  if(!/^[a-f0-9]{64}$/.test(manifestSha||'')||createHash('sha256').update(manifest).digest('hex')!==manifestSha)throw Error('Scoped manifest sha mismatch');
  if(rows.some(r=>!r.target.startsWith('site/public/housebot/')||r.before===null))throw Error('Scoped Housebot release requires existing Housebot assets only');
 }else if(files.some(f=>!names.includes('site/'+f)))throw Error('Static manifest must include each release stamp once');
 const valid=/^site\/(?:shell\.html|public\/(?:[\w.-]+\/)*[\w.-]+)$/;
 const hex=/^[a-f0-9]{64}$/;for(const row of rows)if(!valid.test(row.target)||row.target.split('/').some(p=>p==='.'||p==='..')||(row.before!==null&&!hex.test(row.before))||!hex.test(row.after))throw Error('Unsafe static manifest item');
 const hash=f=>createHash('sha256').update(readFileSync(f)).digest('hex');
 const safe=(base,name,missing=false)=>{const file=join(base,name);if(realpathSync(dirname(file))!==dirname(file))throw Error('Unsafe static directory '+name);if(missing&&!existsSync(file)){try{lstatSync(file);throw Error('Unsafe static link '+name)}catch(e){if(e.code!=='ENOENT')throw e}return null}if(realpathSync(file)!==file||!lstatSync(file).isFile()||lstatSync(file).isSymbolicLink())throw Error('Unsafe or missing static file '+name);return file};const digest=(base,name,expected)=>{const f=safe(base,name,expected===null);return f?hash(f):null};
 const restoring=mode==='restore',payload=join(stage,restoring?'rollback':'static-payload'),ordered=rows.filter(r=>r.target!=='site/public/release.json').concat(rows.filter(r=>r.target==='site/public/release.json'));
 for(const row of rows){if(digest(root,row.target,row[restoring?'after':'before'])!==row[restoring?'after':'before']||(row[restoring?'before':'after']!==null&&digest(payload,row.target,row[restoring?'before':'after'])!==row[restoring?'before':'after']))throw Error('Static CAS mismatch '+row.target)}
 // Before normal activation, the actual outgoing release must be coherent.
 // A rollback may restore known pre-existing damage; do not claim it is healthy.
 const stampState=()=>({versions:inspectStaticRelease(readSite(join(root,'site'))),hashes:files.map(f=>hash(safe(root,'site/'+f)))});const stable=scoped?stampState():null;if(!scoped&&!restoring)inspectStaticRelease(readSite(join(payload,'site')));
 if(mode==='check')return {mode,files:names.length};
 const backup=join(stage,'rollback');
 if(!restoring){mkdirSync(backup);for(const row of rows){if(row.before===null)continue;const dest=join(backup,row.target);mkdirSync(dirname(dest),{recursive:true});copyFileSync(safe(root,row.target),dest,constants.COPYFILE_EXCL);if(hash(dest)!==row.before)throw Error('Backup verification failed '+row.target)}}
 const swap=(from,to)=>{const st=existsSync(to)?lstatSync(to):lstatSync(dirname(to)),tmp=to+'.static-release-'+randomUUID();copyFileSync(from,tmp,constants.COPYFILE_EXCL);chmodSync(tmp,existsSync(to)?st.mode&0o777:0o644);if(process.getuid?.()===0)chownSync(tmp,st.uid,st.gid);renameSync(tmp,to)};
 const apply=(row,from,want)=>{const current=safe(root,row.target,true),to=join(root,row.target);if(want===null){if(current)unlinkSync(current)}else swap(safe(from,row.target),to);if(digest(root,row.target,want)!==want)throw Error('Static activation hash mismatch '+row.target)};const changed=[];
 try{for(const row of ordered){changed.push(row);apply(row,payload,row[restoring?'before':'after'])}if(scoped){const after=stampState();if(JSON.stringify(after)!==JSON.stringify(stable))throw Error('Unrelated release stamps changed')}else if(!restoring)inspectStaticRelease(readSite(join(root,'site')))}
 catch(e){const reverse=restoring?join(stage,'static-payload'):backup;for(const row of changed.filter(r=>r.target!=='site/public/release.json').concat(changed.filter(r=>r.target==='site/public/release.json')))apply(row,reverse,row[restoring?'after':'before']);throw e}
 return {mode,files:names.length};
}


if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){const [op,arg,version,option,digest]=process.argv.slice(2);if(op==='check'){console.log(JSON.stringify(inspectStaticRelease(readSite(resolve(arg)))))}else if(op==='stamp'){const site=resolve(arg),data=readSite(site);if(option!=='--repair-inconsistent-base')inspectStaticRelease(data);const next=stampStaticRelease(data,version);for(const f of files)writeFileSync(join(site,f),next[f]);console.log(JSON.stringify(inspectStaticRelease(readSite(site))))}else if(op==='install'){console.log(JSON.stringify(installStaticRelease({stage:arg,root:version,mode:option||'check'})))}else if(op==='install-housebot-scoped'){console.log(JSON.stringify(installStaticRelease({stage:arg,root:version,mode:option||'check',scope:'housebot-existing',manifestSha:digest})))}else if(op==='verify'){console.log(JSON.stringify(await verifyStaticRelease(arg,version)))}else throw Error('Usage: static-release.mjs check SITE | stamp SITE VERSION [--repair-inconsistent-base] | verify ORIGIN [VERSION] | install STAGE ROOT check|activate|restore | install-housebot-scoped STAGE ROOT check|activate|restore MANIFEST_SHA')}

