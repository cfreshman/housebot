// Approved 261: restore original upright colored cube on white; historical negatives remain archived.
import {negativeHarnessAssets,negativePreimage} from './harness-negative-followup.mjs';
const old='2027.01.01.260',next='2027.01.01.261';
const one=(s,a,b)=>{if(s.split(a).length!==2)throw Error('Review exact restored icon cache point '+a);return s.replace(a,()=>b)};
export {negativePreimage as restorePreimage};
export function restoreHarnessShell(s){
 if(!s.includes('<title>harness</title>')||!s.includes('name="apple-mobile-web-app-title" content="harness"')||!s.includes('<span>housebot harness</span>'))throw Error('Preserve exact lower-case title/wordmark');
 for(const n of ['harness-icon-180.png','harness-icon-192.png','harness-icon.svg'])s=one(s,'href="/'+n+'?v=260"','href="/'+n+'?v=261"');return s
}
export function restoreHarnessManifest(s){
 const m=JSON.parse(s);if(m.name!=='harness'||m.short_name!=='harness'||m.theme_color!=='#f3f4f6'||m.background_color!=='#f3f4f6')throw Error('Preserve actual Harness identity and light theme');
 for(const n of [192,512,1024])s=one(s,'"src": "/harness-icon-'+n+'.png?v=260"','"src": "/harness-icon-'+n+'.png?v=261"');return s
}
export const restoreHarnessVersion=s=>one(s,old,next);
export const restoreHarnessWorker=s=>one(s,'th-shell-new-host-260','th-shell-new-host-261');
export const restoreHarnessAssets=Object.fromEntries(Object.entries(negativeHarnessAssets).map(([name,[white,black]])=>[name,[black,white]]));
