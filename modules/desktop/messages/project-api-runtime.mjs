/** Ordinary Pi OpenAI API provider using the existing owner-configured project credential.
 * Runtime is in-memory and disposable, with no key or model changes to any other Pi profile.
 */
import {lstatSync,readFileSync} from 'node:fs';
import {access} from 'node:fs/promises';
import {parseEnv} from 'node:util';
import {join} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
const root=fileURLToPath(new URL('..',import.meta.url));
function projectKey(projectRoot=root){
 const file=join(projectRoot,'.env.local');
 const stat=lstatSync(file,{throwIfNoEntry:false});
 if(!stat?.isFile()||stat.nlink!==1||stat.size>65536)return undefined;
 const key=parseEnv(readFileSync(file,'utf8')).OPENAI_API_KEY?.trim();
 return /^sk-[^\s]{20,}$/.test(key||'')?key:undefined;
}
export function projectApiConfigured({projectRoot=root}={}){try{return !!projectKey(projectRoot)}catch{return false;}}
export async function openProjectApiRuntime(pi,{projectRoot=root,aiModule}={}){
 const key=projectKey(projectRoot);if(!key)throw Error('OpenAI project API not configured.');
 if(!pi?.ModelRuntime?.create)throw Error('Pi model runtime not installed.');
 let ai=aiModule;
 if(!ai){
  for(const path of [join(projectRoot,'messages','node_modules','@earendil-works','pi-ai','dist','index.js'),join(projectRoot,'work','puli-pi-sdk-check','node_modules','@earendil-works','pi-ai','dist','index.js')]){
   try{await access(path)}catch{continue;}
   ai=await import(pathToFileURL(path).href);break;
  }
 }
 if(!ai?.InMemoryCredentialStore||!ai?.InMemoryModelsStore)throw Error('Pi in-memory provider runtime unavailable.');
 const runtime=await pi.ModelRuntime.create({allowModelNetwork:false,refreshOnCreate:false,modelsPath:null,credentials:new ai.InMemoryCredentialStore(),modelsStore:new ai.InMemoryModelsStore()});
 try{
  await runtime.setRuntimeApiKey('openai',key);
  if(!runtime.getProvider('openai'))throw Error('Native OpenAI provider unavailable.');
  return {pi,runtime};
 }catch(error){await runtime.dispose();throw error;}
}
