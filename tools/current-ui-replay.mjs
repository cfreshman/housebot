// Reproduce the reviewed static-only releases from exact prior files. No live deployment.
// This reproduces the installed owner theme (299); the fresh owner client still lacks
// the shared solar theme mount. Station and historical deployed assets are covered here.
import {readFileSync,writeFileSync,mkdirSync,existsSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {join,resolve,dirname} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
const root=fileURLToPath(new URL('../',import.meta.url));
const sha=bytes=>createHash('sha256').update(bytes).digest('hex');
const releases=new Map([[297,['hub']],[298,['hub']],[299,['hub']],[300,['hub','guest']],[302,['hub','guest']],[303,['hub','guest']],[304,['hub','guest']],[305,['guest']],[306,['guest']],[307,['guest']],[308,['hub','guest']],['invite-permissions',['hub']],['scanner-timing',['hub']],['no-sun-purple',['hub','guest']],['owner-final-ui',['hub']],['guest-call-dock',['guest']],['guest-self-preview',['guest']],['guest-self-preview-cover',['guest']],['reverse-qr',['hub']],['jan02-livekit-startup',['hub','guest']],['jan02-video-backing',['hub','guest']],['jan02-camera-snapshot',['hub','guest']],['jan02-director-presence',['hub','guest']]]);
export function replayCurrentUI(base,dest,version,group){
 if(!releases.get(version)?.includes(group))throw Error('Unknown reviewed release');
 if(existsSync(dest))throw Error('Use a fresh output directory');
 const rows=JSON.parse(readFileSync(join(root,'tools/ui-releases',String(version),group+'-ui.json'),'utf8'));
 const outputs=[];
 for(const [key,row] of Object.entries(rows)){
  if((!(/^(site|public)\/[a-zA-Z0-9_./-]+$/.test(key)||version==='guest-call-dock'&&group==='guest'&&key==='intercom-static/intercom-guest-console.candidate.mjs'))||key.split('/').includes('..'))throw Error('Unexpected asset');
  const file=join(base,key);const prior=row.before===null?Buffer.alloc(0):readFileSync(file);
  if(row.before===null?existsSync(file):sha(prior)!==row.before)throw Error('Unexpected prior asset '+key);
  let output=prior,last=prior.length;
  for(const [start,end,text] of [...row.patches].reverse()){
   if(!Number.isInteger(start)||!Number.isInteger(end)||start<0||end<start||end>last)throw Error('Invalid patch span '+key);
   output=Buffer.concat([output.subarray(0,start),Buffer.from(text,'utf8'),output.subarray(end)]);last=start;
  }
  if(sha(output)!==row.after)throw Error('Unexpected resulting asset '+key);
  outputs.push([key,output]);
 }
 mkdirSync(dest,{recursive:true});for(const [key,output] of outputs){const path=join(dest,key);mkdirSync(dirname(path),{recursive:true});writeFileSync(path,output,{flag:'wx'})}
 return outputs.map(([key])=>key);
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){const [base,dest,version,group]=process.argv.slice(2);console.log(JSON.stringify(replayCurrentUI(resolve(base),resolve(dest),/^\d+$/.test(version)?Number(version):version,group)))}
