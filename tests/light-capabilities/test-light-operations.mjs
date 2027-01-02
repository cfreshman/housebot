import {fixture} from './fixture-layout.mjs';
import assert from 'node:assert/strict';import {fileURLToPath} from 'node:url';
import {spawn} from 'node:child_process';
const {createLightController}=await import(fixture('light-controller.mjs'));

const {createTapoClient}=await import(fixture('tapo-client.mjs'));

const {createLightOperations}=await import(fixture('light-operations.mjs'));

const controller=createLightController(),ops=createLightOperations(controller);
const client=createTapoClient({python:process.execPath,worker:fileURLToPath(new URL('./fixture-tapo-worker.mjs',import.meta.url)),launch:(exe,args,opts)=>spawn(exe,[args.at(-1)],opts)});
try{
 await client.register(controller);
 const list=await ops({op:'lights.list'});assert.equal(list.devices.length,2);assert(list.devices.every(e=>e.state.power===false));
 const r=await ops({op:'lights.set',input:{id:'fixture:bulb',state:{power:true,brightness:85,color:{hue:45,saturation:80}}}});
 assert.equal(r.receipt.phase,'completed');assert.equal(r.receipt.physicalEffect.state,'unknown');assert.equal(r.endpoint.state.brightness,85);
 const p=await ops({op:'lights.set',input:{id:'fixture:plug',state:{power:true}}});assert.equal(p.receipt.phase,'completed');
 assert.equal((await ops({op:'lights.get',input:{id:'fixture:bulb'}})).state.power,true);
 assert.throws(()=>controller.set('fixture:plug',{brightness:10}),/Unsupported/);
 console.log('PASS generic owner operation -> controller -> local provider process -> paired response -> controller readback; distinct bulb and switch');
}finally{client.close()}
