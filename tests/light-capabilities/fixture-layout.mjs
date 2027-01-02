import {mkdtemp,copyFile,readFile,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';import {join} from 'node:path';import {pathToFileURL} from 'node:url';
const root=await mkdtemp(join(tmpdir(),'housebot-light-fixture-'));
for(const n of ['light-controller.mjs','light-operations.mjs','light-service.mjs','receiver-light-operations.mjs','sensor-light-exchange.mjs','tapo-client.mjs'])await copyFile(new URL('../../modules/control/'+n,import.meta.url),join(root,n));
await copyFile(new URL('../../packages/control/action-result.mjs',import.meta.url),join(root,'action-result.mjs'));
// Extract exactly the already-served browser-side helper definitions; the
// tests execute their actual code, rather than another copy of the algorithm.
const sensor=await readFile(new URL('../../modules/client-home/sensor/sensors.mjs',import.meta.url),'utf8');const start=sensor.indexOf('function hasControllableTorch('),end=sensor.indexOf('function createTorchExchangeClient(',start);if(start<0||end<=start)throw Error('Torch capability unavailable');let browser=sensor.slice(start,end);for(const name of ['hasControllableTorch','torchDescriptor','createTorchAdapter'])browser=browser.replace('function '+name+'(','export function '+name+'(');await writeFile(join(root,'browser-torch.mjs'),browser);
export const fixture=name=>pathToFileURL(join(root,name)).href;
