import {createHash} from 'node:crypto';import{readFile,stat}from'node:fs/promises';import{join}from'node:path'
const sha=b=>createHash('sha256').update(b).digest('hex'),keyPattern=/^(coarse|medium|full)\.(splat|mesh|orientation)$/,digestPattern=/^[a-f0-9]{64}$/
export function createEncodedRoomReader(base,{directory,sourceForKey}){
 return async function chunk(i){
  if(i.encoding!=='adaptive-gzip-v1')return base.chunk(i)
  if(!keyPattern.test(i.key)||!Number.isSafeInteger(i.offset)||i.offset<0||i.offset%1400000)throw Error('Invalid encoded room range')
  const source=sourceForKey(i.key);if(!source)return base.chunk(i)
  const fs=await stat(source);if(i.version!==fs.size+'-'+fs.mtimeMs||i.offset>=fs.size)throw Error('Room source changed')
  try{
   const m=JSON.parse(await readFile(join(directory,i.key+'.json'),'utf8'));const r=m.rows?.[i.offset/1400000],rawLength=Math.min(1400000,fs.size-i.offset)
   if(m.schema!==1||m.key!==i.key||m.version!==i.version||m.size!==fs.size||m.chunkBytes!==1400000||r?.offset!==i.offset||r.rawLength!==rawLength||!['gzip','shuffle4-gzip'].includes(r.encoding)||!digestPattern.test(r.encodedSha256)||!digestPattern.test(r.sha256)||!Number.isSafeInteger(r.encodedLength)||r.encodedLength<=0||r.encodedLength>=rawLength)return base.chunk(i)
   const bytes=await readFile(join(directory,r.encodedSha256+'.bin'));if(bytes.length!==r.encodedLength||sha(bytes)!==r.encodedSha256)throw Error('Encoded file changed')
   const after=await stat(source);if(i.version!==after.size+'-'+after.mtimeMs)throw Error('Room source changed')
   return {key:i.key,offset:i.offset,version:i.version,encoding:r.encoding,encodedSha256:r.encodedSha256,sha256:r.sha256,rawLength,bytes}
  }catch{return base.chunk(i)}
 }
}
