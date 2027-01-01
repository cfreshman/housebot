// Apply the shared product identity only in an unpublished assembly. Preserve
// existing script URLs, form IDs, app scopes, worker versioning and storage keys.
import {join,resolve} from 'node:path'
import {readFile,writeFile,mkdir} from 'node:fs/promises'
import {fileURLToPath} from 'node:url'
import {lockup,appName,installedAppName} from '../packages/ui/brand.mjs'
import {ownerWorkspace} from './map-recovery-followup.mjs'
const source=fileURLToPath(new URL('../packages/ui/',import.meta.url))
const stage=resolve(process.argv[2])
const installed=process.argv.includes('--deployed-site')
const site=installed?stage:join(stage,'turtle-hares','messages','site')
const web=join(site,'public')
const text=async p=>readFile(p,'utf8')
const files=[]
const save=async(p,data)=>{
 await mkdir(join(p,'..'),{recursive:true})
 await writeFile(p,data)
 files.push(p.slice(stage.length+1).replaceAll('\\','/'))
}
const theme=await text(join(source,'theme.css')),style=await text(join(source,'shared.css'))
const workspace=theme.match(/--workspace:([^;]+)/)[1]
const fontFace=style.match(/@font-face\{[^}]+\}/)[0]
const rule=selector=>style.split('\n').find(s=>s.startsWith(selector))??''
// The existing clients use --line as a color. Keep their border shorthand valid.
const markStyle=[fontFace,theme.replaceAll('--line:', '--housebot-line:'),rule('.brand,.brand:hover'),rule('.brand span'),rule('.housebot-mark'),
  '.housebot-header .brand{display:inline-flex;align-items:center;text-decoration:none}',
  '.housebot-header .brand .housebot-mark{display:block;flex:none}.housebot-header .brand span{font:inherit;letter-spacing:inherit}',
  '.housebot-header{flex:none;display:flex;justify-content:space-between;align-items:center;padding:calc(10px + env(safe-area-inset-top)) 18px 10px;border-bottom:var(--housebot-line);background:var(--background);color:var(--text)}',
  '.housebot-header .brand,.housebot-header .brand:hover{color:var(--text)}',
  '.housebot-header .brand{background:transparent;border:0;border-radius:0;margin-block:0;padding:0}',
  '.housebot-header .brand span{font-style:normal}',
  '@media(max-width:760px){'+style.match(/\.brand,\.brand:hover\{font-size:clamp[^}]+\}\.housebot-mark\{[^}]+\}/)[0]+'}',
  ':root{--edge:var(--border);--line:var(--border);--pale:var(--raised);--sheet:var(--surface)}',
  'html,body,#shell,#gate,#thread,#starting,.welcome,dialog{font-family:var(--mono);color-scheme:dark;color:var(--text);background:var(--background)}',
  'button,input,textarea,select{font-family:inherit;color:inherit;accent-color:var(--accent)}',
  'button.primary,#send,button.primary:hover{color:var(--background);background:var(--accent)}',
  '#gate .quiet,#gate input{background:var(--surface);color:var(--text);border:var(--housebot-line)}',
  '#gate .welcome #logo,#gate .housebot-app-icon{display:none}',
  '#gate p,#gate .foot{color:var(--secondary)}',
  'nav button[aria-current=page],#tabs button[aria-pressed=true]{color:var(--accent)}'
].join('\n')
const shellCss=(await text(join(source,'installed.css')))+'\n'+(await text(join(source,'tabs.css')))
const activeStyle=markStyle+String.fromCharCode(10)+shellCss+String.fromCharCode(10)+await text(join(source,'product-frame.css'))+'\n'+await text(join(source,'workspace.css'))+'\n'+await text(join(source,'working-surfaces.css'))+await text(join(source,'harness-light.css'))+await text(join(source,'harness-nav-291.css'))+await text(join(source,'harness-layout-295.css'))
await save(join(web,'housebot-brand.css'),installed?activeStyle:markStyle)
await save(join(web,'noto-sans-mono.ttf'),await readFile(join(source,'fonts','noto-sans-mono.ttf')))
for(const app of ['housebot','harness']){
 const isHome=app==='housebot',dir=isHome?join(web,'housebot'):web
 const base=isHome?'/housebot/':'/'
 const manifest=join(dir,isHome?'manifest.webmanifest':'app.webmanifest')
 const prior=JSON.parse(await text(manifest))
 const brand=lockup(app).replace('href="/harness/"','href="/"')
 const icons=[]
 for(const n of [16,32,40,48,180,192,512,1024]){
   const fn='icon-'+n+'.png'
   await save(join(dir,fn),await readFile(join(source,'icons',fn)))
   if(!isHome)await save(join(dir,'harness-'+fn),await readFile(join(source,'icons','harness-'+fn)))
   if([192,512,1024].includes(n))icons.push({src:base+(isHome?fn:'harness-'+fn),sizes:n+'x'+n,type:'image/png',purpose:'any maskable'})
 }
 await save(join(dir,'favicon.ico'),await readFile(join(source,'icons','favicon.ico')))
 await save(join(dir,'favicon.svg'),await readFile(join(source,'icons','housebot.svg')))
 if(!isHome){await save(join(dir,'harness-icon.svg'),await readFile(join(source,'icons','harness-icon.svg')));await save(join(dir,'harness-favicon.ico'),await readFile(join(source,'icons','harness-favicon.ico')))}
 const name=installedAppName(app)
 await save(manifest,JSON.stringify({...prior,name,short_name:name,theme_color:isHome?ownerWorkspace:installed?workspace:'#000000',background_color:isHome?ownerWorkspace:installed?workspace:'#000000',icons},null,2)+'\n')
 const html=isHome?join(dir,'index.html'):join(site,'shell.html')
 let body=await text(html)
 body=body.replace(/<title>[^<]*<\/title>/,'<title>'+name+'</title>')
   .replace(/(<meta name="apple-mobile-web-app-title" content=")[^"]+"/,'$1'+name+'"')
   .replace(/(<meta name="theme-color" content=")[^"]+"/,'$1#000000"')
   .replace('name="color-scheme" content="light"','name="color-scheme" content="dark"')
   .replace('</head>','<link rel="icon" type="image/svg+xml" href="'+base+(isHome?'favicon.svg':'harness-icon.svg')+'"><link rel="stylesheet" href="/housebot-brand.css"></head>')
 if(installed||isHome){
   body=body.replace(/(<meta name="theme-color" content=")[^"]+"/,()=>'<meta name="theme-color" content="'+(isHome?ownerWorkspace:workspace)+'"')
    .replace(/<meta name="apple-mobile-web-app-status-bar-style"[^>]*>/g,'')
    .replace(/<meta name="color-scheme"[^>]*>/g,'')
    .replace('<head>',()=>'<head><meta name="color-scheme" content="dark"><meta name="apple-mobile-web-app-status-bar-style" content="black-translucent"><style>'+(isHome?'html:root{--workspace:'+ownerWorkspace+'}html:root,html body{background-color:var(--workspace)!important;color-scheme:dark}':'html:root,html body{background-color:'+workspace+'!important;color-scheme:dark}')+'</style>')
 }
 if(isHome){
   body=body.replace(/<header><strong>[Hh]ousebot<\/strong>/,'<header class="housebot-header">'+brand)
     .replace('Pair Housebot','Pair housebot')
 }else{
   body=body.replace(/(rel="apple-touch-icon"[^>]*href=")[^"]+"/,'$1/harness-icon-180.png"').replace(/(rel="icon"[^>]*href=")\/icon-192\.png(?:\?[^"]*)?"/,'$1/harness-icon-192.png"')
   body=body.replace('<html lang="en">','<html lang="en" class="hb-harness-page">').replace('<b>turtle-hares</b>','<b>housebot harness</b>')
   if(installed){
    const panes=/(<nav id="tabs"[\s\S]*?<\/nav>\s*<aside id="nowPlayingFooter"[\s\S]*?<\/aside>)/
    if(!panes.test(body))throw Error('Harness footer composition unavailable')
    body=body.replace(panes,'<div class="hb-bottom-bento">$1</div>')
      .replace('name="color-scheme" content="dark"','name="color-scheme" content="light"').replace('name="apple-mobile-web-app-status-bar-style" content="black-translucent"','name="apple-mobile-web-app-status-bar-style" content="default"')
      .replace(/<style>html:root,html body\{background-color:[^}]+\}<\/style>/,'<style>html:root,html body{background-color:#f3f4f6!important;color-scheme:light}</style>')
      .replace(/(<meta name="theme-color" content=")[^"]+"/,'$1#f3f4f6"')
   }
 }
 if(installed)body=body.replace('<main id="shell">','<main id="shell" class="'+(isHome?'hb-home':'hb-harness')+'">')
 if(isHome&&!body.includes('housebot-mark'))throw Error('Host header changed. Inspect the HTML before packaging.')
 await save(html,body)
}
console.log(JSON.stringify(files))
