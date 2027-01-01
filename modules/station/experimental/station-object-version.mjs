import {readFile} from 'node:fs/promises'
import {join,dirname} from 'node:path'
export const currentGenerationVersion='image-first-mlx-pbr-v1'
export const unknownGenerationVersion='unknown'
const versions=new Set([currentGenerationVersion,'exact-view-repair-v1','measured-angle-v3','blocking-repair','unknown'])
// Exact stable portions of the actual producer templates, not dates, model
// names, view count, or inferred subject characteristics.
export function promptGenerationVersion(prompt){
 if(typeof prompt!=='string')return unknownGenerationVersion
 if(/^High-quality realistic reference photograph of a single complete /.test(prompt))return currentGenerationVersion
 if(/^Show what the real [^\n]+ actually looks like from each of these exact four camera positions\. The supplied gray 2x2 sheet is the EXACT authority for camera orientation, viewing angle, orthographic projection, facing direction and fixed object pose\./.test(prompt))return 'exact-view-repair-v1'
 if(/^Color and locally repair this exact technical 2x2 orthographic sheet of [^\n]+\. Do not change the cameras, projected outlines, relative dimensions, or white space\. The actual visible input shapes are:/.test(prompt))return 'measured-angle-v3'
 if(/^This image shows a broken 3D model of a real object: [^\n]+\. Repair and paint it as a realistic, complete object\. The four gray renders are rough blocking shapes of one object in a fixed 2x2 contact sheet\./.test(prompt))return 'blocking-repair'
 return unknownGenerationVersion
}
export function completedGenerationVersion(record){
 if(record?.generationVersion===currentGenerationVersion&&record?.conditioning?.mode==='image-first-mlx-pbr'&&record?.conditioning?.provenance==='reconstruction/mlx-provenance.json')return currentGenerationVersion
 const tag=promptGenerationVersion(record?.prompt)
 return tag!==currentGenerationVersion&&tag!=='unknown'&&record?.conditioning?.viewset==='reconstruction/viewset/provenance.json'&&record?.reconstruction==='Hunyuan3D-2mv turbo'?tag:unknownGenerationVersion
}
// Historical failure receipts do not contain source prompts. A detached,
// receipt-bound projection may recover a version from retained producer evidence,
// without altering the immutable original failure record.
export async function failureGenerationVersion(store,record){
 if(!record)return unknownGenerationVersion
 if(versions.has(record.generationVersion)&&record.generationVersion!=='unknown'&&/^[a-f0-9]{64}$/.test(record.promptSha256||''))return record.generationVersion
 try{
  const file=join(dirname(store.root),'kiosk3d-version-evidence',record.id+'.json')
  const e=JSON.parse(await readFile(file,'utf8'))
  if(e.id===record.id&&e.receiptSha256===record.receiptSha256&&/^[a-f0-9]{64}$/.test(e.promptSha256||'')&&versions.has(e.generationVersion)&&e.generationVersion!=='unknown')return e.generationVersion
 }catch{}
 return unknownGenerationVersion
}
