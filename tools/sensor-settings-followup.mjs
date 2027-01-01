import {readFileSync,writeFileSync,existsSync} from 'node:fs';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
const hash=b=>createHash('sha256').update(b).digest('hex');
export function exactPatch(old,edits){
 let at=old.length;const parts=[];
 for(const e of [...edits].reverse()){
  if(!Number.isSafeInteger(e.at)||!Number.isSafeInteger(e.remove)||e.at<0||e.remove<0||e.at+e.remove>at||typeof e.insert!=='string')throw Error('Invalid exact static patch');
  parts.unshift(old.subarray(e.at+e.remove,at));parts.unshift(Buffer.from(e.insert,'utf8'));at=e.at
 }
 parts.unshift(old.subarray(0,at));return Buffer.concat(parts)
}
export function sensorSettingsAsset(root,base,row){
 const target=join(base,row.target);
 if(row.before===null){if(existsSync(target))throw Error('Expected a new versioned asset '+row.target)}
 else if(!existsSync(target)||hash(readFileSync(target))!==row.before)throw Error('Review exact 289 preimage '+row.target);
 let data;
 if(row.source)data=readFileSync(join(root,row.source));
 else{
  const src=readFileSync(join(base,row.input||row.target));
  if(row.input&&hash(src)!==row.inputSha)throw Error('Review exact 289 source input '+row.input);
  data=exactPatch(src,row.edits)
 }
 if(hash(data)!==row.after)throw Error('Review exact 289 output '+row.target);
 return data
}
export function applySensorSettings(root,base,site,brand){
 const rows=JSON.parse(readFileSync(join(root,'tools/ui-releases/289/patches.json'),'utf8')).hub;
 for(const row of rows){const data=sensorSettingsAsset(root,base,row);writeFileSync(join(site,row.target),data,row.before===null?{flag:'wx'}:{});brand.push(row.target)}
}
