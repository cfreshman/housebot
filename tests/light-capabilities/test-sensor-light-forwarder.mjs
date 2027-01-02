import {fixture} from './fixture-layout.mjs';
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {createSensorLightForwarder} from '../../modules/owner/housebot-app/sensor-light-forwarder.mjs'
const {createLightService}=await import(fixture('light-service.mjs'));
const digest=(v,k)=>createHash('sha256').update(v+'\0'+k).digest('hex').slice(0,24),source=(v,k)=>'browser-'+digest(v,k),host=v=>'sensor-'+digest(v,'device');
const viewer='paired-fixture',key='camera-one',sourceId=source(viewer,key),deviceId=host(viewer),other=source('other',key);let active=true,scope='housebot-sensor',owner='owner-fixture',forwarded=0;
const service=createLightService();const readJson=async p=>p.endsWith('browser-sensors.json')?{sources:[{kind:'camera',id:sourceId,key},{kind:'camera',id:other,key}]}:{cameras:{[sourceId]:{hostId:deviceId}},hosts:{[deviceId]:{label:'Fixture phone'}}};
const route=createSensorLightForwarder({authority:{lookup:async()=>({owner:'owner-fixture',scope})},owner:()=>owner,state:'fixture',sourceId:source,hostId:host,readJson,forward:async({sensor,...input})=>{forwarded++;return service.request('lights.sensor.exchange',input,{active:()=>true,sensor})}});
const ctx={viewerId:viewer,active:()=>active},req={op:'lights.sensor.exchange',input:{sourceId,epoch:'capture-A',available:true,power:false}};
assert.deepEqual(await route(req,ctx),{accepted:true,command:null});const result=await service.request('lights.list',{}, {active:()=>true});assert.equal(result.devices[0].label,'Fixture phone torch');assert.equal(result.devices[0].id,deviceId+'/light-torch');
await assert.rejects(route({...req,input:{...req.input,sourceId:other}},ctx),/not registered/);scope='housebot-app';await assert.rejects(route(req,ctx),/Paired sensor required/);scope='housebot-sensor';owner='another';await assert.rejects(route(req,ctx),/Paired sensor required/);owner='owner-fixture';active=false;await assert.rejects(route(req,ctx),/Paired sensor required/);assert.equal(forwarded,1);service.close();console.log('paired sensor route and central registry passed');
