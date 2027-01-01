// Wrap existing exact owner room asset provider. No new grant or media source.
// Additional variant and ONE immutable preview asset key only.
import {readFile,stat,open} from 'node:fs/promises';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
const PREVIEW='preview.points',CHUNK=65536;
export function progressiveRoomAssets(base,{previewDir}){
 async function descriptor(){
  const m=JSON.parse(await readFile(join(previewDir,'preview-point-manifest.json'),'utf8'));
  if(m.schema!==1||m.format!=='station-display-f32-rgba8-v1'||m.coordinateFrame!=='station-display'||m.recordBytes!==16||!Number.isSafeInteger(m.pointCount)||m.pointCount<1||m.pointCount>65536||m.size!==m.pointCount*16||m.chunkBytes!==CHUNK||!(/^[a-f0-9]{64}$/.test(m.sha256))||m.file!=='preview-'+m.sha256+'.bin')throw Error('Invalid immutable preview');
  const path=join(previewDir,m.file),s=await stat(path);if(!s.isFile()||s.size!==m.size)throw Error('Missing point preview');
  return{path,asset:{key:PREVIEW,version:s.size+'-'+s.mtimeMs,size:s.size,chunkBytes:CHUNK,format:m.format,coordinateFrame:m.coordinateFrame,pointCount:m.pointCount,sha256:m.sha256,sourceSha256:m.sourceSha256,transformSha256:m.transformSha256}};
 }
 async function manifest(input={}){
  if(input.variant!=='hybrid-preview')return base.manifest(input);
  const p=join(previewDir,'wireframe-preview.json'),s=await stat(p);if(!s.isFile()||s.size>100000)throw Error('Compact wireframe unavailable');const wire=JSON.parse(await readFile(p,'utf8'));
  if(wire.schema!==1||wire.format!=='hybrid-preview'||wire.architecture?.coordinateFrame!=='station-display'||!Array.isArray(wire.architecture.segments))throw Error('Invalid measured wireframe');
  let preview=null;try{preview=(await descriptor()).asset}catch{}return{...wire,preview};
 }
 async function chunk(i){
  if(i.key!==PREVIEW)return base.chunk(i);
  const {path,asset}=await descriptor();if(i.version!==asset.version||!Number.isSafeInteger(i.offset)||i.offset<0||i.offset>=asset.size||i.offset%CHUNK)throw Error('Preview range denied');
  const h=await open(path,'r');try{const before=await h.stat();if(before.size+'-'+before.mtimeMs!==asset.version)throw Error('Preview changed');const bytes=Buffer.alloc(Math.min(CHUNK,asset.size-i.offset));const r=await h.read(bytes,0,bytes.length,i.offset),after=await h.stat();if(r.bytesRead!==bytes.length||after.size+'-'+after.mtimeMs!==asset.version)throw Error('Preview changed');return {key:PREVIEW,version:asset.version,offset:i.offset,bytes,sha256:createHash('sha256').update(bytes).digest('hex')}}finally{await h.close()}
 }
 return {manifest,chunk};
}

