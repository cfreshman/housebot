import assert from 'node:assert/strict';import {createLightControllerChannel} from '../../modules/owner/housebot-app/light-controller-channel.mjs';
let opened=0,closed=0,calls=0;
const c=createLightControllerChannel(async(fn,opts)=>{assert.equal(opts.owner,true);opened++;try{return await fn(async(op,input)=>{assert.equal(op,'housebot_light_sensor_exchange');calls++;return input})}finally{closed++}});
assert.deepEqual(await Promise.all([c.request({x:1}),c.request({x:2}),c.request({x:3})]),[{x:1},{x:2},{x:3}]);assert.equal(opened,1);assert.equal(calls,3);c.close();await new Promise(r=>setImmediate(r));assert.equal(closed,1);await assert.rejects(c.request({}),/closed/);console.log('persistent controller channel fixture passed');
