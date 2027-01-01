// Apply the shared UI to a private snapshot of the installed app, never to a checkout.
import {spawnSync} from 'node:child_process'
import {resolve,join,relative,dirname,sep} from 'node:path'
import {readFileSync,writeFileSync,mkdirSync,cpSync,existsSync,readdirSync} from 'node:fs'
import {fileURLToPath} from 'node:url'
import {createHash} from 'node:crypto'
import {integrateContinuity} from './continuity.mjs'
import {sharedCameraFollowup,ownerContinuityFollowup,nativePlaybackFollowup} from './continuity-followup.mjs'
import {presentationFollowup} from './presentation-followup.mjs'
import {cameraGestureFollowup} from './camera-gesture-followup.mjs'
import {harnessLightFollowup} from './harness-light-followup.mjs'
import {recoverNativeVideo,recoverSharedVideo,recoverVideoCSS,recoveryImport,recoveryEntry} from './video-recovery-followup.mjs'
import {mapRecoveryShared,mapRecoveryCSS,mapRecoveryImport,mapRecoveryOwnerHTML,mapRecoveryOwnerManifest,mapRecoveryVersion,mapRecoveryWorker,verifyMapPreimage} from './map-recovery-followup.mjs'
import {startupOwnerAsset,startupVersion,startupWorker} from './owner-startup-followup.mjs'
import {brandPreimage,harnessBrandShell,harnessBrandWorker,harnessBrandManifest,harnessBrandVersion,harnessBrandHostWorker,harnessBrandAssets} from './harness-brand-followup.mjs'
import {negativePreimage,negativeHarnessShell,negativeHarnessManifest,negativeHarnessVersion,negativeHarnessWorker,negativeHarnessAssets} from './harness-negative-followup.mjs'
import {restorePreimage,restoreHarnessShell,restoreHarnessManifest,restoreHarnessVersion,restoreHarnessWorker,restoreHarnessAssets} from './harness-restore-followup.mjs'
import {ownerSunAsset,ownerSunJS,ownerSunStamp,ownerSunCorrection,ownerSunCorrectionStamp,ownerSunSafeAreaAsset,ownerSunSafeAreaStamp} from './owner-sun-followup.mjs'
import {startupViewportAsset,viewportPwa,earlyViewportStartup,startupViewportStamp} from './owner-startup-viewport-followup.mjs'
import {ownerContentAsset,ownerContentStamp} from './owner-content-followup.mjs'
import {promptPreimage,recoverVideoPrompt,promptSharedImport,promptEntry,promptVersion,promptWorker} from './video-prompt-followup.mjs'
import {startupStabilityJS,startupStabilityHTML,startupStabilityStamp} from './owner-startup-stability-followup.mjs'
import {ownerAudioEntry,ownerAudioModule,ownerAudioStamp} from './owner-audio-autosave-followup.mjs'
import {stripPreimage,nativeRoomFilmstrip,nativeRoomFilmstripCSS,filmstripSharedImport,filmstripEntry,filmstripVersion,filmstripWorker} from './room-filmstrip-followup.mjs'
import {sunDefaultAsset} from './sun-default-followup.mjs'
import {metadataPreimage,metadataShared,metadataCSS,metadataSharedImport,metadataEntry,metadataVersion,metadataWorker} from './feed-metadata-followup.mjs'
import {revealPreimage,revealShared,revealCSS,revealEarly,revealSharedImport,revealEntry,revealVersion,revealWorker} from './tap-reveal-followup.mjs'
import {headerStatusAsset} from './header-status-followup.mjs'
import {progressPreimage,progressShared,progressSharedImport,progressEntry,progressVersion,progressWorker} from './room-progress-followup.mjs'
import {homePreimage,homeApp,homeHTML,homePWA,homeEarly,homeVersion,homeWorker} from './housebot-home-followup.mjs'
import {homePolishApp,homePolishHTML,homePolishComponent,homePolishCSS,homePolishVersion,homePolishWorker} from './housebot-home-polish-followup.mjs'
import {homeSolidJS,homeSolidCSS,homeSourceLessJS,homeSourceLessCSS,homeStepApp,homeStepHTML,homeStepVersion,homeStepWorker} from './housebot-home-controls-followup.mjs'
import {housebotSansHTML,housebotSansVersion,housebotSansWorker} from './housebot-sans-followup.mjs'
import {homeSummaryJS,homeSummaryApp,homeSummaryHTML,homeSummaryVersion,homeSummaryWorker} from './housebot-home-summary-followup.mjs'
import {stationSummaryPresentation} from './station-summary-extract.mjs'
import {paceApp,paceVersion,paceHTML,paceWorker,pacePlayer,paceCSS,paceSummary} from './housebot-home-pace-followup.mjs'
import {stationPaceVisual} from './station-pace-visual-extract.mjs'
import {storageApp,storageVersion,storageHTML,storageWorker,storagePlayer,storageCSS,storageSummary} from './housebot-home-storage-followup.mjs'
import {stationPaceVisual as stationSummaryVisual} from './station-summary-visual-extract.mjs'
import {colorApp,colorVersion,colorHTML,colorWorker,colorPlayer,colorCSS,colorSummary} from './housebot-home-pace-color-followup.mjs'
import {solarEntry,ownerEntry,captureLauncher,solarSource,capture285} from './housebot-sun-capture-followup.mjs'
import {captureVersion,appVersion,solar286Entry,solar286,workerVersion} from './housebot-acoustic-capture-followup.mjs'
import {applySensorSettings} from './sensor-settings-followup.mjs'
import {applyOwnerQr290,verifyOwnerQr290} from './owner-qr-followup.mjs'
import {applyHarnessNav291,verifyHarnessNav291} from './harness-nav-followup.mjs'
const root=fileURLToPath(new URL('../',import.meta.url))
const tool=file=>join(root,'tools',file)
const read=p=>readFileSync(p,'utf8')
const [original,output,next]=process.argv.slice(2)
const base=resolve(original),stage=resolve(output)
if(!next||!/^\d{4}\.\d\d\.\d\d\.\d+$/.test(next))throw Error('Supply a version to the static release tool')
if(existsSync(stage)||stage.startsWith(root)||stage.startsWith(base+sep))throw Error('Use a fresh private release directory')
function run(script,...args){
 const res=spawnSync(process.execPath,[script,...args],{encoding:'utf8',windowsHide:true})
 if(res.status!==0)throw Error(res.stderr.slice(0,800))
 return JSON.parse(res.stdout)
}
const installer=join(root,'modules/desktop/messages/static-release.mjs')
const before=run(installer,'check',base)
if(Number(next.split('.').at(-1))<=Number(before.worker))throw Error('Advance the installed cache generation')
const site=join(stage,'site')
mkdirSync(stage,{recursive:false})
cpSync(base,site,{recursive:true})
const sensorMode=process.argv.includes('--sensor-only')
const followupMode=process.argv.includes('--continuity-followup')
const presentationMode=process.argv.includes('--presentation-followup')
const gestureMode=process.argv.includes('--gesture-followup')
const harnessMode=process.argv.includes('--harness-followup')
const recoveryMode=process.argv.includes('--video-recovery-followup')
const mapMode=process.argv.includes('--map-recovery-followup')
const startupMode=process.argv.includes('--owner-startup-followup')
const brandMode=process.argv.includes('--harness-brand-followup')
const negativeMode=process.argv.includes('--harness-negative-followup')
const restoreMode=process.argv.includes('--harness-restore-followup')
const sunMode=process.argv.includes('--owner-sun-followup')
const sunCorrectionMode=process.argv.includes('--owner-sun-correction')
const sunSafeMode=process.argv.includes('--owner-sun-safe-area')
const viewportMode=process.argv.includes('--owner-startup-viewport')
const ownerContentMode=process.argv.includes('--owner-content-followup')
const promptMode=process.argv.includes('--video-prompt-followup')
const stabilityMode=process.argv.includes('--owner-startup-stability')
const ownerAudioMode=process.argv.includes('--owner-audio-autosave')
const filmstripMode=process.argv.includes('--room-filmstrip-followup')
const sunDefaultMode=process.argv.includes('--sun-default-followup')
const metadataMode=process.argv.includes('--feed-metadata-followup')
const revealMode=process.argv.includes('--tap-reveal-followup')
const headerStatusMode=process.argv.includes('--header-status-followup')
const roomProgressMode=process.argv.includes('--room-progress-followup')
const homeMusicMode=process.argv.includes('--home-music-followup')
const homePolishMode=process.argv.includes('--home-polish-followup')
const homeSolidMode=process.argv.includes('--home-controls-followup')
const homeSourceLessMode=process.argv.includes('--home-source-less-followup')
const housebotSansMode=process.argv.includes('--housebot-sans-followup')
const homeSummaryMode=process.argv.includes('--home-summary-followup')
const homePaceMode=process.argv.includes('--home-pace-followup')
const homeStorageMode=process.argv.includes('--home-storage-followup')
const homePaceColorMode=process.argv.includes('--home-pace-color-followup')
const sunCaptureMode=process.argv.includes('--housebot-sun-capture-followup')
const acousticCaptureMode=process.argv.includes('--acoustic-capture-followup')
const partialCaptureMode=process.argv.includes('--partial-capture-followup')
const sensorSettingsMode=process.argv.includes('--sensor-settings-followup')
const ownerQrMode=process.argv.includes('--owner-qr-followup')
let ownerQrExpected=null
const harnessNavMode=process.argv.includes('--harness-nav-followup')
let harnessNavExpected=null
if((followupMode||presentationMode||gestureMode||harnessMode||recoveryMode||mapMode||startupMode||brandMode||negativeMode||restoreMode||sunMode||sunCorrectionMode||sunSafeMode||viewportMode||ownerContentMode||promptMode||stabilityMode||ownerAudioMode||filmstripMode||sunDefaultMode||metadataMode||revealMode||headerStatusMode||roomProgressMode||homeMusicMode||homePolishMode||homeSolidMode||homeSourceLessMode||housebotSansMode||homeSummaryMode||homePaceMode||homeStorageMode||homePaceColorMode||sunCaptureMode||acousticCaptureMode||partialCaptureMode||sensorSettingsMode||ownerQrMode||harnessNavMode)&&(sensorMode||process.argv.includes('--include-sensor')))throw Error('Separate sensor update from camera continuity')
const brand=sensorMode||followupMode||presentationMode||gestureMode||harnessMode||recoveryMode||mapMode||startupMode||brandMode||negativeMode||restoreMode||sunMode||sunCorrectionMode||sunSafeMode||viewportMode||ownerContentMode||promptMode||stabilityMode||ownerAudioMode||filmstripMode||sunDefaultMode||metadataMode||revealMode||headerStatusMode||roomProgressMode||homeMusicMode||homePolishMode||homeSolidMode||homeSourceLessMode||housebotSansMode||homeSummaryMode||homePaceMode||homeStorageMode||homePaceColorMode||sunCaptureMode||acousticCaptureMode||partialCaptureMode||sensorSettingsMode||ownerQrMode||harnessNavMode?[]:run(tool('installed-ui.mjs'),site,'--deployed-site')
function edit(name,modify){
 const path=join(site,name),source=read(path)
 const after=modify(source)
 if(after===source)throw Error('Expected client integration point changed in '+name)
 writeFileSync(path,after)
}
function one(source,from,to){
 if(source.split(from).length!==2)throw Error('Review current integration point '+from.slice(0,42))
 return source.replace(from,()=>to)
}
if(sensorMode||process.argv.includes('--include-sensor')){
 // A sensor-only release starts from the currently deployed client receipt.
 // Use the original updater and stamper. Do not start or stop an input here.
 const index=JSON.parse(read(join(root,'modules/browser.json')))
 const folder='public/housebot/sensor/'
 const files=['sensors.mjs','sensor-browser-livekit-producer.candidate.mjs']
 const worker=read(join(site,folder,'worker.js'))
 const current=worker.match(/const VERSION='(\d+)'/)?.[1]
 if(!current)throw Error('Read the existing sensor cache version first')
 const version=String(Number(current)+1)
 for(const file of files){
   const src=index[folder+file]
   if(!src||src.bindings?.length)throw Error('Expected mapped portable sensor source')
   const input=read(join(root,src.file))
   writeFileSync(join(site,folder+file),input)
   brand.push(folder+file)
 }
 for(const name of ['index.html','app.mjs','worker.js']){
   const file=folder+name
   edit(file,s=>s.replaceAll('sensors.mjs?v='+current,'sensors.mjs?v='+version)
     .replaceAll('app.mjs?v='+current,'app.mjs?v='+version)
     .replace("release:'"+current+"'","release:'"+version+"'")
     .replace("VERSION='"+current+"'","VERSION='"+version+"'")
     .replace("housebot-portable-sensor-v"+current+"'","housebot-portable-sensor-v"+version+"'"))
   brand.push(file)
 }
 const nextWorker=read(join(site,folder+'worker.js'))
 if(!nextWorker.includes("VERSION='"+version+"'")||!nextWorker.includes('sensors.mjs?v='+version)||
    !nextWorker.includes('app.mjs?v='+version)||!nextWorker.includes('housebot-portable-sensor-v'+version))throw Error('Inconsistent sensor release')
 console.log('Sensor cache transition',current,version)
}
if(harnessNavMode){
 if(before.marker!=='2027.01.01.290'||next!=='2027.01.01.291')throw Error('Verify exact prior Harness navigation release');
 harnessNavExpected=applyHarnessNav291(root,base,site,brand)
}else if(ownerQrMode){
 if(before.marker!=='2027.01.01.289'||next!=='2027.01.01.290')throw Error('Verify exact prior owner QR release');
 ownerQrExpected=applyOwnerQr290(root,base,site,brand)
}else if(sensorSettingsMode){
 if(before.marker!=='2027.01.01.288'||next!=='2027.01.01.289')throw Error('Verify exact prior 289 sensor settings source');
 applySensorSettings(root,base,site,brand)
}else if(partialCaptureMode){
 if(before.marker!=='2027.01.01.287'||next!=='2027.01.01.288')throw Error('Verify exact previous partial capture release');
 const apply=(path,fn,expected,after)=>{edit(path,s=>homePreimage(fn(homePreimage(s,expected)),after));brand.push(path)};
 const add=(path,text,expected)=>{writeFileSync(join(site,path),homePreimage(text,expected),{flag:'wx'});brand.push(path)};
 const patch=JSON.parse(read(join(root,'tools/ui-releases/288/capture-patches.json')));
 apply("public/housebot/app.mjs",s=>captureVersion(s,287,288),"2db6091faa129a3523e905f2a3dadbc13bf5030e952c7a47aaaefb314b39f793","a15d5a9f8071ee3ca9ff2370911cce0462fbf3cbc97ab8de06331a562e8e38fd");
 apply("public/housebot/root-app.mjs",s=>captureVersion(s,287,288),"fa9a1f50c28a699e6b1493f2f24dc84c4fa815170b2f0c16934b3a9d5ee76f8e","ccf8b588545cb60f198723b68a52334568db41bc8e1c5ea2a90bb7e666b929ae");
 apply("public/housebot/index.html",s=>appVersion(s,287,288),"91ae9f77d0d1ffc96de776636ee71e4953f6a2c283592224503de317e28f06d0","d66d764be39eca1463a68cabfb583ef4879f515ffa1373a8846d49849803fc7b");
 apply("public/housebot/root.html",s=>appVersion(s,287,288),"d9d3b3937c3098ef24b3ebfc8276bb4a282318ae16eee44ebec1bf009ce52906","789feb10c3100ea1d1dd469fef3385406e4158af69467a85496f314399d71245");
 apply("public/harness-app.mjs",s=>appVersion(s,287,288),"1d4e6e1bd07e5fa64858590078c6f314e32243293081f643b6a489b4a8e6f548","4f341e2efa1b21e3e1698607071ceed475bc75aa15111a24e1539a9b85477e94");
 apply("public/harness-new-shell.html",s=>appVersion(s,287,288),"6faa6282cc962a1ae067e3aba718c035c664295e0eb191ccc62c0a3a723cb570","412acb2d8c06f6b7c2bf1c6efe6fe3ec9c07dfcb5cf482e2a377bf12c33f8b38");
 apply("public/host-layout-worker.js",s=>workerVersion(s,287,288),"40e867e4e2f20c4a16c7cf6ffbcd6a1b2687491a76df75524f486c03f35c1013","2c30f367ba9df99a601925290b002210aba380410f100ea5385dee39f8775003");
 add('public/housebot/room-capture-288.mjs',capture285(homePreimage(read(join(base,'public/housebot/room-capture-287.mjs')),'a7c81d9312cbc75b9b24fa2e59cf4d1d2d5593c4b9cb1bbc5733d1b5d444b065'),patch.capture),'ed93562c695a1647ebef4439a4d739cd10d93df9bcae74b284b9efdda202ddaa');
 add('public/housebot/room-capture-transfer-288.mjs',capture285(homePreimage(read(join(base,'public/housebot/room-capture-transfer.mjs')),'c44260e7f5c662675d1117ed10157806f2cdeff81035d03c83d282c265517265'),patch.transfer),'13c3492030209ba7d9c6b0cc8758a9339dfbec71396d8899c4171c867e9bf0c7');
 add('public/housebot/room-capture-music-288.mjs',capture285(homePreimage(read(join(base,'public/housebot/room-capture-music-287.mjs')),'f8e3048d31b7bd99557e70f2d4efb308da9e24022e016f51ecbd0b2f9c0a66d9'),patch.music),'2e41dc171313bcde68811f845d014f39f237cc5f5ff8d30a960091bd12f73c82');
 add('public/housebot/capture-signals-288.mjs',read(join(root,'tools/ui-releases/288/capture-signals-288.mjs')),'b43dd67f63adc83faf86cad5c58a136672b6efdab75db0d416b2490f2f0cbca3');
}else if(acousticCaptureMode){
 const generation=Number(next.split('.').at(-1)),priorGeneration=generation-1;
 if(![286,287].includes(generation)||before.marker!=='2027.01.01.'+priorGeneration)throw Error('Verify exact prior acoustic release');
 const apply=(path,fn,expected,after)=>{edit(path,s=>homePreimage(fn(homePreimage(s,expected)),after));brand.push(path)};
 const add=(path,text,expected)=>{writeFileSync(join(site,path),homePreimage(text,expected),{flag:'wx'});brand.push(path)};
 const patch=JSON.parse(read(join(root,'tools/ui-releases',String(generation),'capture-patches.json')));
 if(generation===286){
  apply("public/housebot/app.mjs",s=>captureVersion(s,285,286),"87c89a4e3681c25f20bde8c751e641b8f1e137c9cf3555cfae8b8f42c28f6eb4","06e49e0de3c029793331795e780ab638be6613500c007d6c1de2846a5a8e6864");
  apply("public/housebot/root-app.mjs",s=>captureVersion(s,285,286),"0824e2210abada86070d98229dee997ca5e29efd1d7f89dce323829ec5226c69","7fcee969f37d9892b6bf954ea9a437de626bceda6bf805f94157e2066c413108");
  apply("public/housebot/index.html",s=>appVersion(solar286Entry(s),285,286),"e8d9f812e3cf6f5cbf136a65d44bfb57e934ee697715bc1ec181c36e19f2c4f5","40075ed35e2bdbf5b762e0eaa591866e2d3bdb503a7728ed1c388394e425f5b2");
  apply("public/housebot/root.html",s=>appVersion(solar286Entry(s),285,286),"fddb34bac588ab4bbf4f3029ab56bdbbe48dd123e0a884f6f950e8d63eb2f5de","c7c1632b8c78e4c7fa9716ac0048d29830a13c3e666f187859905967a6f0b807");
  apply("public/harness-app.mjs",s=>appVersion(s,285,286),"6a78cd00631de97bf7c6ccc28222594f565c1ef25e34bd7f7405b0411911ddc7","2178ed2be8c2d1ed6111153aa63717bf6d921c795245ca28f9ca8fdc4398be86");
  apply("public/harness-new-shell.html",s=>appVersion(s,285,286),"4b3fdbb3f2ccbd44dc50225ab2005f80a145985ff0f59ce7ae060ad9915b0981","47b9a315c71ae06ec1526c083773aa1db4645e1fc02fbfb0d55eae8edb1a3c23");
  apply("public/host-layout-worker.js",s=>workerVersion(s,285,286),"867ee308d4c44de81a1da2fcbdbf7b4ebdb433ef60d1c768e2fb67d36dc1fc0b","ef56b07227fb91befb61b974e581095a9ab6a78d88d03287719a180188e840d1");
  add('public/housebot/room-capture-286.mjs',capture285(homePreimage(read(join(base,'public/housebot/room-capture-285.mjs')),'bc32881ba60dee31c3a3382e336dd03b2dc0d86309c3eedbebade1959fb383bb'),patch),'ac3599b70bd0d4a6b93e022620ce6473ef6ece7907cc4cc5cce8fc0856d9859c');
  add('public/housebot/room-capture-music.mjs',read(join(root,'tools/ui-releases/286/room-capture-music.mjs')),'28cac224ee1b3a7666a7bfb417aa1124a42973255e5d8e3b808fda53dcd87948');
  add('public/housebot/housebot-sun-286.js',solar286(homePreimage(read(join(base,'public/housebot/housebot-sun-285.js')),'159e6f84b2c2cae11c065a8369ce9473f0e023c6e5ebc32ac874136761d6ee49')),'1e883acecd51f41099b2760c3bb23efdd20101b0dda98d0120585a7f4926ad9d');
 }
 if(generation===287){
  apply("public/housebot/app.mjs",s=>captureVersion(s,286,287),"06e49e0de3c029793331795e780ab638be6613500c007d6c1de2846a5a8e6864","2db6091faa129a3523e905f2a3dadbc13bf5030e952c7a47aaaefb314b39f793");
  apply("public/housebot/root-app.mjs",s=>captureVersion(s,286,287),"7fcee969f37d9892b6bf954ea9a437de626bceda6bf805f94157e2066c413108","fa9a1f50c28a699e6b1493f2f24dc84c4fa815170b2f0c16934b3a9d5ee76f8e");
  apply("public/housebot/index.html",s=>appVersion(s,286,287),"40075ed35e2bdbf5b762e0eaa591866e2d3bdb503a7728ed1c388394e425f5b2","91ae9f77d0d1ffc96de776636ee71e4953f6a2c283592224503de317e28f06d0");
  apply("public/housebot/root.html",s=>appVersion(s,286,287),"c7c1632b8c78e4c7fa9716ac0048d29830a13c3e666f187859905967a6f0b807","d9d3b3937c3098ef24b3ebfc8276bb4a282318ae16eee44ebec1bf009ce52906");
  apply("public/harness-app.mjs",s=>appVersion(s,286,287),"2178ed2be8c2d1ed6111153aa63717bf6d921c795245ca28f9ca8fdc4398be86","1d4e6e1bd07e5fa64858590078c6f314e32243293081f643b6a489b4a8e6f548");
  apply("public/harness-new-shell.html",s=>appVersion(s,286,287),"47b9a315c71ae06ec1526c083773aa1db4645e1fc02fbfb0d55eae8edb1a3c23","6faa6282cc962a1ae067e3aba718c035c664295e0eb191ccc62c0a3a723cb570");
  apply("public/host-layout-worker.js",s=>workerVersion(s,286,287),"ef56b07227fb91befb61b974e581095a9ab6a78d88d03287719a180188e840d1","40e867e4e2f20c4a16c7cf6ffbcd6a1b2687491a76df75524f486c03f35c1013");
  add('public/housebot/room-capture-287.mjs',capture285(homePreimage(read(join(base,'public/housebot/room-capture-286.mjs')),'ac3599b70bd0d4a6b93e022620ce6473ef6ece7907cc4cc5cce8fc0856d9859c'),patch),'a7c81d9312cbc75b9b24fa2e59cf4d1d2d5593c4b9cb1bbc5733d1b5d444b065');
  add('public/housebot/room-capture-music-287.mjs',read(join(root,'tools/ui-releases/287/room-capture-music.mjs')),'f8e3048d31b7bd99557e70f2d4efb308da9e24022e016f51ecbd0b2f9c0a66d9');
 }
}else if(sunCaptureMode){
 if(before.marker!=='2027.01.01.284'||next!=='2027.01.01.285')throw Error('Verify exact prior 285 release');
 const apply=(path,fn,expected,after)=>{edit(path,s=>homePreimage(fn(homePreimage(s,expected)),after));brand.push(path)};
 const add=(path,text,expected)=>{writeFileSync(join(site,path),homePreimage(text,expected),{flag:'wx'});brand.push(path)};
 const patches=JSON.parse(read(join(root,'tools/ui-releases/285/capture-patches.json')));
 apply("public/housebot/app.mjs",captureLauncher,"f358a68614c63988192ebf79974ad17851db1dc8186258a022a5bb8b6f836c9c","87c89a4e3681c25f20bde8c751e641b8f1e137c9cf3555cfae8b8f42c28f6eb4");
 apply("public/housebot/root-app.mjs",captureLauncher,"a01f1cd5f0f3d079ab27217b469c6603d91406be36f4e8668f435b8b591f8214","0824e2210abada86070d98229dee997ca5e29efd1d7f89dce323829ec5226c69");
 apply("public/housebot/index.html",ownerEntry,"58ca64d5a7a9b3247c6820d49defaac51c887c3ef29b7afdd6a65cacaedbeed3","e8d9f812e3cf6f5cbf136a65d44bfb57e934ee697715bc1ec181c36e19f2c4f5");
 apply("public/housebot/root.html",ownerEntry,"409fd1fbe57ed01aacd1e24619be3fb53941c2907e581bfc7b177c5b2bd1d851","fddb34bac588ab4bbf4f3029ab56bdbbe48dd123e0a884f6f950e8d63eb2f5de");
 apply("public/harness-app.mjs",s=>one(s,'2027.01.01.284','2027.01.01.285'),"0a011bec0593cd2606beb3dc7fc843884d661f6b5d787b2a38def093e3ee1118","6a78cd00631de97bf7c6ccc28222594f565c1ef25e34bd7f7405b0411911ddc7");
 apply("public/harness-new-shell.html",s=>one(s,'2027.01.01.284','2027.01.01.285'),"abf1f46ee52afdbc8ad7defd81a5a71394ebd6a815d49a68910a322dd029b753","4b3fdbb3f2ccbd44dc50225ab2005f80a145985ff0f59ce7ae060ad9915b0981");
 apply("public/host-layout-worker.js",s=>one(s,'th-shell-new-host-284','th-shell-new-host-285'),"70dabe637aa96e5acd7831c1c542bd7b6d1267833f6ea5b0b4667f44c17e2e0b","867ee308d4c44de81a1da2fcbdbf7b4ebdb433ef60d1c768e2fb67d36dc1fc0b");
 apply("public/housebot/room-capture-transfer.mjs",s=>capture285(s,patches.transfer),"eda6ff1625d5608ee89547e8c2220123eb90bb3ff200380141a2d02804cef667","c44260e7f5c662675d1117ed10157806f2cdeff81035d03c83d282c265517265");
 apply("public/housebot/housebot-home-284.css",s=>capture285(s,patches.selector),"ba72d86d540afa949d06036bd05784a25787cb962bc4ad55169c8fdee47b4979","5d6f9c177b93e52cc90d51b6a022f1ba7008e64ebb8166c344b7b93970d1e815");
 add('public/housebot/room-capture-285.mjs',capture285(homePreimage(read(join(root,'modules/client-browser/public/housebot/room-capture.mjs')),'11c097eaaaa6a22de8bdaeec8aec09689208e875c7bdbd558bf4305eed566bda'),patches.capture),'bc32881ba60dee31c3a3382e336dd03b2dc0d86309c3eedbebade1959fb383bb');
 add('public/housebot/housebot-sun-285.js',solarSource(read(join(root,'tools/ui-releases/285/station-generic-solar.mjs')),read(join(root,'packages/ui/housebot-sun-285.js.in'))),'159e6f84b2c2cae11c065a8369ce9473f0e023c6e5ebc32ac874136761d6ee49');
}else if(homePaceColorMode){
 if(before.marker!=='2027.01.01.283'||next!=='2027.01.01.284')throw Error('Verify exact prior Home pace color release');
 const apply=(path,fn,expected,after)=>{edit(path,s=>homePreimage(fn(homePreimage(s,expected)),after));brand.push(path)};
 const add=(path,text,expected)=>{writeFileSync(join(site,path),homePreimage(text,expected),{flag:'wx'});brand.push(path)};
 const station=join(root,'modules/station/experimental');const v=stationSummaryVisual(read(join(root,'tools/ui-releases/284/index.html')),read(join(root,'tools/ui-releases/284/station-generic-summary.mjs')),read(join(root,'tools/ui-releases/284/station-generic.css')),read(join(station,'station.css')));
 apply("public/housebot/app.mjs",colorApp,"83770a5a266768909272b776adbf0b4e4d5b66df67c4d015826086e85835ad9f","f358a68614c63988192ebf79974ad17851db1dc8186258a022a5bb8b6f836c9c");
 apply("public/housebot/root-app.mjs",colorApp,"dbc5bb23a4118d685756d291717ef13c09a875e151fce8a5f26c846c29597b35","a01f1cd5f0f3d079ab27217b469c6603d91406be36f4e8668f435b8b591f8214");
 apply("public/housebot/index.html",colorHTML,"cd0ce8787b1b0dade3d4f9c5cbcd69765b09bf008d0ab4b413b02a5b5926bb58","58ca64d5a7a9b3247c6820d49defaac51c887c3ef29b7afdd6a65cacaedbeed3");
 apply("public/housebot/root.html",colorHTML,"12377c721bd2a1cd334ef7204e64ab24b75c00a947ec33a6a88cab386e5ae02b","409fd1fbe57ed01aacd1e24619be3fb53941c2907e581bfc7b177c5b2bd1d851");
 apply("public/harness-app.mjs",colorVersion,"fa12068ebb6bd76ec2faa792d2e14dc322adca96f8789cb474c50c45ababf15c","0a011bec0593cd2606beb3dc7fc843884d661f6b5d787b2a38def093e3ee1118");
 apply("public/harness-new-shell.html",colorVersion,"e0b3ab21abc82e99decf2af2e4c9fa5d8a3b27569aac2533e37d47429a43204d","abf1f46ee52afdbc8ad7defd81a5a71394ebd6a815d49a68910a322dd029b753");
 apply("public/host-layout-worker.js",colorWorker,"e506f3eea066da797c7370ae425641193dad0ef2a6af448596bfa60dc386b70b","70dabe637aa96e5acd7831c1c542bd7b6d1267833f6ea5b0b4667f44c17e2e0b");
 add("public/housebot/station-summary-visual-284.mjs",v.js,"19ffc1145057bec4ea4d0df47d68f24c1258e0da9eb461e19a47e4391d4f5cd4");
 add("public/housebot/home-station-summary-284.mjs",colorSummary(read(join(base,'public/housebot/home-station-summary-283.mjs'))),"0fd797ac0d8585bc15ddcd0fc46b702526e1c004d08f709eeb74d115c37491c7");
 add("public/housebot/housebot-home-284.mjs",colorPlayer(read(join(base,'public/housebot/housebot-home-283.mjs'))),"2a0c1bf1109fe9830330b0bb1a5e114d514bdd5e6a866fb5ec3594b0b563814e");
 add("public/housebot/housebot-home-284.css",colorCSS(read(join(base,'public/housebot/housebot-home-283.css')),v.css),"ba72d86d540afa949d06036bd05784a25787cb962bc4ad55169c8fdee47b4979");
}else if(homeStorageMode){
 if(before.marker!=='2027.01.01.282'||next!=='2027.01.01.283')throw Error('Verify exact prior Home storage release');
 const apply=(path,fn,expected,after)=>{edit(path,s=>homePreimage(fn(homePreimage(s,expected)),after));brand.push(path)};
 const add=(path,text,expected)=>{writeFileSync(join(site,path),homePreimage(text,expected),{flag:'wx'});brand.push(path)};
 const station=join(root,'modules/station/experimental');const v=stationSummaryVisual(read(join(root,'tools/ui-releases/283/index.html')),read(join(root,'tools/ui-releases/283/station-generic-summary.mjs')),read(join(root,'tools/ui-releases/283/station-generic.css')),read(join(station,'station.css')));
 apply("public/housebot/app.mjs",storageApp,"cef0b5404f1268bf8c393963a52a8ae75b418eaf4ce1cfb75e9ddeb6f6d0dac7","83770a5a266768909272b776adbf0b4e4d5b66df67c4d015826086e85835ad9f");
 apply("public/housebot/root-app.mjs",storageApp,"fdf74c744ee0c02a19dba44e6e9c198ab089311028071b3e504a95282fc924ab","dbc5bb23a4118d685756d291717ef13c09a875e151fce8a5f26c846c29597b35");
 apply("public/housebot/index.html",storageHTML,"83ed2523d3fbfd5016fbc9c608174625bfc5f3562b4e45d3c62e4eb995bc881f","cd0ce8787b1b0dade3d4f9c5cbcd69765b09bf008d0ab4b413b02a5b5926bb58");
 apply("public/housebot/root.html",storageHTML,"262820714cb73838f9f0926cd807b7faadfe71bfc6b5a0a3cdf346e8cef12ed1","12377c721bd2a1cd334ef7204e64ab24b75c00a947ec33a6a88cab386e5ae02b");
 apply("public/harness-app.mjs",storageVersion,"02dc2f8aca426fe993fa39d356e056efff8f0bf2272e012aa06e417040548709","fa12068ebb6bd76ec2faa792d2e14dc322adca96f8789cb474c50c45ababf15c");
 apply("public/harness-new-shell.html",storageVersion,"254bbd630b2c439cb2b0b6eb688d03a3725627e3d0d5a6997e34efb7d9ffadbd","e0b3ab21abc82e99decf2af2e4c9fa5d8a3b27569aac2533e37d47429a43204d");
 apply("public/host-layout-worker.js",storageWorker,"a99e76dc8eb0509f9d82217e93a19e05ff724834d7bb9af1189b932f1e48526e","e506f3eea066da797c7370ae425641193dad0ef2a6af448596bfa60dc386b70b");
 add("public/housebot/station-summary-visual-283.mjs",v.js,"ef431889290e0d604c1c03fcfc30b65be8b51217a30643653b95f50afc652c05");
 add("public/housebot/home-station-summary-283.mjs",storageSummary(read(join(base,'public/housebot/home-station-summary-282.mjs'))),"5036eb84b64b9fe2d8dd79eb528c57f8ba700c0f009ac960010b593c7819dff1");
 add("public/housebot/housebot-home-283.mjs",storagePlayer(read(join(base,'public/housebot/housebot-home-282.mjs'))),"bb355494e342c55164c143262ba833beaaed49abeb8e2084af0c84cb7be81f7d");
 add("public/housebot/housebot-home-283.css",storageCSS(read(join(base,'public/housebot/housebot-home-282.css')),v.css),"80815d6bc775dcd6834ab29087d1f644962c82624437a9a8fd6b02f5aa36f1ea");
}else if(homePaceMode){
 if(before.marker!=='2027.01.01.281'||next!=='2027.01.01.282')throw Error('Verify exact prior Home pace release');
 const apply=(path,fn,expected,after)=>{edit(path,s=>homePreimage(fn(homePreimage(s,expected)),after));brand.push(path)};
 const add=(path,text,expected)=>{writeFileSync(join(site,path),homePreimage(text,expected),{flag:'wx'});brand.push(path)};
 const station=join(root,'modules/station/experimental');const v=stationPaceVisual(read(join(root,'tools/ui-releases/282/index.html')),read(join(root,'tools/ui-releases/281/station-generic-summary.mjs')),read(join(root,'tools/ui-releases/282/station-generic.css')),read(join(station,'station.css')));
 apply("public/housebot/app.mjs",paceApp,"68c7af349b5f21f1f0da031aaa954cba2a9bb5f649894fd9cdb24a1a1ae6eb1e","cef0b5404f1268bf8c393963a52a8ae75b418eaf4ce1cfb75e9ddeb6f6d0dac7");
 apply("public/housebot/root-app.mjs",paceApp,"dba017eedd39e6aa2f8668746757f63b63438ffbcc790e16053c8e6674ac9593","fdf74c744ee0c02a19dba44e6e9c198ab089311028071b3e504a95282fc924ab");
 apply("public/housebot/index.html",paceHTML,"f10685f8c8ff96a6c9d682225e75b585fe672f5a6bc718dae00be7fb7961ad6b","83ed2523d3fbfd5016fbc9c608174625bfc5f3562b4e45d3c62e4eb995bc881f");
 apply("public/housebot/root.html",paceHTML,"c4bac9c9bea50f1bf7d35fdaeef1c8aff6ebf8e8477192914ae9191fa2ea297c","262820714cb73838f9f0926cd807b7faadfe71bfc6b5a0a3cdf346e8cef12ed1");
 apply("public/harness-app.mjs",paceVersion,"1d61a5e33df1a4826ef69cd80338491bd94bfd754513757c49641e44e23d41b7","02dc2f8aca426fe993fa39d356e056efff8f0bf2272e012aa06e417040548709");
 apply("public/harness-new-shell.html",paceVersion,"f9b77a1eea4a1b7cae0238bc8d9763ff0a4d811b2b12b10189722e5429d9dc42","254bbd630b2c439cb2b0b6eb688d03a3725627e3d0d5a6997e34efb7d9ffadbd");
 apply("public/host-layout-worker.js",paceWorker,"51c635e2274db58b869b91e8beca9ebb53f0989b1330897b8a21a87584c2b841","a99e76dc8eb0509f9d82217e93a19e05ff724834d7bb9af1189b932f1e48526e");
 add("public/housebot/station-pace-visual-282.mjs",v.js,"aa02e05aab5c619530dd3c781eb70952f2271adcbcac7301f39021af90fcd6a6");
 add("public/housebot/home-station-summary-282.mjs",paceSummary(read(join(base,'public/housebot/home-station-summary-281.mjs'))),"a668bc78084ed6a787d39ac81dda5d923227996e56e037901c86d11a4c2a104e");
 add("public/housebot/housebot-home-282.mjs",pacePlayer(read(join(base,'public/housebot/housebot-home-281.mjs'))),"3b84e72f7883abccf291fa1695ccb1c251721f73f64cd1321a6c8d01edf98d50");
 add("public/housebot/housebot-home-282.css",paceCSS(read(join(base,'public/housebot/housebot-home-281.css')),v.css),"f5cb0a6bc7314ef8b7e77429cdf34b28362e7fce3f7e398242cfa278efe89a94");
}else if(homeSummaryMode){
 if(before.marker!=='2027.01.01.280'||next!=='2027.01.01.281')throw Error('Verify exact prior Home summary release');
 const apply=(path,fn,expected,after)=>{edit(path,s=>homePreimage(fn(homePreimage(s,expected)),after));brand.push(path)};
 const add=(path,text,expected)=>{writeFileSync(join(site,path),homePreimage(text,expected),{flag:'wx'});brand.push(path)};
 apply("public/housebot/app.mjs",homeSummaryApp,"2141e47616e36d2b823cfc61a23e76d44146437fe611ee0c2a5e0f7ab47502fb","68c7af349b5f21f1f0da031aaa954cba2a9bb5f649894fd9cdb24a1a1ae6eb1e");
 apply("public/housebot/root-app.mjs",homeSummaryApp,"e8ce58189a9b7a2fd408f31e765b3cadebf884f9633f16bc05290f6f4aeb5d0c","dba017eedd39e6aa2f8668746757f63b63438ffbcc790e16053c8e6674ac9593");
 apply("public/housebot/index.html",homeSummaryHTML,"93f1d956142ebdfbdef20a2e785546fa57efe4d7a6741960396261d380f84471","f10685f8c8ff96a6c9d682225e75b585fe672f5a6bc718dae00be7fb7961ad6b");
 apply("public/housebot/root.html",homeSummaryHTML,"c27ec04bf4647df59c63e22b4db75d949f216904117ac8cf016911a6dc3befd1","c4bac9c9bea50f1bf7d35fdaeef1c8aff6ebf8e8477192914ae9191fa2ea297c");
 apply("public/harness-app.mjs",homeSummaryVersion,"a89a719c8c7b876983a9e67421b64cef622b5ed6905f243cc2f8b0f42620a519","1d61a5e33df1a4826ef69cd80338491bd94bfd754513757c49641e44e23d41b7");
 apply("public/harness-new-shell.html",homeSummaryVersion,"f7d4ee0cadd608067e17e34fc98a5073b298d6d213f56cf8342322e4ccc91eee","f9b77a1eea4a1b7cae0238bc8d9763ff0a4d811b2b12b10189722e5429d9dc42");
 apply("public/host-layout-worker.js",homeSummaryWorker,"56c522d7fed5c91e7d5840b3385076b03a069b2954db206375edea32e645b0aa","51c635e2274db58b869b91e8beca9ebb53f0989b1330897b8a21a87584c2b841");
 add("public/housebot/station-summary-presentation-281.mjs",stationSummaryPresentation(read(join(root,'tools/ui-releases/281/station-generic-summary.mjs'))),"a8388dbb176928e91f9c16a57440fb705df78c4ad5d99ee0b4a6e2f86c605f86");
 add("public/housebot/home-station-summary-281.mjs",read(join(root,'packages/ui/home-station-summary-281.mjs')),"202f76502d7b9c7e49df219c6c0f4d2a8cafbb8832bb855ab5d2002fbbad517d");
 add("public/housebot/housebot-home-281.mjs",homeSummaryJS(read(join(base,'public/housebot/housebot-home-279.mjs'))),"b985d7dbea7b3c520371e867a4b67533bb61eae1423b29018621276a535776ee");
 add("public/housebot/housebot-home-281.css",read(join(base,'public/housebot/housebot-home-279.css'))+read(join(root,'packages/ui/home-station-summary-281.css')),"e057fcc1966337395fba05c4e41b3d1341d2a773950f147cb346ea5b93e6fdd9");
}else if(housebotSansMode){
 if(before.marker!=='2027.01.01.279'||next!=='2027.01.01.280')throw Error('Verify exact prior Housebot font release');
 const apply=(path,fn,expected,after)=>{edit(path,s=>homePreimage(fn(homePreimage(s,expected)),after));brand.push(path)};
 const add=(path,input,expected)=>{const bytes=readFileSync(join(root,input));if(createHash('sha256').update(bytes).digest('hex')!==expected)throw Error('Exact font asset mismatch '+path);writeFileSync(join(site,path),bytes,{flag:'wx'});brand.push(path)};
 apply("public/housebot/index.html",s=>housebotSansHTML(s,279),"956d7f09b8e64b323e6b584700d7bfe4067cf3087fd989773670410bd4a019a3","93f1d956142ebdfbdef20a2e785546fa57efe4d7a6741960396261d380f84471");
 apply("public/housebot/root.html",s=>housebotSansHTML(s,279),"4f7d1b69ab96dd1b7b33785ccf1b712c741a841304300c97de759abbb75d1245","c27ec04bf4647df59c63e22b4db75d949f216904117ac8cf016911a6dc3befd1");
 apply("public/harness-app.mjs",housebotSansVersion,"06f4519f2c113306cbc5b90dfcd39bcd30d0ee3ac0582f8f38758b7f9bc114c6","a89a719c8c7b876983a9e67421b64cef622b5ed6905f243cc2f8b0f42620a519");
 apply("public/harness-new-shell.html",housebotSansVersion,"a320ff87805f859b845c9c2a81cf41f61b4fbbcd89219f3487347cec67b85161","f7d4ee0cadd608067e17e34fc98a5073b298d6d213f56cf8342322e4ccc91eee");
 apply("public/host-layout-worker.js",housebotSansWorker,"7cc64cc3eac6c930cfdeee8595d25f79e2539c948433e1955f06d69102d6eba1","56c522d7fed5c91e7d5840b3385076b03a069b2954db206375edea32e645b0aa");
 add("public/housebot/housebot-sans-280.css","packages/ui/housebot-sans-280.css","ddd9cb2580b3d740d1d07c91e7c075b2419281a578d2df7258bfdb7df4a63319");
 add("public/housebot/housebot-dm-sans-280.woff2","packages/ui/fonts/dm-sans.woff2","9fea608a947e67020c33cad9a6fe3d60c54119dfb8cff87768a8117a15ed7543");
 add("public/housebot/housebot-dm-sans-OFL.txt","packages/ui/fonts/dm-sans-LICENSE.txt","6fbd040a29c2037a765dfb9f2561e9965b5c95c6dcb5dce516089d63d5f17af7");
}else if(homeSolidMode){
 if(before.marker!=='2027.01.01.277'||next!=='2027.01.01.278')throw Error('Verify exact previous Home control release');
 const apply=(path,fn,expected,after)=>{edit(path,s=>homePreimage(fn(homePreimage(s,expected)),after));brand.push(path)};
 const add=(path,text,expected)=>{writeFileSync(join(site,path),homePreimage(text,expected),{flag:'wx'});brand.push(path)};
 apply("public/housebot/app.mjs",s=>homeStepApp(s,277,278),"9f75b24c3df892b3891696a4a7922498cf45dff925e62b3db7a70beeef5dcba4","7f825d483079e04314083bd29b42174c767601fce884c8e4a3916c596aa4743b");
 apply("public/housebot/root-app.mjs",s=>homeStepApp(s,277,278),"1a9398d0e9fe3f49affc3ae1b1de1bb16adfe85aa99a8e3b06cc3dcb36d8e93d","f6396c1ce5cb7d456efeb9440bbdb9a6b60cb29abe2e674feff454f13c778e7c");
 apply("public/housebot/index.html",s=>homeStepHTML(s,277,278),"0f576926548a85176065bedb9a28ef2a2efc9d6a4b3b5bb4484a442989d9a8bb","fb85b3a8933e61b8f5151399e1fb5ef2915e0996d96d2b6e6407dad537f7320c");
 apply("public/housebot/root.html",s=>homeStepHTML(s,277,278),"de640627cd0b4d8ec20016dfd20d0f20890ad522aa4bf3c8eb208108e97edcc6","bd27b9512dcab015b650d63ce46cf6e21fb448d525240dc9f624d0fa4160d606");
 apply("public/harness-app.mjs",s=>homeStepVersion(s,277,278),"5135e10cd751a265092920ac94ebaea67972371c1620e25de790af949dc40160","72128c940f677d6a86526d46f4209b4eb92415261bd32bc374ac5576bf044cee");
 apply("public/harness-new-shell.html",s=>homeStepVersion(s,277,278),"264d58de55f475ca4a3ea3fee617ac046ff9bc79b8a1cd6b4d87fc990bff12dc","85d7e661b996900b6e9038b6f3e14ee11be12ded6c79d2d372fadc6858c0e5ef");
 apply("public/host-layout-worker.js",s=>homeStepWorker(s,277,278),"e07b92554d50d0551a5e843e64b8a2466ddafe11143abc532781d11b0d33b2cc","e50dfe34ea7df8fb3c94398690b532d80632149c32986e9aef15b092f6432fe3");
 add("public/housebot/housebot-home-278.mjs",homeSolidJS(homePreimage(read(join(base,"public/housebot/housebot-home-277.mjs")),"8907f463dff4c77bc78345837f0d7961812a6e549175cb6509337946c1d6de1d")),"cea298817b393df216f14795b97f8251e13d52c8b0d1e6b7894f27e63b16ab3d");
 add("public/housebot/housebot-home-278.css",homeSolidCSS(homePreimage(read(join(base,"public/housebot/housebot-home-277.css")),"c8154e39e4cbebed5b2c34fac8b8c9351e4ecd936f5f6dddff3959fb43e6d53c")),"a030770b0477b349a46b47c473c63dd99be3b1b41247585d9c17bde3b620c2db");
}else if(homeSourceLessMode){
 if(before.marker!=='2027.01.01.278'||next!=='2027.01.01.279')throw Error('Verify exact previous Home control release');
 const apply=(path,fn,expected,after)=>{edit(path,s=>homePreimage(fn(homePreimage(s,expected)),after));brand.push(path)};
 const add=(path,text,expected)=>{writeFileSync(join(site,path),homePreimage(text,expected),{flag:'wx'});brand.push(path)};
 apply("public/housebot/app.mjs",s=>homeStepApp(s,278,279),"7f825d483079e04314083bd29b42174c767601fce884c8e4a3916c596aa4743b","2141e47616e36d2b823cfc61a23e76d44146437fe611ee0c2a5e0f7ab47502fb");
 apply("public/housebot/root-app.mjs",s=>homeStepApp(s,278,279),"f6396c1ce5cb7d456efeb9440bbdb9a6b60cb29abe2e674feff454f13c778e7c","e8ce58189a9b7a2fd408f31e765b3cadebf884f9633f16bc05290f6f4aeb5d0c");
 apply("public/housebot/index.html",s=>homeStepHTML(s,278,279),"fb85b3a8933e61b8f5151399e1fb5ef2915e0996d96d2b6e6407dad537f7320c","956d7f09b8e64b323e6b584700d7bfe4067cf3087fd989773670410bd4a019a3");
 apply("public/housebot/root.html",s=>homeStepHTML(s,278,279),"bd27b9512dcab015b650d63ce46cf6e21fb448d525240dc9f624d0fa4160d606","4f7d1b69ab96dd1b7b33785ccf1b712c741a841304300c97de759abbb75d1245");
 apply("public/harness-app.mjs",s=>homeStepVersion(s,278,279),"72128c940f677d6a86526d46f4209b4eb92415261bd32bc374ac5576bf044cee","06f4519f2c113306cbc5b90dfcd39bcd30d0ee3ac0582f8f38758b7f9bc114c6");
 apply("public/harness-new-shell.html",s=>homeStepVersion(s,278,279),"85d7e661b996900b6e9038b6f3e14ee11be12ded6c79d2d372fadc6858c0e5ef","a320ff87805f859b845c9c2a81cf41f61b4fbbcd89219f3487347cec67b85161");
 apply("public/host-layout-worker.js",s=>homeStepWorker(s,278,279),"e50dfe34ea7df8fb3c94398690b532d80632149c32986e9aef15b092f6432fe3","7cc64cc3eac6c930cfdeee8595d25f79e2539c948433e1955f06d69102d6eba1");
 add("public/housebot/housebot-home-279.mjs",homeSourceLessJS(homePreimage(read(join(base,"public/housebot/housebot-home-278.mjs")),"cea298817b393df216f14795b97f8251e13d52c8b0d1e6b7894f27e63b16ab3d")),"83f8d5529b2ff165e1cdbe46d91a93b9fca9f5dd700c9aa0ea1df6630385c63e");
 add("public/housebot/housebot-home-279.css",homeSourceLessCSS(homePreimage(read(join(base,"public/housebot/housebot-home-278.css")),"a030770b0477b349a46b47c473c63dd99be3b1b41247585d9c17bde3b620c2db")),"65387331376499070defac3191e172642265dda97a41330e171be23d81795cfb");
}else if(homePolishMode){
 if(before.marker!=='2027.01.01.276'||next!=='2027.01.01.277')throw Error('Verify exact previous Home polish release');
 const apply=(path,fn,expected,after)=>{edit(path,s=>homePreimage(fn(homePreimage(s,expected)),after));brand.push(path)};
 const add=(path,text,expected)=>{writeFileSync(join(site,path),homePreimage(text,expected),{flag:'wx'});brand.push(path)};
 apply("public/housebot/app.mjs",homePolishApp,"a61b0d16f5c5a572e85a49c5e2a657a8df656755a2d2d7d476ea42495517655a","9f75b24c3df892b3891696a4a7922498cf45dff925e62b3db7a70beeef5dcba4");
 apply("public/housebot/root-app.mjs",homePolishApp,"591bcd3f4d167b8c1dfe46ba6dc5f157c1d7d9cdcac784de54725230892da427","1a9398d0e9fe3f49affc3ae1b1de1bb16adfe85aa99a8e3b06cc3dcb36d8e93d");
 apply("public/housebot/index.html",homePolishHTML,"aa1d9eeeaaec88796c81562d21c54f77abc44abaae8759c79f129572059aeadf","0f576926548a85176065bedb9a28ef2a2efc9d6a4b3b5bb4484a442989d9a8bb");
 apply("public/housebot/root.html",homePolishHTML,"b84c07bbe39174197b679199cb849530efe5fc06c74972900a278b7776581c95","de640627cd0b4d8ec20016dfd20d0f20890ad522aa4bf3c8eb208108e97edcc6");
 apply("public/harness-app.mjs",homePolishVersion,"e6c2f216787de3da6dcc137f4efb8185cb096152e08f1fd3e13033f9294422d8","5135e10cd751a265092920ac94ebaea67972371c1620e25de790af949dc40160");
 apply("public/harness-new-shell.html",homePolishVersion,"302bb3163ec408a06c8fdadf775ed419324e2b3bd631fbfa1776b01315531abf","264d58de55f475ca4a3ea3fee617ac046ff9bc79b8a1cd6b4d87fc990bff12dc");
 apply("public/host-layout-worker.js",homePolishWorker,"c0f373561ed10cc4bd7b98c83311617a80ea3ba9cf838ec5081975c0c7201c56","e07b92554d50d0551a5e843e64b8a2466ddafe11143abc532781d11b0d33b2cc");
 add('public/housebot/housebot-home-277.mjs',homePolishComponent(read(join(root,'packages/ui/housebot-home-277.mjs.in')),read(join(base,'shell.html'))),'8907f463dff4c77bc78345837f0d7961812a6e549175cb6509337946c1d6de1d');
 add('public/housebot/housebot-home-277.css',homePolishCSS(read(join(root,'packages/ui/housebot-home-277.css.in')),read(join(base,'public/now-playing.css'))),'c8154e39e4cbebed5b2c34fac8b8c9351e4ecd936f5f6dddff3959fb43e6d53c');
}else if(homeMusicMode){
 if(before.marker!=='2027.01.01.275'||next!=='2027.01.01.276')throw Error('Verify exact previous Home music release');
 const apply=(path,fn,expected,after)=>{edit(path,s=>homePreimage(fn(homePreimage(s,expected)),after));brand.push(path)};
 const add=(path,text,expected)=>{writeFileSync(join(site,path),homePreimage(text,expected),{flag:'wx'});brand.push(path)};
 apply("public/housebot/app.mjs",homeApp,"6008e18a5054016a94b5b80c2646d4a35f6b5bcb22bb21222a602495623df8fc","a61b0d16f5c5a572e85a49c5e2a657a8df656755a2d2d7d476ea42495517655a");
 apply("public/housebot/root-app.mjs",homeApp,"cefa75363a912d0f70ec6b200b677d6e4419d1a9555d27e6a1d6bcb9cb35c8cc","591bcd3f4d167b8c1dfe46ba6dc5f157c1d7d9cdcac784de54725230892da427");
 apply("public/housebot/index.html",homeHTML,"89ebd7c2d1d104a40e6065dda6ff857b4bc7e16aad8c16c23c0f61815c27b4e9","aa1d9eeeaaec88796c81562d21c54f77abc44abaae8759c79f129572059aeadf");
 apply("public/housebot/root.html",homeHTML,"a42a013f91cb8bd42720669da55d3a0f9fc8718f7c5a286b96a365c9ec1106e9","b84c07bbe39174197b679199cb849530efe5fc06c74972900a278b7776581c95");
 apply("public/harness-app.mjs",homeVersion,"f598ef7eb24b0e5699ed5c33b99d3cbad90e6dc5727f907e1c35aaec4f40b909","e6c2f216787de3da6dcc137f4efb8185cb096152e08f1fd3e13033f9294422d8");
 apply("public/harness-new-shell.html",homeVersion,"50d1d10f588808b4e941a6227dda69175aeaed8e7de92b36697ab3a291cdef5e","302bb3163ec408a06c8fdadf775ed419324e2b3bd631fbfa1776b01315531abf");
 apply("public/host-layout-worker.js",homeWorker,"9bb88b1aaeab12b198ebb34d90fe104433d5a7b95857f44ccdef05dd6db37f1c","c0f373561ed10cc4bd7b98c83311617a80ea3ba9cf838ec5081975c0c7201c56");
 add("public/housebot/pwa-shell-276.mjs",homePWA(homePreimage(read(join(base,"public/housebot/pwa-shell-265.mjs")),"7a90e31cedd7d1c3b529d809a638a04870819b45774879431db060cf2f68bd8d")),"4849b282c2868d92070467eee1fe516c56c1896310150554ee0f31b6c87b9223");
 add("public/housebot/root-pwa-shell-276.mjs",homePWA(homePreimage(read(join(base,"public/housebot/root-pwa-shell-265.mjs")),"71c4721aa49efaad050159622c94aec680080859280880d8b4af1f0396b6fe26")),"7e95f97a24dc84fd14e88c6067f8a3c6a6723c7045ae94e4d16ac66d457d7785");
 add("public/housebot/owner-video-startup-276.js",homeEarly(homePreimage(read(join(base,"public/housebot/owner-video-startup-273.js")),"46afaeeee1f0154b672c8d35e0369acb7fd4064591fb6ecd8084f11aa20da0ac")),"ff10bf227005ba36f7be6bd1bef3a4015e88fa081ef6a52882c2137630b2efe7");
 add("public/housebot/housebot-home-276.mjs",read(join(root,"packages/ui/housebot-home-276.mjs")),"f5c09585182b2fa509be574b09d63937b4a8187d8d4e6bfd8a32c4b57726ab29");
 add("public/housebot/housebot-home-276.css",read(join(root,"packages/ui/housebot-home-276.css")),"1a3a92148789d14fcd66a03010a06e0fdba38437db9fd446298b5a52fd060522");
}else if(roomProgressMode){
 if(before.marker!=='2027.01.01.274'||next!=='2027.01.01.275')throw Error('Verify exact previous room progress release');
 const apply=(path,fn,expected)=>{edit(path,s=>fn(progressPreimage(s,expected)));brand.push(path)};
 apply('public/housebot/shared-room-camera.mjs',progressShared,'fec77c47d9801472de737c6a6a048a3c4903fc2f90aa5c0f8ff2ec0bc82b6835');
 apply('public/housebot/app.mjs',progressSharedImport,'ee5c7c1a3db4a53268c4572d689a075547fda4560962dbfdbbec9e67d7d4fd87');
 apply('public/housebot/index.html',s=>progressEntry(s,'app.mjs'),'b0412ab567d140801a2653f63baa10d59914ee02425054bdf5b050ba4f25b1e5');
 if(existsSync(join(base,'public/housebot/root.html'))){
  apply('public/housebot/root-app.mjs',progressSharedImport,'6cd5b74626258719e57b0609ed9e3ddcf9a8e09192cce3facf5679873291a5e8');
  apply('public/housebot/root.html',s=>progressEntry(s,'root-app.mjs'),'36ebfee8c354870412868ccadbd6ddb50550d34e5f660cd51709ea7a7ca2e7d0');
  apply('public/harness-app.mjs',progressVersion,'7ae50db7d06d925d382455864b7e9aa4db579d362e8cbcb79e063704a4d4c289');
  apply('public/harness-new-shell.html',progressVersion,'c45bd96beeaf7a2aea8cb319e5a2d81e65020017ee7708e4c508c07c9880d7d0');
  apply('public/host-layout-worker.js',progressWorker,'bf7ed1cedae4f476348c71a57a45a7963c877f2d084a94df9cf4d9f1764e11f8');
 }
}else if(headerStatusMode){
 if(before.marker!=='2027.01.01.273'||next!=='2027.01.01.274')throw Error('Verify exact previous header status release');
 const apply=path=>{edit(path,s=>headerStatusAsset(s,'hub/'+path));brand.push(path)};
 apply('public/housebot/index.html');
 if(existsSync(join(base,'public/housebot/root.html'))){apply('public/housebot/root.html');for(const name of ['harness-app.mjs','harness-new-shell.html','host-layout-worker.js'])apply('public/'+name)}
 const path='public/housebot/header-status-274.css';if(existsSync(join(base,path)))throw Error('Header status CSS must be new');writeFileSync(join(site,path),read(join(root,'packages/ui/header-status-274.css')),{flag:'wx'});brand.push(path)
}else if(revealMode){
 if(before.marker!=='2027.01.01.272'||next!=='2027.01.01.273')throw Error('Verify exact prior tap reveal release');
 const apply=(path,fn,expected)=>{edit(path,s=>fn(revealPreimage(s,expected)));brand.push(path)};
 apply('public/housebot/shared-room-camera.mjs',revealShared,'e0d45e51d56dab5676d8386ac534e9a4ec64708322b19410e626ae0569909a64');
 apply('public/housebot/shared-room-camera.css',revealCSS,'b48aa4ff10ae89cf391e5eaac0387bf99d02a48033277cc4059af6936d27422f');
 apply('public/housebot/app.mjs',revealSharedImport,'4ba2d323a9ba2493f67ae14ddb40abb8332880f20f8e883862e2836702a3f746');
 apply('public/housebot/index.html',s=>revealEntry(s,'app.mjs',true),'7d3e37a812947d4a588cff72de2d83185ad772fb3263249458887948b452f2eb');
 if(existsSync(join(base,'public/housebot/root.html'))){
  apply('public/housebot/root-app.mjs',revealSharedImport,'b4ebeab53e4fa7b89055c13ca3877bd7c3d146f4554512f954a31f8d201d43c9');
  apply('public/housebot/root.html',s=>revealEntry(s,'root-app.mjs',true),'61ad0bbe48ce002854d05b486165e6c9025cfbebd9ffffbbbbdb15a2b025b671');
  apply('public/harness-app.mjs',revealVersion,'8c566891f928811fe5e471f5f66d4e01f698de25a36f61675d09134b0b0b100f');
  apply('public/harness-new-shell.html',revealVersion,'e2d90bf1b71164d0cf43481ffe9d853d3849135eff724e3d6b4a1f952ce62bc4');
  apply('public/host-layout-worker.js',revealWorker,'d034fc769c481e7e2905679f75268afc7a06e741f6f47308631bf2e08c6a73a6');
 }
 for(const [name,value] of [['owner-video-startup-273.js',revealEarly(read(join(base,'public/housebot/owner-video-startup-268.js')))],['guest-header-273.css',read(join(root,'packages/ui/guest-header-273.css'))]]){const path='public/housebot/'+name;if(existsSync(join(base,path)))throw Error('Shared reveal asset must be new');writeFileSync(join(site,path),value,{flag:'wx'});brand.push(path)}
}else if(metadataMode){
 if(before.marker!=='2027.01.01.271'||next!=='2027.01.01.272')throw Error('Verify exact prior feed metadata release');
 const apply=(path,fn,expected)=>{edit(path,s=>fn(metadataPreimage(s,expected)));brand.push(path)};
 apply('public/housebot/shared-room-camera.mjs',metadataShared,'b92bbbc4e27d3b60cf1861874e3dc6d993594afa6db0660fd68ec8c45ba87d7e');
 apply('public/housebot/shared-room-camera.css',metadataCSS,'91518a98398d890ce2cd071fd960e460aefbd1e9693bca14ef7bc9f5c2959037');
 apply('public/housebot/app.mjs',metadataSharedImport,'0a9875a9dcf0d8a48ba7226f9271d122ba88fd2290af2b153f82d40b103ef820');
 apply('public/housebot/index.html',s=>metadataEntry(s,'app.mjs','2027.01.01.271'),'e7426174fd57352d4c0508cec69499cc26672624c127706b3a60f0ef64a92ec0');
 if(existsSync(join(base,'public/housebot/root.html'))){
  apply('public/housebot/root-app.mjs',metadataSharedImport,'6fc8ee0ef89b9bad47c47c4d7160834dae8a6bb71f79bded00526bc8fe954ad9');
  apply('public/housebot/root.html',s=>metadataEntry(s,'root-app.mjs','2027.01.01.271'),'de880ef2641301577be7c5b58db0957c79e7457cada96531b47e91ce31325933');
  apply('public/harness-app.mjs',metadataVersion,'be6407f0bd2853270a5079fbea604c158a26bfe8dc92c2545e10754a9aae9473');
  apply('public/harness-new-shell.html',metadataVersion,'89f2c547ae89c692686cde8ca1dd6c149f0c78285891472f8c58ce133c0a83b1');
  apply('public/host-layout-worker.js',metadataWorker,'a2859c73d225ef6082773405ef8b63b4da848dbc5c535b9f69baf11c826e4562');
 }
}else if(sunDefaultMode){
 if(before.marker!=='2027.01.01.270'||next!=='2027.01.01.271')throw Error('Verify exact prior Sun default release');
 const apply=(path,key)=>{edit(path,s=>sunDefaultAsset(s,key));brand.push(path)};
 for(const name of ['index.html','manifest.webmanifest'])apply('public/housebot/'+name,'owner/'+name);
 if(existsSync(join(base,'public/housebot/root.html'))){for(const name of ['root.html','root-manifest.webmanifest'])apply('public/housebot/'+name,'owner/'+name);for(const name of ['harness-app.mjs','harness-new-shell.html','host-layout-worker.js'])apply('public/'+name,'hub/'+name)}
 const solar=ownerSunJS(read(join(root,'packages/ui/station-solar-source.mjs.in')),read(join(root,'packages/ui/housebot-sun-271.js.in')),'d4e41d48a3d949e5f5208d9f36ed6b81595eb2c5b6dc09c081e14bd48d56e34f');
 for(const [name,value] of [['housebot-sun-271.js',solar],['housebot-sun-271.css',read(join(root,'packages/ui/housebot-sun-271.css'))]]){const path='public/housebot/'+name;if(existsSync(join(base,path)))throw Error('Shared Sun asset must be new');writeFileSync(join(site,path),value,{flag:'wx'});brand.push(path)}
}else if(filmstripMode){
 if(before.marker!=='2027.01.01.269'||next!=='2027.01.01.270')throw Error('Verify exact prior filmstrip release');
 const apply=(path,fn,expected)=>{edit(path,s=>fn(stripPreimage(s,expected)));brand.push(path)};
 apply('public/housebot/shared-room-camera.mjs',nativeRoomFilmstrip,'eb0045c0de9afac4ebeadb717c435ff15c2b4ebb9af4b6e68358e6e8ce3a85ff');
 apply('public/housebot/shared-room-camera.css',nativeRoomFilmstripCSS,'a577e30ff7da8c738916eb6f0c5909e5e88165c1fe32083392dc768867542116');
 apply('public/housebot/app.mjs',filmstripSharedImport,'73b5b48e55e3033120192c4fe650a3711a45d4068885f323e2a53d2aef435519');
 apply('public/housebot/index.html',s=>filmstripEntry(s,'app.mjs','2027.01.01.269'),'5985b2c296ad8a3d64773b3f07158981e6772b7201a68c3c6f988669bbfc1892');
 if(existsSync(join(base,'public/housebot/root.html'))){
  apply('public/housebot/root-app.mjs',filmstripSharedImport,'85a9bb6801f29b56d3acc9aea386de16393b96863357c358c51b6ecaddad94e6');
  apply('public/housebot/root.html',s=>filmstripEntry(s,'root-app.mjs','2027.01.01.269'),'79d1c2331f71d4e9e75bc23262497ba04cf4eb4a1e405dbc0bd1bfbef75a5c63');
  apply('public/harness-app.mjs',filmstripVersion,'378a31ecf5c6c2f36dc63e3549b7ed0eb0854c4e8feb8a86a41ee6ae1d7d53bc');
  apply('public/harness-new-shell.html',filmstripVersion,'d87db42a520dde382bcc1daf02f0edb168fae6370e2bcf5f59409fe1e6bb0ede');
  apply('public/host-layout-worker.js',filmstripWorker,'ef6edd061bd04e5d16826e1e908f922482910d42c774a0ae3e8c741f45fb8094');
 }
}else if(ownerAudioMode){
 if(before.marker!=='2027.01.01.268'||next!=='2027.01.01.269')throw Error('Review prior owner audio release');
 const apply=name=>{const path='public/housebot/'+name;edit(path,s=>ownerAudioEntry(s,name));brand.push(path)};
 for(const name of ['index.html','app.mjs'])apply(name);
 const path='public/housebot/intercom/intercom-owner-audio-settings.mjs';edit(path,s=>ownerAudioModule(s,read(join(root,'modules/client-browser',path))));brand.push(path);
 if(existsSync(join(base,'public/housebot/root.html'))){apply('root.html');apply('root-app.mjs');for(const [name,expected] of [['harness-app.mjs','a827d3207086b292bcbcaaa9487c16843459f943025793c50bca1f03e1d4e040'],['harness-new-shell.html','364ca693793bfe0fa5bff9968eaa2d4f1eecdc6c412dd964bc8e03300b7906d1'],['host-layout-worker.js','2eb6fc7656522de5d25074ed828260314a0796ad858a03de583cb5bca04741c7']]){const key='public/'+name;edit(key,s=>ownerAudioStamp(s,name,expected));brand.push(key)}}
}else if(stabilityMode){
 if(before.marker!=='2027.01.01.267'||next!=='2027.01.01.268')throw Error('Verify exact preceding startup stability release');
 const apply=name=>{const path='public/housebot/'+name;edit(path,s=>startupStabilityHTML(s,name));brand.push(path)};
 apply('index.html');if(existsSync(join(base,'public/housebot/root.html'))){apply('root.html');for(const [name,expected] of [["harness-app.mjs", "0ad527fb83f82042275358a29fdc927b2bb709a0a9174675ea54a0cdccd97500"], ["harness-new-shell.html", "6f374d0d83e037ecc8cb86779c88926a2edf495458f3b6889f31c6f6973f78e9"], ["host-layout-worker.js", "6ba70a3a4813cf8e4ad8db1786efd2f91dc86ee59328e2256a2d883e2f5b1bae"]]){const path='public/'+name;edit(path,s=>startupStabilityStamp(s,name,expected));brand.push(path)}}
 const path='public/housebot/owner-video-startup-268.js';if(existsSync(join(base,path)))throw Error('Owner startup stability asset must be new');writeFileSync(join(site,path),startupStabilityJS(read(join(base,'public/housebot/owner-video-startup-265.js'))),{flag:'wx'});brand.push(path)
}else if(promptMode){
 if(before.marker!=='2027.01.01.266'||next!=='2027.01.01.267')throw Error('Verify exact prior camera-prompt release');
 const apply=(path,fn,expected)=>{edit(path,s=>fn(promptPreimage(s,expected)));brand.push(path)};
 apply('public/housebot/shared-room-camera.mjs',recoverVideoPrompt,'61521c5d21adb8a74fa94a6373a332374a2e79f5e8b61f8985e5eb5b5ae8e0b9');
 apply('public/housebot/app.mjs',promptSharedImport,'4952c9ba4127612b08be5b4252998bd486a410f6e39f5f0a042b1b3ee0210a68');
 apply('public/housebot/index.html',s=>promptEntry(s,'app.mjs','2027.01.01.266'),'58446a9634c154c1bae329fe874e5ab0c1d47cb5548e21f9155760807ddb5a53');
 if(existsSync(join(base,'public/housebot/root.html'))){
  apply('public/housebot/root-app.mjs',promptSharedImport,'d6d1f8041e7a29a471881130952315d1fe79e981dd328f2969471ce19945138b');
  apply('public/housebot/root.html',s=>promptEntry(s,'root-app.mjs','2027.01.01.266'),'e2fdfd6c32d4fe9374d4ac6ecbd10128f774d2315bd2e81561071569b25b36f7');
  apply('public/harness-app.mjs',promptVersion,'54333301be5c7f64f8e1797999e32edab482c9b48e4ee5d59b60f81d8a4a4055');
  apply('public/harness-new-shell.html',promptVersion,'6d1e3b3c60d4414a1e682681fcf15ddb0a7350709e64e1de422151b5261914f4');
  apply('public/host-layout-worker.js',promptWorker,'8f2604113d8ce264c5048c0b21faba178439cab7b1001fe4984f3e85faf7344e');
 }
}else if(ownerContentMode){
 if(before.marker!=='2027.01.01.265'||next!=='2027.01.01.266')throw Error('Verify preceding owner content release');
 const apply=name=>{const path='public/housebot/'+name;edit(path,s=>ownerContentAsset(s,name));brand.push(path)};
 for(const name of ['index.html','app.mjs'])apply(name);
 const path='public/housebot/owner-content-266.css';if(existsSync(join(base,path)))throw Error('Owner content style must be new');writeFileSync(join(site,path),read(join(root,'packages/ui/owner-content-266.css')),{flag:'wx'});brand.push(path);
 if(existsSync(join(base,'public/housebot/root.html'))){apply('root.html');apply('root-app.mjs');for(const [name,expected] of [['harness-app.mjs','dec47d4984e37735f6d73ac4c9831d6a2da1abaa2e5746c39a48ab14833f5469'],['harness-new-shell.html','e4be19fbf8b76c7cc7080de8a62308f3bf194c3861255d878e95cb0d973887d0'],['host-layout-worker.js','f29114fbe40c9ac4cb6dd6ea557241f8f113714f540b9182da61801ad2d87b11']]){const key='public/'+name;edit(key,s=>ownerContentStamp(s,name,expected));brand.push(key)}}
}else if(viewportMode){
 if(before.marker!=='2027.01.01.264'||next!=='2027.01.01.265')throw Error('Verify exact preceding startup viewport release');
 const apply=name=>{const path='public/housebot/'+name;edit(path,s=>startupViewportAsset(s,name));brand.push(path)};
 const add=(name,value)=>{const path='public/housebot/'+name;if(existsSync(join(base,path)))throw Error('Startup viewport asset must be new');writeFileSync(join(site,path),value,{flag:'wx'});brand.push(path)};
 for(const name of ['index.html','app.mjs'])apply(name);
 const oldPwa=read(join(root,'modules/client-browser/public/housebot/pwa-shell.mjs'));
 add('pwa-shell-265.mjs',viewportPwa(oldPwa,'pwa-shell'));add('owner-video-startup-265.js',earlyViewportStartup(oldPwa,read(join(root,'packages/ui/owner-video-startup-255.js'))));
 if(existsSync(join(base,'public/housebot/root.html'))){apply('root.html');apply('root-app.mjs');add('root-pwa-shell-265.mjs',viewportPwa(read(join(base,'public/housebot/root-pwa-shell.mjs')),'root-pwa-shell'));for(const [name,expected] of [["harness-app.mjs", "c408b289ed9bbec0254bc760a648cde5f4aa846c69cbc0052e05483baa003c81"], ["harness-new-shell.html", "bbfb671b6dcf48101b8283809b13ca4de06b32170d8e6b4a284c62b31075b38c"], ["host-layout-worker.js", "a668f66f30052d1c2c46b4c69c18fab29c8577abd3ca79ee7380c70455ac8903"]]){const path='public/'+name;edit(path,s=>startupViewportStamp(s,name,expected));brand.push(path)}}
}else if(sunSafeMode){
 if(before.marker!=='2027.01.01.263'||next!=='2027.01.01.264')throw Error('Verify exact preceding Sun safe-area release');
 const apply=name=>{const path='public/housebot/'+name;edit(path,s=>ownerSunSafeAreaAsset(s,name));brand.push(path)};
 apply('index.html');if(existsSync(join(base,'public/housebot/root.html'))){apply('root.html');for(const [name,expected] of [["harness-app.mjs", "e4fb11a4932ba42e52b2ed350840ebc3986e48d40a8a39d11546ad4bdb284f13"], ["harness-new-shell.html", "c5ebbd0b9e1fb20445e6dd093a611849feccb63d049806bd06777181e9faa3db"], ["host-layout-worker.js", "b06457af4a6224bf2ba5673c47dc1fa4376e00822dfc87235134296a7deb5d7d"]]){const path='public/'+name;edit(path,s=>ownerSunSafeAreaStamp(s,name,expected));brand.push(path)}}
 const solar=ownerSunJS(read(join(root,'packages/ui/station-solar-source.mjs.in')),read(join(root,'packages/ui/owner-sun-264.js.in')),'8c2518b229171a901a99b4402c4f9721cdf34ee3004d71e81d31c66c4f031e86');
 for(const [name,value] of [['owner-sun-264.js',solar],['owner-sun-264.css',read(join(root,'packages/ui/owner-sun-264.css'))]]){const path='public/housebot/'+name;if(existsSync(join(base,path)))throw Error('Owner Sun safe-area asset must be new');writeFileSync(join(site,path),value,{flag:'wx'});brand.push(path)}
}else if(sunCorrectionMode){
 if(before.marker!=='2027.01.01.262'||next!=='2027.01.01.263')throw Error('Verify exact preceding owner sun correction');
 const apply=name=>{const path='public/housebot/'+name,prior=read(join(site,path)),value=ownerSunCorrection(prior,name);if(value!==prior){writeFileSync(join(site,path),value);brand.push(path)}};
 for(const name of ['index.html','app.mjs'])apply(name);
 if(existsSync(join(base,'public/housebot/root.html'))){apply('root.html');apply('root-app.mjs');for(const [name,expected] of [["harness-app.mjs", "256e09b6a9e85f61cc5377c7738b4920de6121dc0906c58e19d4fa9f293e76f3"], ["harness-new-shell.html", "568d0ea07ebace7f54f0b7dcc62d1a7c94bcbf746ef7df3bc55d210369a742d2"], ["host-layout-worker.js", "64f3b8af92ae8d7516304bbec1e4e1e77e20ee889c512070bd54480b0e3a640b"]]){const path='public/'+name;edit(path,s=>ownerSunCorrectionStamp(s,name,expected));brand.push(path)}}
}else if(sunMode){
 if(before.marker!=='2027.01.01.261'||next!=='2027.01.01.262')throw Error('Verify exact preceding owner sun release');
 const apply=name=>{const path='public/housebot/'+name;edit(path,s=>ownerSunAsset(s,name));brand.push(path)};
 for(const name of ['index.html','app.mjs'])apply(name);
 if(existsSync(join(base,'public/housebot/root.html'))){apply('root.html');apply('root-app.mjs');for(const [name,expected] of [["harness-app.mjs", "11e136236b6b8864ee42022376bd66906458515a7a46dd0632e40f887103021c"], ["harness-new-shell.html", "5bfa8d7b9a6d620baab95c68be1ebb5ca7982a7f6cf1768bd57bd79f73e20082"], ["host-layout-worker.js", "54441c25f8fe8685e413499c6c5b56ec821cda45cecbde3d77792ee23af6b33c"]]){const path='public/'+name;edit(path,s=>ownerSunStamp(s,name,expected));brand.push(path)}}
 const solar=ownerSunJS(read(join(root,'packages/ui/station-solar-source.mjs.in')),read(join(root,'packages/ui/owner-sun-262.js.in')));
 for(const [name,value] of [['owner-sun-262.js',solar],['owner-sun-262.css',read(join(root,'packages/ui/owner-sun-262.css'))]]){const path='public/housebot/'+name;if(existsSync(join(base,path)))throw Error('Owner sun asset must be new');writeFileSync(join(site,path),value,{flag:'wx'});brand.push(path)}
}else if(restoreMode){
 if(before.marker!=='2027.01.01.260'||next!=='2027.01.01.261')throw Error('Verify exact prior Harness restore release');
 const apply=(path,fn,expected)=>{edit(path,s=>fn(restorePreimage(s,expected)));brand.push(path)};
 apply('shell.html',restoreHarnessShell,'a0cbc4fbc02f817da9411482fc6a720deaac027fbda6eecb91dc6d63a8df65b4');
 apply('public/app.webmanifest',restoreHarnessManifest,'e9f867e492302f50c22701dcf89bbe406bf49e1462d31dd8cfc73c16d03f4125');
 if(existsSync(join(base,'public/harness-new-shell.html'))){
  apply('public/harness-new-shell.html',s=>restoreHarnessShell(restoreHarnessVersion(s)),'e7c1e4e4b34e036c98e99524d8a2af7d766612186860f4f64c1995caee659ae1');
  apply('public/harness-app.mjs',restoreHarnessVersion,'19952aacbbac9b391db737c972dc5333b9fb9cd9dc04f198d3a9c003c48a20cf');
  apply('public/host-layout-worker.js',restoreHarnessWorker,'a01a03bfa13fa7be6e342fb6c1e92db517fa6703eec6f58f5081ca7a8163ed15');
  apply('public/harness-app.webmanifest',restoreHarnessManifest,'7630a58fc691b7718b150879ec1429bf859241d129078eb50843955eae93bd58');
 }
 for(const [name,[expected,approved]] of Object.entries(restoreHarnessAssets)){
  const path='public/'+name,old=readFileSync(join(base,path)),value=readFileSync(join(root,'packages/ui/icons',name));restorePreimage(old,expected);restorePreimage(value,approved);writeFileSync(join(site,path),value);brand.push(path)
 }
}else if(negativeMode){
 if(before.marker!=='2027.01.01.259'||next!=='2027.01.01.260')throw Error('Verify exact prior Harness negative-space release');
 const apply=(path,fn,expected)=>{edit(path,s=>fn(negativePreimage(s,expected)));brand.push(path)};
 apply('shell.html',negativeHarnessShell,'b4e177f4e6b76ae263ea391b2f208f6c9021962f5a5db9a58daa0d065548a8c9');
 apply('public/app.webmanifest',negativeHarnessManifest,'fcb9c26dbc4a26c11fdc6b70ce1960cffef1013836f96b0fae09d061f9984135');
 if(existsSync(join(base,'public/harness-new-shell.html'))){
  apply('public/harness-new-shell.html',s=>negativeHarnessShell(negativeHarnessVersion(s)),'e78956098a03b2d28ccc35e6a408c5eecae6b03ce67f8ee7f221eaa2daa7731c');
  apply('public/harness-app.mjs',negativeHarnessVersion,'e858584ee1e1cf3ce549a74211b6f8f0d0527ef405d7f3ff53c046cb4c2c6b54');
  apply('public/host-layout-worker.js',negativeHarnessWorker,'f50b8ce8fdd0be0722565bb5924d376859c1b1622cba8d434a0cdf9b4da5e704');
  apply('public/harness-app.webmanifest',negativeHarnessManifest,'556540eeeb8a05e220b88ba89fafa010706e3f9c68d188ed6c1a3e97e6fc861f');
 }
 for(const [name,[expected,approved]] of Object.entries(negativeHarnessAssets)){
  const path='public/'+name,old=readFileSync(join(base,path)),value=readFileSync(join(root,'packages/ui/icons/harness-260',name));negativePreimage(old,expected);negativePreimage(value,approved);writeFileSync(join(site,path),value);brand.push(path)
 }
}else if(brandMode){
 if(before.marker!=='2027.01.01.255'||next!=='2027.01.01.256')throw Error('Verify exact prior Harness branding release');
 const apply=(path,fn,expected)=>{edit(path,s=>fn(brandPreimage(s,expected)));brand.push(path)};
 apply('shell.html',harnessBrandShell,'5bb965cd4c78623fd3baac73d52a4bb032ea529e0e612df23df7121f2c61e96e');
 apply('public/worker.js',harnessBrandWorker,'e20a01417e40e3dc82a827577178e7f91a597794685061ad83e94dc3accf3d37');
 apply('public/app.webmanifest',harnessBrandManifest,'a097bd0dfd1e0bedfcc9cc366550fcec3eab99a84264a17b25a091d650de8b27');
 if(existsSync(join(base,'public/harness-new-shell.html'))){
  apply('public/harness-new-shell.html',s=>harnessBrandShell(harnessBrandVersion(s)),'b89978add1090594dbe16299c0688456b121c5996bd8b8f726f7e801e699f6c6');
  apply('public/harness-app.mjs',harnessBrandVersion,'ff7bbdea8951dd744efc0bfc9828c68988b1bb063f6a6cd82a3d111e21c1b986');
  apply('public/host-layout-worker.js',harnessBrandHostWorker,'c58597154af4ef8d2a15337c348f1446417fad8cc864acba15d37ce990912e20');
  apply('public/harness-app.webmanifest',harnessBrandManifest,'9569957e25e137a366b88bb7b16290d0feb330f88ab243f8f7f6eec5e74509c9');
 }
 for(const name of harnessBrandAssets){const path='public/'+name;if(existsSync(join(base,path)))throw Error('Dedicated Harness icon must be new');writeFileSync(join(site,path),readFileSync(join(root,'packages/ui/icons/harness-256',name)),{flag:'wx'});brand.push(path)}
}else if(startupMode){
 if(before.marker!=='2027.01.01.254'||next!=='2027.01.01.255')throw Error('Verify exact prior owner startup release');
 const apply=name=>{const path='public/housebot/'+name;edit(path,s=>startupOwnerAsset(s,name));brand.push(path)};
 for(const name of ['index.html','app.mjs','shared-room-camera.mjs','shared-room-camera.css'])apply(name);
 for(const name of ['owner-video-startup-255.js','owner-video-startup-255.css']){const path='public/housebot/'+name;if(existsSync(join(base,path)))throw Error('Startup asset must be new');writeFileSync(join(site,path),read(join(root,'packages/ui',name)),{flag:'wx'});brand.push(path)}
 if(existsSync(join(base,'public/housebot/root.html'))){
  apply('root.html');apply('root-app.mjs');
  for(const [name,expected] of [["host-layout-worker.js", "9ce5c9dd0986e36d44d1ce473e5e900e046700c0325bac63e11a422248a7063a"], ["harness-app.mjs", "5438d7cc5ad1d9330887b21c58a27bc6decfdc975406ae8948ef5fa46a5bb32f"], ["harness-new-shell.html", "078d127be24f7ff800a9f326b88be3b1d85addd91c6e998a41bc44ecdbe7a3e0"]]){const path='public/'+name;edit(path,s=>name.endsWith('worker.js')?startupWorker(s,expected):startupVersion(s,null,expected));brand.push(path)}
 }
}else if(mapMode){
 if(before.marker!=='2027.01.01.253'||next!=='2027.01.01.254')throw Error('Verify preceding exact map recovery release');
 const apply=(path,fn,sha)=>{edit(path,s=>fn(sha?verifyMapPreimage(s,sha):s));brand.push(path)};
 apply('public/housebot/shared-room-camera.mjs',mapRecoveryShared);
 apply('public/housebot/shared-room-camera.css',mapRecoveryCSS);
 apply('public/housebot/app.mjs',mapRecoveryImport,'c4b0fe34dcd8b30dde1d7157e38942a67c22ed8e3efcc1c1e71649568b1ff4ec');
 apply('public/housebot/index.html',s=>mapRecoveryOwnerHTML(s,'app.mjs'),'c9c4dcc4db111fff7b045ab3e9b6ba3bb2a7879b4b8255573fb95456c4b3fad9');
 apply('public/housebot/manifest.webmanifest',mapRecoveryOwnerManifest,'19ca3939c0f17b65d80a62ae5b7714b06ad341188eefb4ad645cb26e9e6bea6d');
 // The second host layout is optional; if present, the complete exact group is required.
 if(existsSync(join(base,'public/housebot/root.html'))){
  apply('public/housebot/root-app.mjs',mapRecoveryImport,'1458bf35b29cd9544ed1adade4bf8871708fee848686bd766ade85c183c4608e');
  apply('public/housebot/root.html',s=>mapRecoveryOwnerHTML(s,'root-app.mjs'),'3a9f370c1826f614b93491b67a1dbb2c0cf86aab2449467fee4572b4b183637b');
  apply('public/housebot/root-manifest.webmanifest',mapRecoveryOwnerManifest,'acb2e0c056f26d19cfafafc6bdcbde82be70128e8ccff07c4f535714bd32e397');
  apply('public/host-layout-worker.js',mapRecoveryWorker,'055257a7151182c2087f51635aa0ecc4ce89bb5195a0eb5d3e8aa10376694a48');
  apply('public/harness-app.mjs',mapRecoveryVersion,'d7ec2afdfac5b54486df397e60e26c41572f250ef7df87ac7c39ed93571853b8');
  apply('public/harness-new-shell.html',mapRecoveryVersion,'41bc3e26117205860a5287c1b318cdc42995b8db5dca7cee401a369bd6e445eb');
 }
}else if(recoveryMode){
 if(before.marker!=='2027.01.01.252'||next!=='2027.01.01.253')throw Error('Verify preceding exact video recovery release')
 edit('public/housebot/shared-room-camera.mjs',s=>recoverSharedVideo(s,next))
 edit('public/housebot/shared-room-camera.css',recoverVideoCSS)
 edit('public/housebot/app.mjs',s=>recoveryImport(s,next))
 edit('public/housebot/index.html',s=>recoveryEntry(s,'app.mjs',next))
 const nativeAsset='public/housebot/native-camera-playback-253.mjs'
 if(existsSync(join(base,nativeAsset)))throw Error('Native recovery module must be new')
 writeFileSync(join(site,nativeAsset),recoverNativeVideo(read(join(base,'public/housebot/native-camera-playback-249.mjs'))),{flag:'wx'})
 brand.push('public/housebot/shared-room-camera.mjs','public/housebot/shared-room-camera.css','public/housebot/app.mjs','public/housebot/index.html',nativeAsset)
 // Optional second layout must be a complete exact reviewed preimage group.
 const second=[
  ['public/housebot/root-app.mjs','c8350b3e270a32febb4e42898baa9f904d46d265e21e75050d509c973cdf0851',s=>recoveryImport(s,next)],
  ['public/housebot/root.html','ec542fa16abae3cb7d0dd084790b9e88123af76e752e0517b8790af45efd0ef6',s=>recoveryEntry(s,'root-app.mjs',next)],
  ['public/host-layout-worker.js','caa0f777548acceb08bed3d6288ce68cee0f21784c1d40a9ad706e975648a7d2',s=>one(s,'th-shell-new-host-252','th-shell-new-host-253')],
  ['public/harness-app.mjs','1d4e71889b4648d29f0923faf7757acbab9456fc7a65365608d4bedc0b9edfe8',s=>one(s,before.marker,next)],
  ['public/harness-new-shell.html','ea5d6442e99543cb4e4fed9849ff2e50d6d56e6275b7780efa08f00408247a7c',s=>one(s,before.marker,next)]];
 if(second.some(([path])=>existsSync(join(base,path))))for(const [path,expected,fn] of second){
  edit(path,s=>{if(createHash('sha256').update(s).digest('hex')!==expected)throw Error('Review exact 252 second layout '+path);return fn(s)});brand.push(path)
 }
}else if(harnessMode){
 if(before.marker!=='2027.01.01.251')throw Error('Verify preceding gesture release')
 edit('shell.html',harnessLightFollowup)
 edit('public/housebot-brand.css',x=>x+'\n'+read(join(root,'packages/ui/harness-light.css')))
 edit('public/app.webmanifest',x=>{const m=JSON.parse(x);if(m.theme_color!=='#130D21'||m.background_color!=='#130D21')throw Error('Review actual Harness manifest palette');m.theme_color=m.background_color='#f3f4f6';return JSON.stringify(m,null,2)+'\n'})
 brand.push('shell.html','public/housebot-brand.css','public/app.webmanifest')
}else if(gestureMode){
 if(before.marker!=='2027.01.01.250')throw Error('Verify preceding presentation release')
 edit('public/housebot/shared-room-camera.mjs',x=>cameraGestureFollowup(x,before.marker,next))
 edit('public/housebot/shared-room-camera.css',x=>x+read(join(root,'packages/ui/camera-gesture.css')))
 edit('public/housebot/app.mjs',x=>x.replaceAll('v='+before.marker,'v='+next))
 edit('public/housebot/index.html',x=>one(x,'app.mjs?v='+before.marker,'app.mjs?v='+next))
 brand.push('public/housebot/shared-room-camera.mjs','public/housebot/shared-room-camera.css','public/housebot/app.mjs','public/housebot/index.html')
}else if(presentationMode){
 if(before.marker!=='2027.01.01.249')throw Error('Verify preceding presentation release')
 edit('public/housebot/guest-owner-settings.mjs',x=>presentationFollowup(x,'settings',before.marker,next))
 edit('public/housebot/shared-room-camera.mjs',x=>presentationFollowup(x,'shared',before.marker,next))
 edit('public/housebot/shared-room-camera.css',x=>x+'\n'+read(join(root,'packages/ui/camera-presentation.css')))
 edit('public/housebot-brand.css',x=>presentationFollowup(x,'brand',before.marker,next))
 edit('public/housebot/app.mjs',x=>x.replaceAll('v='+before.marker,'v='+next).replace("from './guest-owner-settings.mjs'","from './guest-owner-settings.mjs?v="+next+"'"))
 edit('public/housebot/index.html',x=>one(x,'app.mjs?v='+before.marker,'app.mjs?v='+next))
 brand.push('public/housebot/guest-owner-settings.mjs','public/housebot/shared-room-camera.mjs','public/housebot/shared-room-camera.css','public/housebot-brand.css','public/housebot/app.mjs','public/housebot/index.html')
}else if(followupMode){
 if(before.marker!=='2027.01.01.248')throw Error('Verify exact preceding continuity release')
 edit('public/housebot/shared-room-camera.mjs',x=>sharedCameraFollowup(x,before.marker,next))
 edit('public/housebot/shared-room-camera.css',x=>x+'\n'+read(join(root,'packages/ui/continuity-followup.css')))
 edit('public/housebot/app.mjs',x=>ownerContinuityFollowup(x,before.marker,next))
 edit('public/housebot/index.html',x=>one(x,'app.mjs?v='+before.marker,'app.mjs?v='+next))
 const nativeInput=process.argv[process.argv.indexOf('--native-preimage')+1]
 if(!process.argv.includes('--native-preimage')||!nativeInput)throw Error('Exact served native helper preimage required')
 const nativePrior=read(nativeInput)
 if(createHash('sha256').update(nativePrior).digest('hex')!=='14cb23c8dadf989a43ccbfacc5ae6c13b3f2fda313f8ed82db91548110c8b957')throw Error('Native helper preimage changed')
 const nativeAsset='public/housebot/native-camera-playback-'+next.split('.').at(-1)+'.mjs'
 if(existsSync(join(base,nativeAsset)))throw Error('Versioned native asset must be new')
 writeFileSync(join(site,nativeAsset),nativePlaybackFollowup(nativePrior),{flag:'wx'})
 brand.push('public/housebot/shared-room-camera.mjs','public/housebot/shared-room-camera.css','public/housebot/app.mjs','public/housebot/index.html',nativeAsset)
}else if(!sensorMode){
const uiFile=name=>read(join(root,'packages/ui',name))
const shared='public/housebot-layout.mjs'
writeFileSync(join(site,shared),uiFile('navigation.mjs')+'\n'+uiFile('composition.mjs'))
brand.push(shared)
const moduleUrl='/housebot-layout.mjs?v='+next
// Preserve all existing transitions, including the existing sheets and score motion.
for(const name of ['public/finish.css','public/readings.css']){
 edit(name,source=>{
  const parts=source.split(/@media\(prefers-reduced-motion:(no-preference|reduce)\)\s*\{/)
  let css=parts[0]
  for(let n=1;n<parts.length;n+=2){
   const segment=parts[n+1];let depth=1,i=0
   while(i<segment.length&&depth){if(segment[i]==='{')depth++;else if(segment[i]==='}')depth--;i++}
   if(depth)throw Error('Review motion rules in '+name)
   css+=(parts[n]==='no-preference'?segment.slice(0,i-1):'')+segment.slice(i)
  }
  return css
 })
 brand.push(name)
}
edit('public/app.mjs',s=>{
 s=one(s,"const color=recorder.open?'#000000':normalTheme","const color=normalTheme")
 s=one(s,"from './agents.mjs?v=2026.12.26.231'","from './agents.mjs?v="+next+"'")
 s=one(s,"from './board.mjs?v=2026.12.26.220'","from './board.mjs?v="+next+"'")
 s=s.replace("system:'turtle-hares'","system:'housebot harness'").replace('Allow notifications for turtle-hares','Allow notifications for housebot harness')
 s=one(s,"rosterChanged:()=>{paintRoute();","rosterChanged:()=>{queueMicrotask(()=>updateRoster(agents.members()));paintRoute();")
 s=one(s,'function installWorkspaceTabs(){' ,'function installWorkspaceTabs(){\n composeWorkspace(document)')
 s=one(s,"page.style.setProperty('--page-bottom',Math.round(foot.top)+'px')",
   "page.style.setProperty('--page-top',Math.round(bounds.top+parseFloat(getComputedStyle(thread).paddingTop||0))+'px');page.style.setProperty('--page-bottom',Math.round(foot.top)+'px')")
 const i=s.indexOf(' function choose(id){',s.indexOf('function installWorkspaceTabs(){'))
 const j=s.indexOf(' for(const [id,sheet] of Object.entries(roots))',i)
 if(i<0||j<=i)throw Error('Review current workspace tab dispatch')
 // The existing conversation implementation keeps message anchors across history paging.
 s=s.slice(0,i)+` const workspaceTabs=retainedTabs({current:()=>current,enter:id=>visit(id),refresh:id=>visit(id,true),
    scroll:id=>scroller(id),home:(id,node)=>id==='all'?Math.max(0,node.scrollHeight-node.clientHeight):0})
 function choose(id){return workspaceTabs.tap(id)}
`+s.slice(j)
 return "import {retainedTabs,composeWorkspace,updateRoster} from '"+moduleUrl+"';\n"+s
})
edit('public/agents.mjs',s=>{
 s=one(s,"button.dataset.agentKey=row.key","button.dataset.agentKey=row.key;button.dataset.condition=row.disabled||row.offline?'offline':row.busy?'working':'idle'")
 s=one(s,"const frame=el('span','agentArt')","const frame=el('span','agentArt');frame.dataset.initial=row.name?.trim().slice(0,1).toUpperCase()||''")
 return s
})
brand.push('public/agents.mjs')
edit('public/board.mjs',s=>{
 s=one(s,"const owner=o=>names.get(o)||o||'Unassigned'","const owner=o=>names.get(o)||assignedName(o)")
 s=one(s,"if(c.linked)by.append(el('span','workLive'", "if(c.linked&&c.owner)by.querySelector('.claimName').dataset.hbOwner=c.owner; if(c.linked)by.append(el('span','workLive'")
 s=one(s,"info.append(el('span','cardContext',parent?.title||plan?.title||'No plan'))","if(parent?.title||plan?.title)info.append(el('span','cardContext',parent?.title||plan?.title))")
 s=one(s,"info.append(priorityIndicator(c.priority))","if(cleanPriority(c.priority)!==50)info.append(priorityIndicator(c.priority))")
 s=one(s,"$('workState').textContent=value","$('workState').textContent=/^Synced /.test(value)?'':value")
 const source=s.indexOf(" $('cardsTab').onclick=")
 const end=s.indexOf("\n",s.indexOf(" $('tablesTab').onclick=",source))
 if(source<0||end<source)throw Error('Review workspace mode actions')
 const modeSwitch=` const modeKey=()=>page==='libraryTasks'?'cards':page
 const modeMemory=new Map()
 const workspaceModes=retainedTabs({
  current:modeKey,
  scroll:()=>page==='cards'||page==='libraryTasks'?($('lane-'+lane)||content):content,
  refresh:()=>sync(),
  enter:which=>{
    if(!canOpen())return
    const old=modeKey()
    if(old)modeMemory.set(old,{query:$('workFind').value,scope:$('taskScope').value,chosen,lane,activeTable})
    const saved=modeMemory.get(which)
    if(page==='libraryTasks'&&which!=='cards')chosen=''
    if(saved){chosen=saved.chosen;lane=saved.lane}
    if(which==='tables'&&saved?.activeTable)showTable(saved.activeTable)
    else open(which)
    if(saved&&!isTablePage()){
     $('workFind').value=saved.query;$('taskScope').value=saved.scope;render()
    }
  }
 })
 for(const id of ['cards','plans','table','tables'])$(id+'Tab').onclick=()=>workspaceModes.tap(id)
`
 s=s.slice(0,source)+modeSwitch+s.slice(end)
 return "import {retainedTabs,assignedName} from '"+moduleUrl+"';\n"+s
})
brand.push('public/board.mjs')
edit('shell.html',s=>one(s,'<button id="linkDevice">','<a class="hb-pair" href="/housebot/?pair-device=1"><svg aria-hidden="true"><use href="/icons.svg#qr-code"/></svg>Pair device</a><button id="linkDevice">'))
edit('public/housebot/index.html',s=>one(s,'./app.mjs?v=2026.12.30.owner3','./app.mjs?v='+next)
 .replace('</svg>History</button>','</svg>Calls</button>')
 .replace('<link rel="stylesheet" href="./archive-view.css">','')
 .replace('Pair Housebot','Pair housebot').replaceAll('Install Housebot','Install housebot').replace('aria-label="Housebot"','aria-label="housebot"'))
edit('public/housebot/calls-view.mjs',s=>{
 const start=s.indexOf(' function render(){list.replaceChildren();')
 const end=s.indexOf(' async function refresh(',start)
 if(start<0||end<start||!s.includes('intercom.owner.calls.audio'))throw Error('Check the existing call playback contract')
 const component=read(join(root,'packages/ui/call-row.mjs'))
 s=s.slice(0,start)+` function render(){
  list.replaceChildren(...rows.map(row=>callRow(row,duration,open)))
  status.textContent=rows.length?'':'No calls yet.'
 }
`+s.slice(end)
 return component+'\n'+s.replace('show(){visible=true;void refresh();','show(){visible=true;').replace("title.textContent=r.caller||'Guest'","title.textContent=callerLabel(r)").replace("meta.textContent=date(r.connected)","meta.textContent=callDate(r.connected)")
})
edit('public/housebot/app.mjs',s=>{
 s=one(s,"'Updated '+new Date().toLocaleTimeString()","''")

 // Retain the stored pane and routing key. Only the existing call-history view mounts.
 s=one(s,"import {mountHistory} from './history-view.mjs';","import {mountCalls} from './calls-view.mjs?v="+next+"';")
 s=one(s,'const h=mountHistory(root,{request,newClient})','const h=mountCalls(root,{request,newClient})')
 s=one(s,"history:['History']","history:['Calls']")
 s=one(s,"notice(selected,['room','cameras'].includes(selected)?'':'');","notice(selected,'');")
 s=one(s,'for(const b of document.querySelectorAll(\'[data-view]\'))b.onclick=()=>select(b.dataset.view)',
 `const liveStage=group($('content'),'section','hb-live-stage');liveStage.hidden=true
 const productTabs=retainedTabs({
  current:()=>presented,
  scroll:id=>id==='cameras'?(sharedOwnerView?.host.shadowRoot?.querySelector('.camera-grid')||page):page,
  enter:id=>select(id),
  refresh:id=>{
    if(id==='room'||id==='cameras'){sharedOwnerLastInventory=0;return refreshRoom()}
    const pane=panes.get(id)
    if(id==='history'&&pane.media[0]?.refresh)return pane.media[0].refresh()
    return load(id,true)
  }
 })
 bindTabs($('shell'),productTabs)`)
 s=one(s,'const root=panes.get(selected).root;if(sharedOwnerView.host.parentNode!==root)','const root=liveStage;if(sharedOwnerView.host.parentNode!==root)')
 s=one(s,"view=presented=viewName;const current=", "view=presented=viewName;liveStage.hidden=!['room','cameras'].includes(view);const current=")
 s=one(s,"if(view!==selected)return;page.scrollTop=current.scroll;if(['room','cameras'].includes(selected))void sharedOwner(selected)","if(view!==selected)return;page.scrollTop=current.scroll")
 s=one(s,"sharedOwnerView?.close();sharedOwnerView=null;", "sharedOwnerView?.host.remove();sharedOwnerView?.close();sharedOwnerView=null;")
 s=one(s,'mediaViews.push(audio,guests);','arrangePreferences(root);mediaViews.push(audio,guests);')
 s="import {retainedTabs,bindTabs,arrangePreferences,group} from '"+moduleUrl+"';\n"+s
 const at=s.indexOf("const tools=node('section',null,'owner-settings-tools');")
 const end=s.indexOf('const guestClient=newClient()',at)
 if(at<0||end<at||!s.slice(at,end).includes("Camera sync"))throw Error('Review current owner settings')
 s=s.slice(0,at)+s.slice(end)
 s=one(s,'root.append(tools);','')
 s=one(s,'deviceSection.append(pair);root.prepend(deviceSection);',`const ipad=node('button','iPad mode','settings-row')
 ipad.type='button';ipad.onclick=()=>select('ipad')
 const actions=node('div',null,'device-actions')
 actions.append(pair,ipad)
 deviceSection.append(actions);root.prepend(deviceSection);`)
 s=one(s,"$('openCameraSync').hidden=true;$('roomCaptureLaunch').hidden=view!=='room';",
    "$('openCameraSync').hidden=view!=='cameras';$('roomCaptureLaunch').hidden=view!=='room';")
 s=one(s," let captureButton=$('roomCaptureLaunch')",
    " const syncAction=$('openCameraSync');syncAction.setAttribute('aria-label','Camera sync');syncAction.textContent='Sync';$('state').before(syncAction);\n let captureButton=$('roomCaptureLaunch')")
 s=one(s,"entry.style.cssText='border-top:1px solid #323232;padding:0 2px 3px'","entry.className='device-entry'")
 s=one(s,"heading.style.cssText='padding:12px 0;cursor:pointer;overflow-wrap:anywhere;font-size:14px'","heading.className='device-summary'")
 s=s.replace("offline?'Housebot offline':'Pair Housebot'","offline?'housebot offline':'Pair housebot'")
 s=one(s,'approvals.fromLink()',`approvals.fromLink()
 if(new URL(location.href).searchParams.get('pair-device')==='1'){
  history.replaceState(null,'',location.pathname)
  void approvals.scan()
 }`)
 return one(s,"node('button','Pair sensor','settings-row')","node('button','Pair device','settings-row')")
  .replace("node('button','Room capture')","node('button','Scan room')")
  .replace("from './shared-room-camera.mjs'","from './shared-room-camera.mjs?v="+next+"'")
})
edit('public/housebot/shared-room-camera.css',s=>[s,uiFile('room-installed.css'),uiFile('station-layout.css'),uiFile('scene.css'),uiFile('media-composition.css')].join('\n'))
edit('public/housebot/shared-room-camera.mjs',s=>{
 s=one(s,"x:v.x+7,y:v.y-7","x:Math.min(w-5,Math.max(5,v.x+(v.x+displayName.length*6.6+10>w?-7:7))),y:Math.max(14,Math.min(h-6,v.y-7)),'text-anchor':v.x+displayName.length*6.6+10>w?'end':'start'")
 s=one(s,'function mountRoom(cap,section){',`function mountRoom(cap,section){
 let manipulated=false
 const rememberGesture=e=>{if(e.isTrusted)manipulated=true}
 section.addEventListener('pointerdown',rememberGesture,{passive:true})
 section.addEventListener('wheel',rememberGesture,{passive:true})
 `)
 s=one(s,"roomViewer=v;if(hadPreview||rememberRoomView)","roomViewer=v;if(!manipulated&&!rememberRoomView&&Math.abs(v.viewState().zoomFactor-1)<.001)v.zoom(Math.max(1.17,Math.min(1.45,box.clientHeight/box.clientWidth*1.22)));if(hadPreview||rememberRoomView)")
 s=one(s," function setView(view){paused=false;",""+` const wide=matchMedia('(min-width:800px) and (min-height:480px)')
 let displayed=''
 function arrangeCameras(){
   if(closed||!panels.room)return
   const onCamera=displayed==='cameras'
   const count=tiles.filter(t=>!t.button.hidden).length
   const atlas=onCamera&&wide.matches&&count===3&&panels.cameras?.querySelector('.camera-play-overlay')?.hidden
   const change=layout.classList.contains('camera-atlas')!==!!atlas
   layout.dataset.feeds=String(count)
   layout.classList.toggle('camera-atlas',!!atlas)
   panels.room.hidden=displayed!=='room'&&!atlas
   if(change&&atlas)requestAnimationFrame(()=>{roomViewer?.requestRender();void refreshProjection()})
 }
 wide.addEventListener('change',arrangeCameras)
 function setView(view){displayed=view;paused=false;`)
 s=one(s,"layout.classList.toggle('camera-only',view==='cameras');","layout.classList.toggle('camera-only',view==='cameras');arrangeCameras();")
 s=one(s,"debugView?.resume();detailSizer?.update();","arrangeCameras();debugView?.resume();detailSizer?.update();")
 s=one(s,"closed=true;debugView?.close();","closed=true;wide.removeEventListener('change',arrangeCameras);debugView?.close();")
 s=one(s,'shadow.prepend(layout);' ,'mediaDeck(layout,panels.room,panels.cameras);shadow.prepend(layout);')
 s="import {mediaDeck} from '"+moduleUrl+"';\n"+s
 // The resident debug feed has no place among live camera cards. The owner API remains available.
 s=one(s,"debugWanted=view==='cameras'","debugWanted=false")
 s=one(s,'debugView=makeDebug();if(debugView)strip.append(debugView.card);','')
 s=one(s,'t.state.textContent=status;t.state.title=text;',`t.button.dataset.state=playing?'live':status==='Unavailable'?'offline':'pending';t.state.textContent=status;t.state.title=status;`)
 s=one(s,'t.state.textContent=text;t.state.title=text;',`t.button.dataset.state=good?'live':text==='Unavailable'?'offline':'pending';t.state.textContent=good?'Live':text==='Unavailable'?'Unavailable':'Connecting';t.state.title=t.state.textContent;`)
 // Use the same roles as the home app. Natural splat colors and camera frames are unchanged.
 return s.split('\n').map(line=>{
  if(line.includes("style.href='/housebot/shared-room-camera.css'"))line=line.replace("style.href='/housebot/shared-room-camera.css'","style.href='/housebot/shared-room-camera.css?v="+next+"'")
  if(line.includes('data-room-edge'))line=line.replaceAll('#67a5ff','var(--geometry)')
  if(line.includes('function paintOverlay'))line=line.replaceAll('#67a5ff','var(--camera-base)').replaceAll('#c9ddff','var(--text)')
  return line.replaceAll('#ff5cc8','var(--camera)')
 }).join('\n')
})
integrateContinuity({edit,uiFile,next,brand})
} // Existing home and harness templates
const after=run(installer,'stamp',site,next)
if(ownerQrExpected)verifyOwnerQr290(site,ownerQrExpected)
if(harnessNavExpected)verifyHarnessNav291(site,harnessNavExpected)
const digest=p=>createHash('sha256').update(readFileSync(p)).digest('hex')
const changed=[]
function walk(folder){
 for(const f of readdirSync(folder,{withFileTypes:true})){
  const actual=join(folder,f.name)
  if(f.isDirectory()){walk(actual);continue}
  if(!f.isFile())throw Error('Unexpected overlay asset')
  const key=relative(site,actual).split(sep).join('/')
  const prior=join(base,key)
  if(!existsSync(prior)||digest(prior)!==digest(actual)){
   if(!brand.includes(key)&&!['shell.html','public/app.mjs','public/worker.js','public/release.json','public/housebot/app.mjs',
    'public/housebot/shared-room-camera.mjs','public/housebot/shared-room-camera.css','public/housebot/calls-view.mjs'].includes(key))throw Error('Unplanned change '+key)
   changed.push(key)
  }
 }
}
walk(site)
for(const key of changed.filter(x=>/\.m?js$/.test(x))){
 const checked=spawnSync(process.execPath,['--check',join(site,key)],{encoding:'utf8',windowsHide:true})
 if(checked.status!==0)throw Error('Syntax check failed '+key+' '+checked.stderr.slice(0,280))
}
writeFileSync(join(stage,'updates.json'),JSON.stringify(changed,null,2))
console.log(JSON.stringify({from:before.marker,to:after.marker,changed:changed.length}))
