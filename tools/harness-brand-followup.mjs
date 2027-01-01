// Approved upright cube, white background; existing app wordmark and companion remain unchanged.
import {createHash} from 'node:crypto';
const old='2027.01.01.255',next='2027.01.01.256';
const hash=s=>createHash('sha256').update(s).digest('hex');
const one=(s,a,b)=>{if(s.split(a).length!==2)throw Error('Review exact Harness brand point '+a.slice(0,60));return s.replace(a,()=>b)};
export const brandPreimage=(s,expected)=>{if(hash(s)!==expected)throw Error('Review exact prior Harness brand asset');return s};
export function harnessBrandShell(s){
 s=one(s,'<meta name="apple-mobile-web-app-title" content="housebot harness">','<meta name="apple-mobile-web-app-title" content="Harness">');
 s=one(s,'<title>housebot harness</title>','<title>Harness</title>');
 s=one(s,'<link rel="apple-touch-icon" href="/icon-180.png?v=10">','<link rel="apple-touch-icon" href="/harness-icon-180.png">');
 s=one(s,'<link rel="icon" href="/icon-192.png?v=10">','<link rel="icon" href="/harness-icon-192.png">');
 return one(s,'<link rel="icon" type="image/svg+xml" href="/favicon.svg">','<link rel="icon" type="image/svg+xml" href="/harness-icon.svg">');
}
export const harnessBrandWorker=s=>one(s,'"/icon-180.png",','"/icon-180.png", "/harness-icon-180.png", "/harness-icon-192.png", "/harness-icon.svg",');
export function harnessBrandManifest(s){
 const m=JSON.parse(s);
 if(m.name!=='housebot harness'||m.short_name!=='housebot harness')throw Error('Review Harness manifest name');
 m.name=m.short_name='Harness';for(const i of m.icons){if(!/^\/icon-(192|512|1024)\.png$/.test(i.src))throw Error('Unknown icon source');i.src=i.src.replace('/icon-','/harness-icon-')}
 return JSON.stringify(m,null,2)+'\n'
}
export const harnessBrandVersion=s=>one(s,old,next);
export const harnessBrandHostWorker=s=>harnessBrandWorker(one(s,'th-shell-new-host-255','th-shell-new-host-256'));
export const harnessBrandAssets=['harness-icon.svg','harness-icon-180.png','harness-icon-192.png','harness-icon-512.png','harness-icon-1024.png'];
