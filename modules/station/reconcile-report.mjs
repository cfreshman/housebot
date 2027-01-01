// Read-only Station source/install reconciliation report. Does not acquire the
// deploy lock, adopt drift, copy assets, restart processes, or read media/state.
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {readFile,lstat,readdir} from 'node:fs/promises';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {join} from 'node:path';
const root=fileURLToPath(new URL('../',import.meta.url));
const allowed=/^[a-zA-Z0-9][a-zA-Z0-9_-]*\.(?:html|css|js|mjs|frag|vert|svg|txt)$/;
const sha=b=>createHash('sha256').update(b).digest('hex');
const normal=b=>b.toString('utf8').replaceAll('\r\n','\n').trimEnd();
export function compareStationSources(canonical,installed){
 const exact=[],formatOnly=[],changed=[],missing=[],additional=[];
 for(const [name,a] of canonical){
  const b=installed.get(name);if(!b){missing.push(name);continue}
  const expected=sha(a),actual=sha(b);
  if(expected===actual)exact.push(name);
  else (normal(a)===normal(b)?formatOnly:changed).push({name,expected,actual});
 }
 for(const [name] of installed)if(!canonical.has(name))additional.push(name);
 return {canonicalCount:canonical.size,installedCount:installed.size,exact,formatOnly,changed,missing,additional};
}
async function plain(file){const s=await lstat(file);if(!s.isFile()||s.isSymbolicLink())throw Error('Not a regular Station source asset');return readFile(file)}
export async function reportStationSources(repo=root){
 const git=(...args)=>execFileSync('git',args,{cwd:repo,windowsHide:true,maxBuffer:8000000});
 const commit=git('rev-parse','HEAD').toString().trim();if(!/^[a-f0-9]{40}$/.test(commit))throw Error('Expected a Git commit');
 const canonical=new Map(),installed=new Map(),runtime=join(repo,'work','station-experimental');
 const ls=git('ls-tree','-z',commit+':Station/experimental').toString().split('\0').filter(Boolean);
 for(const line of ls){const [meta,name]=line.split('\t');if(allowed.test(name)&&/^100(?:644|755) blob /.test(meta))canonical.set(name,git('show',commit+':Station/experimental/'+name))}
 for(const e of await readdir(runtime,{withFileTypes:true}))if(e.isFile()&&allowed.test(e.name))installed.set(e.name,await plain(join(runtime,e.name)));
 let baseline=null,baselineChanged=[];
 try{const b=JSON.parse(await plain(join(repo,'work','station-deploy','current.json')));if(/^[a-f0-9]{40}$/.test(b.commit)&&b.files&&typeof b.files==='object'){baseline=b.commit;for(const [name,expected] of Object.entries(b.files))if(allowed.test(name)&&(!installed.has(name)||sha(installed.get(name))!==expected))baselineChanged.push(name)}}catch(e){if(e.code!=='ENOENT')throw e}
 return {commit,baseline,baselineChanged,...compareStationSources(canonical,installed)};
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href)try{console.log(JSON.stringify(await reportStationSources(),null,2))}catch(e){console.error(e.message);process.exitCode=1}
