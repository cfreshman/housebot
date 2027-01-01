// Owner-local shared defaults. Called only after the existing paired owner
// authority has been validated by the mounted provider.
import {readFileSync} from 'node:fs';
import {mkdir,writeFile,rename,unlink} from 'node:fs/promises';
import {join} from 'node:path';
import {randomUUID} from 'node:crypto';
export const DEFAULT_INTERCOM_AUDIO=Object.freeze({policy:'all-known',denoise:false});
export function validateAudioPolicy(value){
 if(!value||typeof value!=='object'||Array.isArray(value)||Object.keys(value).some(k=>!['policy','denoise'].includes(k))||!['call-only','all-known'].includes(value.policy)||typeof value.denoise!=='boolean')throw Error('Invalid intercom audio preference');
 return {policy:value.policy,denoise:value.denoise};
}
export function createOwnerIntercomAudioPreferences({instanceRoot}){
 if(typeof instanceRoot!=='string'||!instanceRoot)throw Error('Owner-local state directory required');
 const file=join(instanceRoot,'intercom-owner-audio-preferences.json');let current={...DEFAULT_INTERCOM_AUDIO},serial=Promise.resolve(),source='default';
 try{const parsed=JSON.parse(readFileSync(file,'utf8'));if(parsed.schema!==1||Object.keys(parsed).some(k=>!['schema','policy','denoise'].includes(k)))throw Error('Invalid preferences');current=validateAudioPolicy({policy:parsed.policy,denoise:parsed.denoise});source='saved'}catch(e){if(e.code!=='ENOENT')source='unreadable'}
 return {get(){return {...current}},status(){return {preferences:{...current},source}},set(value){const choice=validateAudioPolicy(value);const job=serial.then(async()=>{await mkdir(instanceRoot,{recursive:true});const tmp=file+'.'+randomUUID()+'.new';try{await writeFile(tmp,JSON.stringify({schema:1,...choice})+'\n',{flag:'wx',mode:0o600});await rename(tmp,file)}finally{await unlink(tmp).catch(()=>{})}current=choice;source='saved';return {preferences:{...current},source}});serial=job.catch(()=>{});return job}};
}
// One session uses its initial accepted choice through roster/epoch changes.
// Both spoken and UI acceptance call remember() with the same owner preference.
export function createAcceptedAudioPolicies(){
 const sessions=new Map();
 return {remember(sessionId,choice){if(typeof sessionId!=='string'||!sessionId)throw Error('Accepted session required');const prior=sessions.get(sessionId);if(prior)return {...prior};const value=validateAudioPolicy(choice);sessions.set(sessionId,value);return {...value}},get(sessionId){const value=sessions.get(sessionId);return value?{...value}:null},size(){return sessions.size},reconcile(acceptedIds){const active=new Set(acceptedIds);for(const key of sessions.keys())if(!active.has(key))sessions.delete(key)}};
}