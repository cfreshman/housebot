// Build the separately served guest client against the installed guest source.
// Grant, signature, visit dates, media-policy and call controls stay upstream.
import {readFileSync,writeFileSync,mkdirSync,existsSync} from 'node:fs'
import {join,resolve,dirname} from 'node:path'
import {fileURLToPath} from 'node:url'
import {createHash} from 'node:crypto'
import {mark} from '../packages/ui/brand.mjs'
import {nativePlaybackFollowup} from './continuity-followup.mjs'
import {recoveryImport,recoveryEntry} from './video-recovery-followup.mjs'
import {mapRecoveryImport,mapRecoveryEntry,mapRecoveryMedia,verifyMapPreimage} from './map-recovery-followup.mjs'
import {startupVersion} from './owner-startup-followup.mjs'
import {promptPreimage,promptSharedImport,promptEntry} from './video-prompt-followup.mjs'
import {stripPreimage,filmstripSharedImport,filmstripEntry} from './room-filmstrip-followup.mjs'
import {sunDefaultAsset} from './sun-default-followup.mjs'
import {metadataPreimage,metadataSharedImport,metadataEntry} from './feed-metadata-followup.mjs'
import {revealPreimage,revealSharedImport,revealEntry} from './tap-reveal-followup.mjs'
import {headerStatusAsset} from './header-status-followup.mjs'
import {progressPreimage,progressSharedImport,progressEntry,progressLoader} from './room-progress-followup.mjs'
import {housebotSansHTML} from './housebot-sans-followup.mjs'
import {solarEntry} from './housebot-sun-capture-followup.mjs'
import {solar286Entry} from './housebot-acoustic-capture-followup.mjs'
const root=fileURLToPath(new URL('../',import.meta.url)),portable=process.argv[2]==='--portable';
const [from,to,version]=portable?[join(root,'modules/guest/owner-release/server/public/housebot/guest'),process.argv[3],process.argv[4]]:process.argv.slice(2)
if(!from||!to||!/^20\d\d\.\d\d\.\d\d\.\d+$/.test(version)||existsSync(to))throw Error('Use --portable <fresh-public-directory> <version>, or supply prior guest assets, a fresh output directory and hub version')
const src=file=>readFileSync(join(from,file),'utf8')
const ui=name=>readFileSync(new URL('../packages/ui/'+name,import.meta.url),'utf8')
const hash=s=>createHash('sha256').update(s).digest('hex')
const replace=(s,a,b)=>{
 if(s.split(a).length!==2)throw Error('Review the guest integration point '+a.slice(0,45))
 return s.replace(a,()=>b)
}
const workspace=ui('theme.css').match(/--workspace:([^;]+)/)[1]
const previous=Object.fromEntries(['index.html','guest.css','guest.mjs'].map(file=>[file,src(file)]))
// Fresh installations use the checked-in, independently reviewed signed guest
// client, not a private previous deployment. Existing-home overlays below retain
// their exact prior-version checks and are not part of this build.
if(portable){
 let html=previous['index.html'];html=replace(html,'<html lang="en">','<html lang="en" class="hb-visit">');html=replace(html,'name="theme-color" content="#000"','name="theme-color" content="'+workspace+'"');html=replace(html,'<body><header><div class="brand"><strong>Housebot</strong><span>Guest</span></div>','<body><header class="housebot-header"><div class="brand">'+mark()+'<span>housebot guest</span></div>');html=replace(html,'<title>Housebot Guest</title>','<title>housebot guest</title>');html=html.replace(/guest\.css\?v=[^"']+/, 'guest.css?v='+version).replace(/guest\.mjs\?v=[^"']+/, 'guest.mjs?v='+version);
 html=replace(html,'</head>','<link rel="stylesheet" href="/housebot/housebot-sun-299.css"><script src="/housebot/housebot-sun-304.js"></script></head>');
 const guestCSS=previous['guest.css']+'\n'+ui('theme.css')+'\n'+ui('visit.css');
 const files=new Map([['housebot/guest/index.html',Buffer.from(html)],['housebot/guest/guest.css',Buffer.from(guestCSS)],['housebot/guest/guest.mjs',readFileSync(join(from,'guest.mjs'))],['housebot/guest/guest-media.mjs',readFileSync(join(root,'modules/client-home/integration/guest/guest-media.mjs'))],['housebot/guest/progressive-room-preview.mjs',readFileSync(join(root,'modules/client-home/integration/guest/progressive-room-preview.mjs'))],['housebot/guest/orbit-controls-r180.mjs',readFileSync(join(from,'orbit-controls-r180.mjs'))],['icons.svg',readFileSync(join(root,'modules/client-harness/icons.svg'))],['noto-sans-mono.ttf',readFileSync(join(root,'packages/ui/fonts/noto-sans-mono.ttf'))],['housebot/room-viewer.mjs',readFileSync(join(root,'modules/client-browser/public/housebot/room-viewer.mjs'))]]);
 files.set('housebot/guest/guest-feed-overlay.mjs',readFileSync(join(from,'guest-feed-overlay.mjs')));files.set('housebot/housebot-sun-304.js',readFileSync(join(root,'packages/ui/housebot-sun-304.js')));files.set('housebot/housebot-sun-299.css',readFileSync(join(root,'packages/ui/housebot-sun-299.css')));
 for(const name of ['three.module.min.js','three.core.min.js','spark.module.min.js','Pass.js'])files.set('housebot/vendor/'+name,readFileSync(join(root,'modules/client-home/vendor',name)));
 mkdirSync(resolve(to));const receipts=[];for(const [name,bytes] of files){const file=join(to,name);mkdirSync(dirname(file),{recursive:true});writeFileSync(file,bytes,{flag:'wx'});receipts.push({path:name,sha256:hash(bytes),bytes:bytes.length})}
 writeFileSync(join(to,'guest-static.json'),JSON.stringify({kind:'portable-guest-public-source',version,protocol:'existing-signed-guest-read',receipts},null,2),{flag:'wx'});console.log('Portable guest built from public source:',receipts.length,'assets');process.exit(0)
}

if(process.argv.includes('--sensor-settings-followup')){
 if(version!=='2027.01.01.289')throw Error('Verify exact 289 guest icon generation');
 const {sensorSettingsAsset}=await import('./sensor-settings-followup.mjs');
 const rows=JSON.parse(readFileSync(new URL('./ui-releases/289/patches.json',import.meta.url),'utf8')).guest;
 mkdirSync(resolve(to));const receipts=[];for(const row of rows){const data=sensorSettingsAsset(fileURLToPath(new URL('../',import.meta.url)),resolve(from),row);writeFileSync(join(to,row.target),data,{flag:'wx'});receipts.push({path:row.target,before:row.before,after:hash(data)})}
 writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest 289 filled tab icons');process.exit(0)
}
if(process.argv.includes('--acoustic-capture-followup')){
 if(version!=='2027.01.01.286')throw Error('Verify actual 286 guest generation');
 const expected={"index.html": "d7ea9515fa79e9b6a1ac2b3725d5a97b76a389c6c007b8c6b9fc49bce938224c", "new-host-index.html": "a869e415a856b3f075b059f36cb35bfd9dab36f41a64828a0985aa8d60a3c1d0"},after={"index.html": "fcd75d030e018f807361a60b088331fd77a97ccf38ffb15160dec8dc0cbf817a", "new-host-index.html": "c60a44901b77061a9f411edb7080ec1f2b3fb0226f0a67d24bb75e178669f8ec"};
 mkdirSync(resolve(to));const receipts=[];for(const [path,want] of Object.entries(expected)){if(path.startsWith('new-host-')&&!existsSync(join(from,path)))continue;const before=src(path),value=solar286Entry(before);if(hash(before)!==want||hash(value)!==after[path])throw Error('Review 286 guest exact hashes');writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:want,after:hash(value)})}
 writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest 286 texture speed');process.exit(0)
}
if(process.argv.includes('--housebot-sun-capture-followup')){
 if(version!=='2027.01.01.285')throw Error('Verify actual 285 guest generation');
 const expected={"index.html": "432e44ab75dff663d01b5f7ad30dc94b4cc72fc407cad3c303858cd1072af820", "new-host-index.html": "81c8cd1af698d4ea05ef389c7d6a56de5dd4621aa3188f6062bec3e469d9cddd"},after={"index.html": "d7ea9515fa79e9b6a1ac2b3725d5a97b76a389c6c007b8c6b9fc49bce938224c", "new-host-index.html": "a869e415a856b3f075b059f36cb35bfd9dab36f41a64828a0985aa8d60a3c1d0"};
 mkdirSync(resolve(to));const receipts=[];for(const [path,want] of Object.entries(expected)){if(path.startsWith('new-host-')&&!existsSync(join(from,path)))continue;const before=src(path),value=solarEntry(before);if(hash(before)!==want||hash(value)!==after[path])throw Error('Review 285 guest exact hashes');writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:want,after:hash(value)})}
 writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest 285 shared solar');process.exit(0)
}
if(process.argv.includes('--housebot-sans-followup')){
 if(version!=='2027.01.01.280')throw Error('Verify exact Housebot guest typography release');
 const expected={"index.html":["b18ac1054204d45a1f703a70418b7c6792460a9f6b99b367965b8377fc6093da","432e44ab75dff663d01b5f7ad30dc94b4cc72fc407cad3c303858cd1072af820"],"new-host-index.html":["0cebf94634db4f4d5e754291b7c790c6c183872bf6287724ac67e2f459b9c269","81c8cd1af698d4ea05ef389c7d6a56de5dd4621aa3188f6062bec3e469d9cddd"]};
 mkdirSync(resolve(to));const receipts=[];for(const [path,[beforeHash,afterHash]] of Object.entries(expected)){if(path.startsWith('new-host-')&&!existsSync(join(from,path)))continue;const before=progressPreimage(src(path),beforeHash),value=progressPreimage(housebotSansHTML(before,275),afterHash);writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:hash(before),after:hash(value)})}
 writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Housebot guest sans follow-up');process.exit(0)
}
if(process.argv.includes('--room-progress-followup')){
 if(version!=='2027.01.01.275')throw Error('Verify exact room progress guest release');
 const expected={"index.html":"b39a5223e48afdbac5bcea14c5bf73aba58c5b320785952014edfd2d53f08234","new-host-index.html":"cd2ccd81aa3ff71e6df2e9b9ef3fcc168cf2813fd41d2dd463d365c0636c7e76","guest.mjs":"7c3d485b4b6cf70b4a0b5ff4c92e80fe4dd5ef343538b3524d25133d5b38509d","new-host-guest.mjs":"c123672f63c7519250b42e67bce7b6fce5e3b5083dce2dce4838324d18f1fc27","guest-media.mjs":"f1a9fec97c779cf3eaca9e4e58b5a1cff4914c6a7104d2edf8f7966a368a067c"};
 mkdirSync(resolve(to));const receipts=[];for(const [path,want] of Object.entries(expected)){if(path.startsWith('new-host-')&&!existsSync(join(from,path)))continue;const before=progressPreimage(src(path),want),value=path==='guest-media.mjs'?progressLoader(before):path.endsWith('.html')?progressEntry(before,'guest.mjs'):progressSharedImport(before);writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:hash(before),after:hash(value)})}
 writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest aggregate room progress follow-up');process.exit(0)
}
if(process.argv.includes('--header-status-followup')){
 if(version!=='2027.01.01.274')throw Error('Verify exact header status guest release');
 mkdirSync(resolve(to));const receipts=[];for(const path of ['index.html','new-host-index.html']){if(path.startsWith('new-host-')&&!existsSync(join(from,path)))continue;const before=src(path),value=headerStatusAsset(before,'guest/'+path);writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:hash(before),after:hash(value)})}
 writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest header status follow-up');process.exit(0)
}
if(process.argv.includes('--tap-reveal-followup')){
 if(version!=='2027.01.01.273')throw Error('Verify exact tap reveal guest release');
 const expected={"index.html":"3b12dcfe4c6b9d0ad12887779aac6008adcdfa834678f18c9f58c200123d0b4c","new-host-index.html":"e191606bf2b398fe9effd4897829bb1a610172d62909cb90f099e316ef497772","guest.mjs":"0ea5d3965b330cf4e73a119a71a40110f59ecfb9f4d6c2caca43cd3d82c0f4c0","new-host-guest.mjs":"cda7dd07a3000fb2abd6d118b59c95ed14c9f59a655bcb00b68fc6e52c6623a8"};
 mkdirSync(resolve(to));const receipts=[];for(const [path,want] of Object.entries(expected)){if(path.startsWith('new-host-')&&!existsSync(join(from,path)))continue;const before=revealPreimage(src(path),want),value=path.endsWith('.html')?revealEntry(before,'guest.mjs',false):revealSharedImport(before);writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:hash(before),after:hash(value)})}
 writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest tap reveal follow-up');process.exit(0)
}
if(process.argv.includes('--feed-metadata-followup')){
 if(version!=='2027.01.01.272')throw Error('Verify exact feed metadata guest release');
 const expected={"index.html":"16156d93a3649186c8c3d64640a0a1da62a5d02d2bb0356885fe44e696041a4a","new-host-index.html":"60886a442665284847e330d1b123a4621ba8443f6c78b1850f4bdd059b2a788e","guest.mjs":"c1568c59cf43d9ad17838be822cd0da4607553df681f6f0e5317dee81e5cd684","new-host-guest.mjs":"346f41e8aad3d70e26763c98f52478f372ae405b74a92dcbe09ae5fb290a2038"};
 mkdirSync(resolve(to));const receipts=[];for(const [path,want] of Object.entries(expected)){if(path.startsWith('new-host-')&&!existsSync(join(from,path)))continue;const before=metadataPreimage(src(path),want),value=path.endsWith('.html')?metadataEntry(before,'guest.mjs','2027.01.01.270'):metadataSharedImport(before);writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:hash(before),after:hash(value)})}
 writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest feed metadata follow-up');process.exit(0)
}
if(process.argv.includes('--sun-default-followup')){
 if(version!=='2027.01.01.271')throw Error('Verify exact Sun default guest release');
 mkdirSync(resolve(to));const receipts=[];for(const path of ['index.html','new-host-index.html']){if(path.startsWith('new-host-')&&!existsSync(join(from,path)))continue;const before=src(path),value=sunDefaultAsset(before,'guest/'+path);writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:hash(before),after:hash(value)})}
 writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest default Sun follow-up');process.exit(0)
}
if(process.argv.includes('--room-filmstrip-followup')){
 if(version!=='2027.01.01.270')throw Error('Verify exact Room filmstrip guest release');
 const expected={'index.html':'f5ea4e21a7307fcfe207bfaf3714d17d86edea601f92ab83fbfb9cffd3ea49fd','guest.mjs':'3fe7c56e5350233d175d03680fc6fbd51173f10305c2268d29b6e8032c1504e4','new-host-index.html':'4a69cb22dba55ada335818ead7e195abfe79f80e24aa23d30557f93cb6d34f25','new-host-guest.mjs':'4487b5341382d5cf2a8abf2612a7fe2d75cc2051e2e3699a3af65b5f9bcdd432'};
 mkdirSync(resolve(to));const receipts=[];for(const [path,want] of Object.entries(expected)){if(path.startsWith('new-host-')&&!existsSync(join(from,path)))continue;const before=stripPreimage(src(path),want),value=path.endsWith('.html')?filmstripEntry(before,'guest.mjs','2027.01.01.267'):filmstripSharedImport(before);writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:hash(before),after:hash(value)})}
 writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest Room filmstrip follow-up');process.exit(0)
}
if(process.argv.includes('--video-prompt-followup')){
 if(version!=='2027.01.01.267')throw Error('Verify exact camera-prompt guest release');
 const expected={'index.html':'81ead2caba0cd31fc0c813dd4481d1aba3d576ab8661c376d7a9bcc06d8f0c94','guest.mjs':'9f012c636e263d49d0c797e1da8e0b34270db482785a00e8c19becfd364f4d9c','new-host-index.html':'b6708d40681776c287cba4a3ebd67a07cc4d04736b181c658bf1d837bac9a465','new-host-guest.mjs':'e07db04b397cfeb5e056b1205e6f07a59d240cfe cce18df573623585648dc37f'.replace(' ','')};
 mkdirSync(resolve(to));const receipts=[];for(const [path,want] of Object.entries(expected)){if(path.startsWith('new-host-')&&!existsSync(join(from,path)))continue;const before=promptPreimage(src(path),want),value=path.endsWith('.html')?promptEntry(before,'guest.mjs','2027.01.01.259'):promptSharedImport(before);writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:hash(before),after:hash(value)})}
 writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest camera prompt follow-up');process.exit(0)
}
if(process.argv.includes('--owner-startup-followup')){
 if(version!=='2027.01.01.255')throw Error('Verify exact owner startup release');
 const expected={"index.html": "8df97117c6b3059e7b8c95cd4531b8f533865e190a40c47be49fe50ef4f33ece", "new-host-index.html": "a5a86fdc53fb67e90ceb5b86a38dd4eab17bbb1410e9a03b08e7fe4294b13139", "guest.mjs": "31e66f744c56a45ed473bc403b74cef1f1a23a61fb706370064f00b2a64785c8", "new-host-guest.mjs": "beaecd8c1d837112368bdc34d1e86d5ca06027ea1dbe86553fb32d2a772606bb"};
 mkdirSync(resolve(to));const receipts=[];for(const [path,digest] of Object.entries(expected)){if(path.startsWith('new-host-')&&!existsSync(join(from,path)))continue;const before=src(path),value=startupVersion(before,path.endsWith('.html')?'guest.mjs':'shared-room-camera.mjs',digest);writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:hash(before),after:hash(value)})}
 writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest owner startup version follow-up');process.exit(0)
}
if(process.argv.includes('--map-recovery-followup')){
 if(version!=='2027.01.01.254')throw Error('Verify exact 254 map recovery release');
 const expected={'index.html':'a439b39b39ffc6208d1bad77b5d542844dd7a5d30cc67e1c64ac8e91b0c187ac','guest.mjs':'c11ac27f629fdbace77b98bf03f146026bf4e679ee4d813744539ff0c3ae1478','guest-media.mjs':'f6816de0c8ee82c3649258e65992346155a4a8d6731f470d9df4dc27cbfc5bff'};
 const edits={'index.html':s=>mapRecoveryEntry(s,'guest.mjs'),'guest.mjs':mapRecoveryImport,'guest-media.mjs':mapRecoveryMedia};
 if(existsSync(join(from,'new-host-index.html'))){Object.assign(expected,{'new-host-index.html':'0a589b126de8d388b84af6e51aa8293e54e798f01d6462b27e21a31327433e87','new-host-guest.mjs':'e70068c4646d2b686b1bf8c4dc3af1af2a63c4f048bb944c23df6e9b92cc9648'});Object.assign(edits,{'new-host-index.html':s=>mapRecoveryEntry(s,'guest.mjs'),'new-host-guest.mjs':mapRecoveryImport})}
 mkdirSync(resolve(to));const receipts=[];for(const [path,fn] of Object.entries(edits)){const before=verifyMapPreimage(src(path),expected[path]),value=fn(before);writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:hash(before),after:hash(value)})}
 writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest map recovery follow-up');process.exit(0)
}
if(process.argv.includes('--video-recovery-followup')){
 if(version!=='2027.01.01.253')throw Error('Verify exact video recovery release')
 const expected={'index.html':'4cb7e714d8f472da52c5e67147a40dccd9ede1dcf0abc7afd1fde3d794dd5c7d','guest.mjs':'94a228fbe26b46cbc2e38bc8e6ecfb90ec5a10dea23e2535fa044a3717a154f0'};
 for(const [name,digest] of Object.entries(expected))if(hash(previous[name])!==digest)throw Error('Review exact prior guest '+name)
 const files={'index.html':recoveryEntry(previous['index.html'],'guest.mjs',version),'guest.mjs':recoveryImport(previous['guest.mjs'],version)};
 if(['new-host-index.html','new-host-guest.mjs'].some(path=>existsSync(join(from,path)))){
  const extra={'new-host-index.html':'b57302a1c56aa7e60462507744a7971fe0afdcbe972f2c846f6c30e833492935','new-host-guest.mjs':'d7442600f22a01fc01e05067709913fbacd63e003d2042568c65a3cbf631cb45'};
  for(const [path,expected] of Object.entries(extra)){
   const before=src(path);if(hash(before)!==expected)throw Error('Review exact prior second guest layout '+path);previous[path]=before;
   files[path]=path.endsWith('.html')?recoveryEntry(before,'guest.mjs',version):recoveryImport(before,version);
  }
 }
 mkdirSync(resolve(to));const receipts=[];for(const [path,value] of Object.entries(files)){writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:hash(previous[path]),after:hash(value)})}
 writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest video recovery follow-up');process.exit(0)
}
if(process.argv.includes('--gesture-followup')){
 const prior='2027.01.01.250',expected={"index.html": "50eb606fc218c0fae18e9b3dcd29ee98cf2256f0d8d6ccf5b5f6406668a1cb5e", "guest.css": "3a92294c47381c8b87f62deb6ffee5f757e66fccced6cacb2c8253052ecb173f", "guest.mjs": "7a69e75f93a67ade833efd4a480d823804f6be139ef9cb77c7a67193c6d05724"};
 for(const [name,digest] of Object.entries(expected))if(hash(previous[name])!==digest)throw Error('Review actual previous guest '+name)
 const files={'index.html':previous['index.html'].replaceAll('v='+prior,'v='+version),'guest.mjs':previous['guest.mjs'].replaceAll('v='+prior,'v='+version),'guest.css':previous['guest.css']};mkdirSync(resolve(to));const receipts=[];for(const [path,value] of Object.entries(files)){writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:hash(previous[path]),after:hash(value)})}writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest gesture version follow-up',receipts.map(x=>x.path).join(', '));process.exit(0)
}
if(process.argv.includes('--presentation-followup')){
 const prior='2027.01.01.249',expected={'index.html':'79f26dfa6492ea8f31ede8f39b412e3284b8ad98d4c320722868a358d06b9f97','guest.css':'3a92294c47381c8b87f62deb6ffee5f757e66fccced6cacb2c8253052ecb173f','guest.mjs':'9254cd9f264fc97baad6958125557876924146025e9e928ca12af8ef2e2a6a92'};
 for(const [name,digest] of Object.entries(expected))if(hash(previous[name])!==digest)throw Error('Review actual previous guest '+name)
 const files={'index.html':previous['index.html'].replaceAll('v='+prior,'v='+version),'guest.mjs':previous['guest.mjs'].replaceAll('v='+prior,'v='+version),'guest.css':previous['guest.css']};mkdirSync(resolve(to));const receipts=[];for(const [path,value] of Object.entries(files)){writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:hash(previous[path]),after:hash(value)})}writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest presentation version follow-up',receipts.map(x=>x.path).join(', '));process.exit(0)
}
if(process.argv.includes('--continuity-followup')){
 const prior='2027.01.01.248';
 const expected={'index.html':'c58dba827ddc5cbaedadbc633a263b1c3ebda8d7f3bb4805e36a062ad8c569de','guest.css':'3a92294c47381c8b87f62deb6ffee5f757e66fccced6cacb2c8253052ecb173f','guest.mjs':'9e4ee3295518a7e1f2709c205f0b2b4816824851963979967c479ba1399ff0e5'}
 for(const [name,digest] of Object.entries(expected))if(hash(previous[name])!==digest)throw Error('Review exact deployed guest input '+name)
 const files={'index.html':replace(previous['index.html'],'<span>housebot</span></div><span class="visit-label">guest</span>','<span>housebot guest</span></div>').replaceAll('v='+prior,'v='+version),'guest.mjs':previous['guest.mjs'].replaceAll('v='+prior,'v='+version),'guest.css':previous['guest.css']}
 mkdirSync(resolve(to))
 const receipts=[];for(const [path,value] of Object.entries(files)){writeFileSync(join(to,path),value,{flag:'wx'});receipts.push({path,before:hash(previous[path]),after:hash(value)})}
 writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2));console.log('Guest continuity follow-up',receipts.map(r=>r.path).join(', '));process.exit(0)
}
let html=previous['index.html'],js=previous['guest.mjs']
html=replace(html,'name="theme-color" content="#000"','name="theme-color" content="'+workspace+'"')
html=replace(html,'<body><header><div class="brand"><strong>housebot</strong><span>guest</span></div>',
 '<body><header class="housebot-header"><div class="brand">'+mark()+'<span>housebot</span></div><span class="visit-label">guest</span>')
