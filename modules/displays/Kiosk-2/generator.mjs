import {randomUUID,randomInt} from 'node:crypto';
import {readFile,mkdir,writeFile,rename,readdir} from 'node:fs/promises';
import {existsSync} from 'node:fs';
import {join,dirname,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createRequire} from 'node:module';
import {Script} from 'node:vm';
import {request as httpRequest} from 'node:http';
import {Readable} from 'node:stream';
import {openGallery,hash,validSha} from './core.mjs';
import {startKiosk2} from './server.mjs';

const here=dirname(fileURLToPath(import.meta.url)),repo=resolve(here,'..');
const model='Muse Glimmer 1.5 30B';
const conceptEffort='low',canvasEffort='low';
export const kiosk2ModelPolicy=Object.freeze({model,conceptEffort,canvasEffort});
const validRun=id=>typeof id==='string'&&/^[a-f0-9-]{36}$/.test(id);
const conceptPrompt=`You are an ambitious independent graphic artist designing a genuinely original 16:9 artwork for a large TV. Think like an artist, not an icon designer. Make an intentional full-canvas composition: a distinctive visual idea and a strong organization of shapes, space, visual hierarchy, tension, repetition, movement, scale or surprise. Design a complete graphic work people would enjoy walking past, not a centered isolated object, decorative clipart, simple symmetry, an icon on black, or a generic gradient. Vary subject matter and algorithmic structure radically between works. Flat color, deliberate edges, compelling palette, purposeful detail. Use depth or density only when it serves the composition. No text. You have Canvas 2D paths, fills, transforms, seeded random variation, repetition and procedural geometry. Choose a concept that is actually achievable in that medium. Return only JSON with a concise title and a concrete ambitious composition plan: {"title":"...","composition":"..."}. Do not write the program yet.`;
const codePrompt=`Implement the supplied composition as a complete original 1600x900 graphic artwork using JavaScript Canvas 2D. Make it look designed, not like a generic mathematical demo or centered illustration. Commit to the layout all the way to the edges: foreground/background relationships, hierarchy, interesting rhythm, distinctive silhouette and carefully chosen flat palette appropriate to the plan. Use algorithmic structure to make coherent variations from different seeds. Purposeful detail and negative space matter more than complexity for its own sake. Do not reduce a composition to a single emblem on a black wall; choose the canvas ground deliberately. No text, labels or gradients used as a substitute for composition. Define exactly function draw(ctx,W,H,random), W=1600,H=900, random() seeded in [0,1). Render one complete frame synchronously. No external resources, DOM, network, imports, time, or animation. Return only runnable JavaScript.`;
const strip=s=>s.trim().replace(/^\x60\x60\x60(?:json|javascript|js)?\s*\r?\n([\s\S]*?)\r?\n\x60\x60\x60$/i,'$1').trim();
export function parseIdea(raw){const x=JSON.parse(strip(raw));if(typeof x.title!=='string'||!x.title.trim()||typeof x.composition!=='string'||!x.composition.trim())throw Error('Concept was incomplete.');return {title:x.title.trim(),composition:x.composition.trim()}}
export function validateCode(raw){const source=strip(raw)+'\n';new Script(source,{filename:'generated-canvas.js'});if(!/\b(?:function\s+draw\s*\(|(?:const|let|var)\s+draw\b)/.test(source))throw Error('Canvas program must define draw.');return source}
export function conceptMessages(titles,brief=''){return [{role:'system',content:conceptPrompt},{role:'user',content:'Recent titles for variety only: '+JSON.stringify(titles)+'\nMake a new work with a different artistic structure.'+(brief?'\nCreative direction: '+brief:'')}]}
export function codeMessages(idea){return [{role:'system',content:codePrompt},{role:'user',content:JSON.stringify(idea)}]}
function localRequest(url,options){return new Promise((resolve,reject)=>{const req=httpRequest(url,{method:options.method,headers:options.headers,signal:options.signal,agent:false},res=>resolve(new Response(Readable.toWeb(res),{status:res.statusCode})));req.on('error',reject);req.end(options.body)})}
export async function localCompletion(lease,messages,{signal,seed,phase,progress=()=>{},fetcher=localRequest}={}){
 const endpoint=new URL(lease.baseUrl+'/chat/completions');if(endpoint.protocol!=='http:'||endpoint.hostname!=='127.0.0.1'||!endpoint.port||!lease.apiKey||!Number.isSafeInteger(lease.contextWindow))throw Error('Local engine lease required.');
 const began=Date.now();const body={model:'glimmer',messages,reasoning_effort:phase==='Concept'?conceptEffort:canvasEffort,seed,max_tokens:lease.contextWindow,stream:true,stream_options:{include_usage:true},return_progress:true,timings_per_token:true,cache_prompt:false,temperature:.8,top_k:64,top_p:.95,min_p:0,repeat_penalty:1,presence_penalty:0};
 const response=await fetcher(endpoint,{method:'POST',headers:{Authorization:'Bearer '+lease.apiKey,'Content-Type':'application/json'},body:JSON.stringify(body),signal});
 if(!response.ok)throw Error('Local Glimmer HTTP '+response.status);
 let buffer='',text='',thinking='',usage,finish,last=0,firstAt,promptProgress,timings;const decoder=new TextDecoder();
 for await(const bytes of response.body){buffer+=decoder.decode(bytes,{stream:true});let i;while((i=buffer.indexOf('\n'))>=0){const line=buffer.slice(0,i).trim();buffer=buffer.slice(i+1);if(!line.startsWith('data:'))continue;const raw=line.slice(5).trim();if(raw==='[DONE]')continue;const ev=JSON.parse(raw);if(ev.error)throw Error('Local generation failed.');if(ev.usage)usage={input:ev.usage.prompt_tokens,output:ev.usage.completion_tokens,total:ev.usage.total_tokens};if(Number.isSafeInteger(ev.prompt_progress?.processed)&&Number.isSafeInteger(ev.prompt_progress?.total))promptProgress={processed:ev.prompt_progress.processed,total:ev.prompt_progress.total};if(ev.timings){const t={};for(const k of ['prompt_n','prompt_ms','prompt_per_second','predicted_n','predicted_ms','predicted_per_second'])if(Number.isFinite(ev.timings[k]))t[k]=ev.timings[k];if(Object.keys(t).length)timings=t}for(const c of ev.choices||[]){if(typeof c.delta?.reasoning_content==='string')thinking+=c.delta.reasoning_content;if(typeof c.delta?.content==='string'){if(c.delta.content)thinking='';firstAt??=Date.now();text+=c.delta.content}if(c.finish_reason)finish=c.finish_reason}if(Date.now()-last>=1500){last=Date.now();progress({phase,publicBytes:Buffer.byteLength(text),elapsedMs:last-began,...(promptProgress?{promptProgress}:{}),...(timings?{timings}:{}),...(thinking?{thinking}:{})})}}}
 if(finish!=='stop'||!text.trim())throw Error('Glimmer returned no complete public result.');
 return {text,usage,timings,elapsedMs:Date.now()-began,firstPublicMs:firstAt?firstAt-began:null};
}
async function renderPreview({root,source,meta}){
 const app=await startKiosk2({root:join(root,'preview'),port:0});
 let browser;try{
  const item=await app.gallery.storeSource(source,meta);
  const require=createRequire(join(repo,'work','pwa-browser-check','package.json'));
  const {chromium}=require('playwright-core');
  const exe=process.env.KIOSK2_BROWSER||['C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe','C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe'].find(existsSync);
  browser=await chromium.launch({headless:true,args:['--disable-gpu'],...(exe?{executablePath:exe}:{})});
  const page=await browser.newPage({viewport:{width:1600,height:900},deviceScaleFactor:1});
  await page.goto(app.url);await page.waitForFunction(()=>document.querySelector('#archive-state')?.textContent==='Archived',{},{timeout:120000});
  const sample=await page.evaluate(()=>{const image=document.querySelector('#art');const c=document.createElement('canvas');c.width=160;c.height=90;const ctx=c.getContext('2d');ctx.drawImage(image,0,0,160,90);const pixels=ctx.getImageData(0,0,160,90).data;let colors=new Set();for(let i=0;i<pixels.length;i+=4)colors.add((pixels[i]>>4)*256+(pixels[i+1]>>4)*16+(pixels[i+2]>>4));return {colors:colors.size}});
  if(sample.colors<2)throw Error('Artwork rendered as a uniform blank frame.');
  const records=join(root,'preview','records');let record;for(const name of await readdir(records)){const r=JSON.parse(await readFile(join(records,name),'utf8'));if(r.sourceSha256===item.sourceSha256&&r.seed===meta.defaultSeed){record=r;break}}
  if(!record||!validSha(record.frameSha256))throw Error('No exact preview viewer receipt.');const bytes=await readFile(join(root,'preview','frames',record.frameSha256+'.png'));if(hash(bytes)!==record.frameSha256)throw Error('Preview frame integrity mismatch.');
  return {bytes,sha:record.frameSha256,width:record.width,height:record.height,colors:sample.colors};
 }finally{await browser?.close();await app.close()}
}
async function atomic(file,data){const tmp=file+'.'+randomUUID()+'.tmp';await writeFile(tmp,JSON.stringify(data,null,2)+'\n');await rename(tmp,file)}
export async function createArtwork({lease,root,gallery,signal,runId=randomUUID(),brief='',retryRunId,completion=localCompletion,render=renderPreview,progress=()=>{}}){
 if(!validRun(runId))throw Error('Invalid run ID.');const run=join(root,runId);await mkdir(run,{recursive:true});const seed=randomInt(0,0x100000000),started=Date.now();
 // Every stage is a new HTTP request, and its whole messages array is assembled here. No Pi conversation, tools, chat, AGENTS or prior inference state.
 const titles=(await gallery.list()).slice(0,16).map(x=>x.title);
 let concept,ideaResult,idea;if(retryRunId){if(!validRun(retryRunId)||retryRunId===runId)throw Error('Invalid prior concept run.');const prior=join(root,retryRunId);const text=await readFile(join(prior,'concept-output.txt'),'utf8');idea=parseIdea(text);if(JSON.stringify(idea)!==JSON.stringify(JSON.parse(await readFile(join(prior,'concept.json'),'utf8'))))throw Error('Saved concept changed.');ideaResult={text};try{const saved=JSON.parse(await readFile(join(prior,'concept-receipt.json'),'utf8'));ideaResult={...saved,text}}catch(e){if(e.code!=='ENOENT')throw e}}else{concept=conceptMessages(titles,brief);progress({phase:'Concept',messages:concept.length,publicBytes:0,promptProgress:null,timings:null});ideaResult=await completion(lease,concept,{signal,seed,phase:'Concept',progress});idea=parseIdea(ideaResult.text)}
 await writeFile(join(run,'concept-output.txt'),ideaResult.text);await atomic(join(run,'concept.json'),idea);await atomic(join(run,'concept-receipt.json'),{usage:ideaResult.usage,timings:ideaResult.timings,elapsedMs:ideaResult.elapsedMs,firstPublicMs:ideaResult.firstPublicMs});progress({phase:'Composition',title:idea.title,conceptMs:ideaResult.elapsedMs,...(retryRunId?{retryRunId}:{})});
 const code=codeMessages(idea);progress({phase:'Canvas',messages:code.length,publicBytes:0,promptProgress:null,timings:null,title:idea.title});
 const codeResult=await completion(lease,code,{signal,seed,phase:'Canvas',progress});await writeFile(join(run,'canvas-output.txt'),codeResult.text);
 const source=validateCode(codeResult.text),meta={title:idea.title,model,effort:canvasEffort,defaultSeed:seed,generatedAt:new Date().toISOString(),generationMs:Date.now()-started};
 await writeFile(join(run,'art.js'),source);
 progress({phase:'Preview',title:idea.title});const rendered=await render({root:run,source,meta});await writeFile(join(run,'art.png'),rendered.bytes);
 const receipt={runId,meta,idea,sourceSha256:hash(source),frameSha256:hash(rendered.bytes),width:rendered.width,height:rendered.height,colors:rendered.colors,concept:{...(retryRunId?{reusedFrom:retryRunId}:{messages:concept.length,inputBytes:Buffer.byteLength(JSON.stringify(concept)),effort:conceptEffort}),usage:ideaResult.usage,timings:ideaResult.timings,ms:ideaResult.elapsedMs,firstPublicMs:ideaResult.firstPublicMs},canvas:{messages:code.length,inputBytes:Buffer.byteLength(JSON.stringify(code)),effort:canvasEffort,usage:codeResult.usage,timings:codeResult.timings,ms:codeResult.elapsedMs,firstPublicMs:codeResult.firstPublicMs},createdAt:new Date().toISOString()};
 await atomic(join(run,'receipt.json'),receipt);return receipt;
}
export async function publishArtwork({gallery,root,receipt,active=()=>true,signal}){
 if(!validRun(receipt.runId)||!validSha(receipt.sourceSha256)||!validSha(receipt.frameSha256))throw Error('Invalid preview receipt.');
 const run=join(root,receipt.runId),source=await readFile(join(run,'art.js')),bytes=await readFile(join(run,'art.png'));
 if(hash(source)!==receipt.sourceSha256||hash(bytes)!==receipt.frameSha256)throw Error('Preview changed.');
 signal?.throwIfAborted();if(!active())throw Error('Artwork publication authority closed.');const item=await gallery.storeSource(source,receipt.meta);return {item,previewFrameSha256:receipt.frameSha256}; // The actual TV viewer archives its own displayed frame; never pre-claim that receipt.
}
export function dueOrdinal(now,startAt,everyMs){return now<startAt?-1:Math.floor((now-startAt)/everyMs)}
export async function startGenerator({folder,leaseLocalPiModel,canStart,clock=Date.now,interval=5000,manualOnly=false,makeArtwork=createArtwork,publish=publishArtwork,gallery:providedGallery}){
 await mkdir(folder,{recursive:true});const configFile=join(folder,'config.json'),stateFile=join(folder,'state.json');
 let config={enabled:false,everyMs:900000,startAt:0,lastOrdinal:-1},state={phase:'Paused'},task=null,serial=Promise.resolve();
 try{config={...config,...JSON.parse(await readFile(configFile,'utf8'))}}catch(e){if(e.code!=='ENOENT')throw e}
 try{state=JSON.parse(await readFile(stateFile,'utf8'));if(['Starting','Concept','Composition','Canvas','Preview'].includes(state.phase))state={phase:'Interrupted',at:clock()}}catch(e){if(e.code!=='ENOENT')throw e}
 const gallery=providedGallery||await openGallery();const root=join(gallery.root,'generator-runs');await mkdir(root,{recursive:true});
 // A restarted process advances past elapsed occurrences; never catch up a backlog.
 if(config.enabled&&config.startAt){const current=dueOrdinal(clock(),config.startAt,config.everyMs);if(current>config.lastOrdinal){config.lastOrdinal=current;await atomic(configFile,config)}}
 const save=()=>atomic(configFile,config),set=async patch=>{state={...state,...patch,at:clock()};await atomic(stateFile,state)};
 const status=()=>({enabled:!manualOnly&&config.enabled,manualOnly,everyMs:config.everyMs,startAt:config.startAt,lastOrdinal:config.lastOrdinal,busy:!!task,...state});
 const start=async({previewOnly,brief='',retryRunId})=>{if(task||!canStart())return {accepted:false,reason:'Local engine busy or not ready.'};const runId=randomUUID(),ctrl=new AbortController();const operation={runId,ctrl};task=operation;
 try{await set({phase:'Starting',runId,previewOnly,error:null,receipt:null,published:null,retryRunId:retryRunId||null})}catch(e){task=null;throw e}
 operation.done=(async()=>{let lease;try{
  lease=await leaseLocalPiModel({model:'glimmer',signal:ctrl.signal,rejectIfBusy:true,keepResident:true});
  // lease holds sole local engine across both independent model requests.
  const receipt=await makeArtwork({lease,root,gallery,signal:ctrl.signal,runId,brief,retryRunId,progress:patch=>{serial=serial.then(()=>set(patch)).catch(()=>{})}});
  await serial;lease.close();lease=null;
  if(previewOnly)await set({phase:'Review',receipt});
  else{const published=await publish({gallery,root,receipt});await set({phase:'Published',receipt,published})}
 }catch(e){await serial;await set({phase:ctrl.signal.aborted?'Cancelled':'Failed',error:ctrl.signal.aborted?null:String(e.message||e).slice(0,300)})}finally{lease?.close();if(task===operation)task=null}})();return {accepted:true,runId};}
 async function tick(){if(manualOnly||!config.enabled||!config.startAt)return;const ordinal=dueOrdinal(clock(),config.startAt,config.everyMs);if(ordinal<=config.lastOrdinal)return;config.lastOrdinal=ordinal;await save();if(task||!canStart())return;await start({previewOnly:false})}
 const timer=manualOnly?null:setInterval(()=>{serial=serial.then(tick).catch(()=>{})},interval);timer?.unref();
 return {status,async command(request){const {action}=request;if(action==='status')return status();if(action==='preview')return start({previewOnly:true,brief:typeof request.brief==='string'?request.brief:'',retryRunId:request.retryRunId});if(action==='cancel'){if(!task||request.runId!==task.runId)return {cancelled:false,reason:'No matching active run.'};task.ctrl.abort();return {cancelled:true,runId:task.runId}};if(action==='publish'){if(task||state.phase!=='Review'||request.runId!==state.receipt?.runId)throw Error('No matching completed preview.');const published=await publish({gallery,root,receipt:state.receipt});await set({phase:'Published',published});return status()}if(action==='pause'){config.enabled=false;await save();return status()}if(action==='resume'){if(manualOnly)throw Error('Use the existing Turtle automation for recurring Kiosk 2 work.');if(!Number.isSafeInteger(request.startAt)||request.startAt<=0||!Number.isSafeInteger(request.everyMs)||request.everyMs<=0)throw Error('Set the existing integer schedule anchor and interval.');config={enabled:true,startAt:request.startAt,everyMs:request.everyMs,lastOrdinal:dueOrdinal(clock(),request.startAt,request.everyMs)};await save();return status()}throw Error('Unknown Kiosk2 generator action.')},stop(){clearInterval(timer)},tick};
}