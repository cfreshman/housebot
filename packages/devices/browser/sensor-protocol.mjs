// Browser/Node protocol: hub sees only correlation UUID and encrypted bytes.
const utf=new TextEncoder(),text=new TextDecoder('utf-8',{fatal:true});
export const MAX_MEDIA_BYTES=1_000_000,MAX_HEADER_BYTES=16_384,MAX_WIRE_BYTES=MAX_MEDIA_BYTES+MAX_HEADER_BYTES+128;
export const UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
export function prefix(id,bytes){if(!UUID.test(id))throw Error('Invalid correlation');const raw=new Uint8Array(bytes),out=new Uint8Array(36+raw.length);out.set(utf.encode(id));out.set(raw,36);return out}
export function unprefix(value){const raw=new Uint8Array(value);if(raw.length<36)throw Error('Invalid frame');const id=text.decode(raw.subarray(0,36));if(!UUID.test(id))throw Error('Invalid correlation');return {id,bytes:raw.subarray(36)}}
export function plain(meta,body=new Uint8Array()){const h=utf.encode(JSON.stringify(meta)),b=new Uint8Array(body);if(h.length<2||h.length>MAX_HEADER_BYTES||b.length>MAX_MEDIA_BYTES)throw Error('Frame size unsupported');const out=new Uint8Array(4+h.length+b.length);new DataView(out.buffer).setUint32(0,h.length);out.set(h,4);out.set(b,4+h.length);return out}
export function parse(value){const raw=new Uint8Array(value);if(raw.length<6||raw.length>MAX_MEDIA_BYTES+MAX_HEADER_BYTES+4)throw Error('Invalid plaintext');const n=new DataView(raw.buffer,raw.byteOffset,raw.byteLength).getUint32(0);if(n<2||n>MAX_HEADER_BYTES||4+n>raw.length||raw.length-4-n>MAX_MEDIA_BYTES)throw Error('Invalid frame header');const meta=JSON.parse(text.decode(raw.subarray(4,4+n)));if(!meta||typeof meta!=='object'||Array.isArray(meta))throw Error('Invalid metadata');return {meta,body:raw.subarray(4+n)}}
const aad=side=>'housebot-sensor-'+side+'-v1';
export async function sealFrame(keys,id,side,meta,body){return prefix(id,await keys.photoSeal(plain(meta,body),id,aad(side)))}
export async function openFrame(keys,value,side,from){const {id,bytes}=unprefix(value);if(bytes.length>MAX_WIRE_BYTES)throw Error('Frame too large');return {id,...parse(await keys.photoOpen(bytes,id,from,aad(side)))}}