html=replace(html,'<html lang="en">','<html lang="en" class="hb-visit">')
html=replace(html,'<link rel="stylesheet" href="./guest.css?v=guest-call-modal1">','<link rel="stylesheet" href="/housebot-brand.css?v='+version+'"><link rel="stylesheet" href="./guest.css?v='+version+'">')
html=replace(html,'./guest.mjs?v=guest-roomstatus1','./guest.mjs?v='+version)
js=replace(js,'shared-room-camera.mjs?v=guest-roomstatus1','shared-room-camera.mjs?v='+version)
js="import {retainedTabs} from '/housebot-layout.mjs?v="+version+"';\n"+js
js=replace(js,"function tab(name,ic,id){const b=button('',()=>switchView(id));",`
const visitTabs=retainedTabs({
 current:()=>view,enter:switchView,
 scroll:id=>id==='cameras'?roomView?.host.shadowRoot?.querySelector('.camera-grid'):id==='access'?panels.access:id==='guests'?guestMeetingRoot:null,
 refresh:async id=>{
  if(id==='room'||id==='cameras')roomView?.tick()
  if(grant?.state==='accepted'&&!cachedVisit)await checkVisit()
 }
})
function tab(name,ic,id){const b=button('',()=>visitTabs.tap(id));`)
js=replace(js,'view=next;app.hidden=',"view=next;document.body.dataset.visitView=next;app.hidden=")
js=replace(js,"app.className='';panels={}","app.className='';delete document.body.dataset.visitView;panels={}")
// Reuse every admission check and the original expiry/recording notice logic.
js=replace(js,'dataTimer=setInterval(tick,1200);poll=setInterval(async()=>{const at=epoch;',`startVisitTimers()}
function startVisitTimers(){clearInterval(dataTimer);clearInterval(poll);dataTimer=setInterval(tick,1200);poll=setInterval(checkVisit,5000)}
async function checkVisit(){const at=epoch;`)
js=replace(js,"'The resident ended this visit.')}},5000)}","'The resident ended this visit.')}}")
js=replace(js,'// A persisted return reuses this JS heap. A closed viewer cannot be ticked','// Revalidate a suspended visit before revealing any room content. Calls')
js=replace(js,'// back to life. Drop its UI and recheck the same visit before remounting.','// and time-limited call reads keep their existing close/remount lifecycle.')
js=replace(js,"  clearData();grant=null;\n  cachedVisit=",`  if(!resume.ended&&!callReadEnabled(grant)&&!callDialog.open&&roomView&&grant){
   document.body.classList.add('visit-suspended')
   clearInterval(dataTimer);clearInterval(poll)
   roomView.pause()
   cachedVisit={...resume,epoch,keep:true}
   status('Connecting')
   return
  }
  clearData();grant=null;
  cachedVisit=`)
