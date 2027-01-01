// Approved 260: installed Harness negative-space icon only. Preserve all identities and themes.
import {createHash} from 'node:crypto';
const old='2027.01.01.259',next='2027.01.01.260';
const hash=s=>createHash('sha256').update(s).digest('hex');
const one=(s,a,b)=>{if(s.split(a).length!==2)throw Error('Review exact icon cache point '+a);return s.replace(a,()=>b)};
export const negativePreimage=(s,expected)=>{if(hash(s)!==expected)throw Error('Verify exact prior Harness icon preimage');return s};
export function negativeHarnessShell(s){
 if(!s.includes('<title>harness</title>')||!s.includes('name="apple-mobile-web-app-title" content="harness"')||!s.includes('<span>housebot harness</span>'))throw Error('Preserve exact lower-case app title/wordmark');
 for(const n of ['harness-icon-180.png','harness-icon-192.png','harness-icon.svg'])s=one(s,'href="/'+n+'"','href="/'+n+'?v=260"');return s
}
export function negativeHarnessManifest(s){
 const m=JSON.parse(s);if(m.name!=='harness'||m.short_name!=='harness'||m.theme_color!=='#f3f4f6'||m.background_color!=='#f3f4f6')throw Error('Preserve actual Harness identity and light theme');
 for(const n of [192,512,1024])s=one(s,'"src": "/harness-icon-'+n+'.png"','"src": "/harness-icon-'+n+'.png?v=260"');return s
}
export const negativeHarnessVersion=s=>one(s,old,next);
export const negativeHarnessWorker=s=>one(s,'th-shell-new-host-259','th-shell-new-host-260');
export const negativeHarnessAssets={
 'harness-icon.svg':['78835c6ecbceb80ea6273cefec82876dae53955ad2fec921413c653c84f6bf72','43fe0c36b0c90ad6f4b8b82a637200e0f201ed6b155d4f57a75af498450aa840'],
 'harness-icon-180.png':['cad934993252c530e5ded1d8a2e279f83f13043801da508fba65e2e7a57f561d','13b91411a687dcd248198d316d911fbe458205f264bc7f74034ab753dd710ac5'],
 'harness-icon-192.png':['3b97da42b20b87ae889cfec733dbc8bd598bac07efcfa232037b91f9ead9ed81','8812580530bd2bff9051c53844d2206d2c332d9b3750f41be7af189a8db03f0b'],
 'harness-icon-512.png':['844d9c2f9918b6179a0af3c409c368734edf17fc5c2951bfdc7efbcbff4384c0','66075e736bcf370723c3e0266600316c1a1bd80f3aa6dfd0069d4283ce5cd360'],
 'harness-icon-1024.png':['75ae9abb643add03a740fff9b6a129716a99d582bc9ccc94c9df07ecf3837589','7e933b26032380ad4375694a71c5cf35ee14ac58079a1323d3e243a94aae83e3']
};
