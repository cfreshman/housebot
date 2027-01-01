import assert from 'node:assert/strict';
import {createHash,createECDH} from 'node:crypto';
import {mkdtemp,writeFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createPairAuthority} from '../modules/owner/housebot-app/housebot-pairing.mjs';
import {registeredCameraSnapshot} from '../modules/guest/spectate/guest-full-stage/registered-camera-snapshot.mjs';
import {createRegisteredCameraCatalog} from '../modules/guest/owner-release/server/registered-camera-catalog.mjs';
const temp=await mkdtemp(join(tmpdir(),'catalog-fixture-')),now=Date.now();let owner='fixture-owner',time=now;
try {
 const pair=createPairAuthority({file:join(temp,'pair.json'),origin:'https://fixture.invalid',owner:()=>owner,now:()=>time});
 async function add(action){const qr=await pair.issue(action,'fixture-generated-password'),grant=new URL(qr.url).hash.slice(6),ecdh=createECDH('prime256v1');ecdh.generateKeys();const pk=ecdh.getPublicKey().toString('base64url');return (await pair.admit({type:'pair',scope:'housebot-sensor',grant,pk},pk)).viewerId}
 const first=await add('create'),second=await add('unlock');
 const id=(viewer,key)=>'browser-'+createHash('sha256').update(viewer+'\0'+key).digest('hex').slice(0,24),key='camera-fixture',a=id(first,key),c=id(second,key),unknown=id('not-enrolled',key),hidden=id(first,'camera-hidden');
 const row=(resource,k=key,status='live',age=100,kind='camera')=>({id:resource,key:k,kind,status,lastReceivedAt:new Date(now-age).toISOString()});
 await writeFile(join(temp,'browser-sensors.json'),JSON.stringify({sources:[row(a,key,'stale',60000),row(c),row(unknown),row(hidden,'camera-hidden'),row(id(first,'camera-not-camera'),'camera-not-camera','live',100,'display')]}));
 await writeFile(join(temp,'sensor-display-profiles.json'),JSON.stringify({schema:1,cameras:{[a]:{label:'Fixture first'},[c]:{label:'Fixture second'},[hidden]:{hidden:true}}}));
 const snapshot=await registeredCameraSnapshot({state:temp,listSensorViewers:pair.listSensorViewers,clock:()=>time});
 assert.deepEqual(snapshot.map(r=>[r.resource,r.status]),[[a,'stale'],[c,'live']]);
 const native={op:'camera.live.read',resource:'native-fixture',label:'Native'},room={op:'map.live.read',resource:'home-room',label:'Room'};
 const catalog=createRegisteredCameraCatalog([native,room,{op:'camera.live.read',resource:unknown,label:'Old unknown'}],{clock:()=>time});
 assert.deepEqual(catalog.capabilities(owner),[native,room]);catalog.replace(owner,snapshot);
 assert(catalog.has(owner,'camera.live.read',c));assert(!catalog.has('other-owner','camera.live.read',c));
 assert.deepEqual(catalog.capabilities('other-owner'),[native,room]);
 assert.throws(()=>catalog.replace(owner,[snapshot[0],snapshot[0]]));assert(catalog.has(owner,'camera.live.read',c));
 assert.throws(()=>catalog.replace(owner,[{...snapshot[0],extra:true}]));assert.throws(()=>catalog.replace(owner,[{...snapshot[0],observedAt:time+1001}]));
 time+=6000;assert.equal(catalog.status(owner).find(r=>r.resource===c).status,'stale');
 catalog.replace(owner,[snapshot[0]]);assert(!catalog.has(owner,'camera.live.read',c));assert(catalog.has(owner,'camera.live.read',native.resource));
 owner='other-owner';assert.deepEqual(await pair.listSensorViewers(),[]);
 console.log(JSON.stringify({generated:true,pairedInventory:true,ownerIsolation:true,staleRetention:true,malformedRejected:true,staticCapabilitiesRetained:true,actualMedia:false}));
} finally {await rm(temp,{recursive:true,force:true})}