js=replace(js,'function clearData(){',"function clearData(){document.body.classList.remove('visit-suspended');")
js=replace(js,"  const ended=prior.ended&&callReadEnabled(g);",`  if(prior.keep&&grant&&g.grantId===grant.grantId&&g.fixture===grant.fixture&&g.preset===grant.preset&&
      g.accessExpires===grant.accessExpires&&JSON.stringify(g.capabilities)===JSON.stringify(grant.capabilities)){
    grant=g
    syncCallRecordingNotice()
    status(g.fixture?'Demo visit':'Connected',!g.fixture)
    roomView.setView(view)
    document.body.classList.remove('visit-suspended')
    startVisitTimers()
    tick()
    return
  }
  const ended=prior.ended&&callReadEnabled(g);`)
js=replace(js,"if(cachedVisit&&!document.hidden)void showVisit();else roomView?.visibilityChanged()", "if(cachedVisit){if(!document.hidden)void showVisit()}else roomView?.visibilityChanged()")
const guestCSS=previous['guest.css'].replaceAll('#68c489','var(--state)').replaceAll('#f17878','var(--alert)').replaceAll('#b42d35','var(--alert)').replaceAll('#67a5ff','var(--brand-primary)')
const files={'index.html':html,'guest.mjs':js,'guest.css':guestCSS+'\n'+ui('visit.css')}
mkdirSync(resolve(to))
const receipts=[]
for(const [path,value] of Object.entries(files)){
 writeFileSync(join(to,path),value,{flag:'wx'})
 receipts.push({path,before:hash(previous[path]),after:hash(value)})
}
writeFileSync(join(to,'guest-static.json'),JSON.stringify({version,receipts},null,2))
console.log('Guest static changes',receipts.map(r=>r.path).join(', '))
