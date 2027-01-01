const PAIRING_SALT_NAMESPACE='th.freshman.dev/device/'
const encoder=new TextEncoder(),decoder=new TextDecoder('utf-8',{fatal:true});
const subtle=globalThis.crypto.subtle;
const ec={name:'ECDH',namedCurve:'P-256'};
const text=v=>encoder.encode(v);
export function encode(bytes){
  let s='';for(const n of new Uint8Array(bytes))s+=String.fromCharCode(n);
  return btoa(s).replaceAll('+','-').replaceAll('/','_').replace(/=+$/,'');
}
export function decode(v){
  if(typeof v!=='string'||!/^[\w-]+$/.test(v))throw Error('Invalid binary value.');
  const raw=atob(v.replaceAll('-','+').replaceAll('_','/'));
  return Uint8Array.from(raw,c=>c.charCodeAt(0));
}
export const random=n=>encode(crypto.getRandomValues(new Uint8Array(n)));
export async function hash(s){return encode(await subtle.digest('SHA-256',text(s)))}
export async function identity(backup=false){
  const pair=await subtle.generateKey(ec,backup,['deriveBits']);
  return {pk:encode(await subtle.exportKey('raw',pair.publicKey)),privateKey:pair.privateKey,token:random(32)};
}
export async function publicKey(pk){return subtle.importKey('raw',decode(pk),ec,false,[])}
export async function agreement(self,peer){
  const pub=await publicKey(peer);
  return subtle.deriveBits({name:'ECDH',public:pub},self.privateKey,256);
}
export async function channel(self,peer,side,device){
  return derive(await agreement(self,peer),side,device)
}
async function derive(seed,side,device){
  const master=await subtle.importKey('raw',seed,'HKDF',false,['deriveKey']);
  new Uint8Array(seed).fill(0);
  const keys={};
  for(const name of ['pc','phone']){
    keys[name]=await subtle.deriveKey({name:'HKDF',hash:'SHA-256',salt:text(PAIRING_SALT_NAMESPACE+device),
      info:text('turtle-hares/v1/'+name)},master,{name:'AES-GCM',length:256},false,['encrypt','decrypt']);
  }
  const options=(from,id,iv)=>({name:'AES-GCM',iv:decode(iv),additionalData:text(['th1',device,from,id].join('|')),tagLength:128});
  return {
    async photoSeal(plain,id,kind='photo'){
      if(plain.byteLength>(kind==='dictation'?57800000:kind==='picture'?5000000:kind==='voice'||kind==='album'||kind==='note'?19200000:3100000))throw Error('Photo is too large.');
      const iv=crypto.getRandomValues(new Uint8Array(12));
      const body=new Uint8Array(await subtle.encrypt(options(side,kind+':'+id,encode(iv)),keys[side],plain));
      const box=new Uint8Array(12+body.byteLength);box.set(iv);box.set(body,12);return box;
    },
    async photoOpen(box,id,from='phone',kind='photo'){
      const bytes=new Uint8Array(box);
      if(bytes.length<32||bytes.length>(kind==='dictation'?57800028:kind==='picture'?5000028:kind==='voice'||kind==='album'||kind==='note'?19200028:3100028))throw Error('Invalid photo size.');
      const result=new Uint8Array(await subtle.decrypt(options(from,kind+':'+id,encode(bytes.subarray(0,12))),keys[from],bytes.subarray(12)));
      if(kind==='photo'&&(result[0]!==255||result[1]!==216||result[2]!==255||result.at(-2)!==255||result.at(-1)!==217))throw Error('Unsupported photo.');
      return result;
    }
  };
}
