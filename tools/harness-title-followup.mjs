// Owner's explicit lowercase installed app name; keep the historical 256 overlay exact.
import {createHash} from 'node:crypto';
const one=(s,a,b)=>{if(s.split(a).length!==2)throw Error('Review exact Harness lowercase title point');return s.replace(a,()=>b)};
const exact=(s,expected)=>{if(createHash('sha256').update(s).digest('hex')!==expected)throw Error('Verify exact 256 Harness title preimage');return s};
export function lowercaseHarnessShell(s,expected){
 s=exact(s,expected);
 return one(one(s,'<title>Harness</title>','<title>harness</title>'),'<meta name="apple-mobile-web-app-title" content="Harness">','<meta name="apple-mobile-web-app-title" content="harness">');
}
export function lowercaseHarnessManifest(s,expected){
 s=exact(s,expected);
 return one(one(s,'"name": "Harness"','"name": "harness"'),'"short_name": "Harness"','"short_name": "harness"');
}
