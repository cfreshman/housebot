import {readFileSync} from 'node:fs';
import {Script} from 'node:vm';
import {randomInt} from 'node:crypto';
import {openGallery,validSeed} from './core.mjs';

// Publish a real Turtle-authored Canvas program without launching another model.
const [file,title,seedArg]=process.argv.slice(2);
if(!file||!title?.trim())throw Error('Usage: node Kiosk-2/publish.mjs SOURCE.js "Artwork name" [seed]');
const seed=seedArg===undefined?randomInt(0,0x100000000):Number(seedArg);
if(!validSeed(seed))throw Error('Invalid seed.');
const source=readFileSync(file,'utf8').trim()+'\n';
new Script(source,{filename:'generated-canvas.js'});
if(!/\b(?:function\s+draw\s*\(|(?:const|let|var)\s+draw\b)/.test(source))throw Error('Canvas program must define draw(ctx,W,H,random).');
const gallery=await openGallery();
const item=await gallery.storeSource(source,{title,model:'Muse Glimmer 1.5 30B',defaultSeed:seed,generatedAt:new Date().toISOString()});
console.log(JSON.stringify(item));
