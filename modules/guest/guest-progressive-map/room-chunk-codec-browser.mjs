const hex=b=>Array.from(new Uint8Array(b),x=>x.toString(16).padStart(2,'0')).join('')
const digest=async b=>hex(await crypto.subtle.digest('SHA-256',b))
export async function decodeRoomChunk(receipt,asset,offset){
 const expected=Math.min(asset.chunkBytes,asset.size-offset)
 if(!Number.isSafeInteger(expected)||expected<1||receipt.key!==asset.key||receipt.offset!==offset||receipt.version!==asset.version)throw Error('Room range mismatch')
 const bytes=receipt.bytes;if(!(bytes instanceof Uint8Array))throw Error('Room bytes missing')
 const codec=receipt.encoding??'identity'
 if(codec==='identity'){if(bytes.length!==expected||await digest(bytes)!==receipt.sha256)throw Error('Room raw integrity');return {...receipt,bytes}}
 if(!['gzip','shuffle4-gzip'].includes(codec)||receipt.rawLength!==expected||bytes.length>=expected||await digest(bytes)!==receipt.encodedSha256)throw Error('Room compressed integrity')
 if(typeof DecompressionStream!=='function')throw Error('Room decompression unavailable')
 const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip')),reader=stream.getReader(),decoded=new Uint8Array(expected);let size=0
 try{while(true){const{done,value}=await reader.read();if(done)break;if(size+value.length>expected)throw Error('Room decompression exceeds manifest');decoded.set(value,size);size+=value.length}}finally{try{await reader.cancel()}catch{}reader.releaseLock()}
 if(size!==expected)throw Error('Room decompressed size mismatch')
 let raw=decoded
 if(codec==='shuffle4-gzip'){const column=Math.floor(expected/4),n=column*4;raw=new Uint8Array(expected);for(let j=0;j<4;j++)for(let i=0;i<column;i++)raw[4*i+j]=decoded[j*column+i];raw.set(decoded.subarray(n),n)}
 if(await digest(raw)!==receipt.sha256)throw Error('Room decompressed hash mismatch')
 return {...receipt,encoding:'identity',bytes:raw}
}
