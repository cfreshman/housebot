// Shared Room/Cameras read contract for the already paired owner app. No Guest grant.
const enc=new TextEncoder(),dec=new TextDecoder();
const unbase=(v,max=36_000_000)=>{if(typeof v!=='string'||v.length>max)throw Error('Invalid encrypted response');return Uint8Array.from(atob(v.replace(/-/g,'+').replace(/_/g,'/')),c=>c.charCodeAt(0))};
const base64url=b=>{let chars='';for(let i=0;i<b.length;i+=8192)chars+=String.fromCharCode(...b.subarray(i,i+8192));return btoa(chars).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'')};
export function createOwnerSharedReadClient({request,active=()=>true,cryptoImpl=globalThis.crypto}){
 if(typeof request!=='function'||!cryptoImpl?.subtle)throw Error('Existing encrypted owner client required');const subtle=cryptoImpl.subtle;
 return async function read(cap,action,streamId=null,extra={}){if(!active()||!cap?.op||!cap?.resource)throw Error('Owner unavailable');const base={op:cap.op,resource:cap.resource,action,...extra,...(streamId===null?{}:{streamId})};
  if(cap.op==='map.live.read'){const r=await request('owner.shared.read',base);if(!active())throw Error('Closed');if(action==='asset-chunk'&&r?.bytes instanceof Uint8Array)return {...r,bytes:base64url(r.bytes)};return r}
  const pair=await subtle.generateKey({name:'ECDH',namedCurve:'P-256'},false,['deriveBits']);const recipientKey=await subtle.exportKey('jwk',pair.publicKey);const {challengeId,envelope:e}=await request('owner.shared.read',{...base,recipientKey});if(!active()||typeof challengeId!=='string'||!e)throw Error('Closed');
  const pub=await subtle.importKey('jwk',e.publicKey,{name:'ECDH',namedCurve:'P-256'},false,[]),raw=await subtle.deriveBits({name:'ECDH',public:pub},pair.privateKey,256),hash=await subtle.digest('SHA-256',raw),key=await subtle.importKey('raw',hash,{name:'AES-GCM'},false,['decrypt']),iv=unbase(e.iv,100),cipher=unbase(e.ciphertext);if(iv.length!==12)throw Error('Invalid encrypted response');const plain=await subtle.decrypt({name:'AES-GCM',iv,additionalData:enc.encode(challengeId),tagLength:128},key,cipher);if(!active())throw Error('Closed');return JSON.parse(dec.decode(plain));
 }
}