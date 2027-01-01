// Reproduce the reviewed 291 web-only update from its exact previous public assets.
// Fresh source has no old project tab. Compatibility inserts are only for the
// historical 290 shell that still contained that retired tab.
import {readFileSync,writeFileSync} from 'node:fs'
import {join} from 'node:path'
import {createHash} from 'node:crypto'
const sha=x=>createHash('sha256').update(x).digest('hex')
const one=(s,a,b)=>{if(s.split(a).length!==2)throw Error('Review Harness navigation anchor');return s.replace(a,()=>b)}
export function applyHarnessNav291(root,base,site,brand){
 const expected=JSON.parse(readFileSync(join(root,'tools/ui-releases/291/harness-nav-receipts.json'),'utf8'));const old='2027.01.01.290',next='2027.01.01.291';
 const read=p=>readFileSync(p,'utf8'),prior=k=>read(join(base,k));const put=(k,s)=>{writeFileSync(join(site,k),s);brand.push(k)};
 for(const [k,r] of Object.entries(expected))if(sha(readFileSync(join(base,k)))!==r.before)throw Error('Review Harness navigation prior '+k);
 const cache=s=>one(s,'/housebot-layout.mjs?v=2027.01.01.248','/housebot-layout.mjs?v='+next);
 put('public/app.mjs',cache(prior('public/app.mjs')));put('public/harness-app.mjs',one(cache(prior('public/harness-app.mjs')),old,next));
 for(const k of ['public/harness-new-shell.html','public/housebot/index.html','public/housebot/root.html']){const s=prior(k);if(!s.includes(old))throw Error('Review shell version');put(k,s.replaceAll(old,next))}
 put('public/host-layout-worker.js',one(prior('public/host-layout-worker.js'),'th-shell-new-host-290','th-shell-new-host-291'));
 const ui=k=>read(join(root,'packages/ui',k));let composition=read(join(root,'tools/ui-releases/291/composition.mjs'));
 const before=prior('public/housebot-layout.mjs');
 if(before.includes("['readerTab','ratings','outputs','settings']")){
  const anchor=' const prefs=doc.getElementById(\'preferences\')\n';
  composition=one(composition,anchor," const reader=doc.getElementById('readerTab');if(reader)reader.hidden=true\n"+anchor);
  composition=one(composition,"const label='Settings'","const label={readerTab:'Reader',ratings:'Scores',outputs:'Outputs',settings:'Settings'}[id]");
 }
 put('public/housebot-layout.mjs',ui('navigation.mjs')+'\n'+composition+'\n'+ui('continuity.mjs'));
 let style=ui('harness-nav-291.css');
 if(before.includes("['readerTab','ratings','outputs','settings']")){const anchor='html.hb-harness-page #shell.hb-harness #nowPlayingDetail :is(#nowSeek,#nowVolume)';style=one(style,anchor,'html.hb-harness-page #shell.hb-harness #thread .hb-bottom-bento nav#tabs>#readerTab{display:none!important}\n'+anchor)}
 put('public/housebot-brand.css',prior('public/housebot-brand.css')+style);
 return expected;
}
export function verifyHarnessNav291(site,expected){for(const [k,r] of Object.entries(expected))if(sha(readFileSync(join(site,k)))!==r.after)throw Error('Review Harness navigation post '+k)}
