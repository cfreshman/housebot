import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync,mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {guestSharePreview,shareImage,previewName,previewAsset,previewDigest} from '../tools/guest-share-preview.mjs';
const root=fileURLToPath(new URL('../',import.meta.url)),sha=b=>createHash('sha256').update(b).digest('hex');
test('existing metadata: exact replacement, both independent origins, no unrelated changes',()=>{
 const old='https://old.example.invalid/housebot/guest-share.png?v=old';
 const before=`<html><head><title>housebot guest</title><meta property="og:title" content="A guest title"><meta property="og:image" content="${old}"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:image:alt" content="Housebot cottage illustration"><meta name="twitter:card" content="summary_large_image"><meta name="twitter:image" content="${old}"><link rel="stylesheet" href="guest.css"></head><body></body></html>`;
 for(const origin of ['https://home.example.invalid','https://other.example.invalid']){
  const url=shareImage(origin),after=guestSharePreview(before,origin);assert.equal(after.split(url).length,3);
  assert.equal(after.replaceAll(url,old).replace('Housebot logo and wordmark','Housebot cottage illustration'),before);assert.equal(guestSharePreview(after,origin),after);
 }
 assert.throws(()=>shareImage('http://example.invalid'));assert.throws(()=>shareImage('https://example.invalid/path'));assert.throws(()=>guestSharePreview(before.replace('</head>','<meta property="og:image" content="duplicate"></head>'),'https://example.invalid'));
});
test('neutral portable default remains 16 assets; explicit operator emits only metadata and the public image',()=>{
 const temp=mkdtempSync(join(tmpdir(),'housebot-share-preview-'));try{
  const portable=join(temp,'portable'),overlay=join(temp,'preview'),origin='https://home.example.invalid';
  const run=args=>{const q=spawnSync(process.execPath,args,{cwd:root,encoding:'utf8',windowsHide:true});assert.equal(q.status,0,q.stderr);return q.stdout};
  run(['tools/guest-ui.mjs','--portable',portable,'2027.01.01.1']);
  const manifest=JSON.parse(readFileSync(join(portable,'guest-static.json')));assert.equal(manifest.receipts.length,16);
  const input=join(portable,'housebot/guest/index.html'),before=readFileSync(input);assert.doesNotMatch(before.toString(),/og:image|twitter:image/);
  run(['tools/guest-share-preview.mjs',input,overlay,origin]);const after=readFileSync(join(overlay,'index.html'),'utf8');assert.equal(after.split(shareImage(origin)).length,3);
  assert.equal(after.replace(/<meta (?:property|name)="(?:og:[^"]+|twitter:[^"]+)" content="[^"]*">/g,''),before.toString());
  assert.deepEqual(readFileSync(input),before);assert.deepEqual(readFileSync(join(overlay,'housebot',previewName)),previewAsset);
  const receipt=JSON.parse(readFileSync(join(overlay,'share-preview.json')));assert.deepEqual([receipt.width,receipt.height,receipt.sha256],[1200,630,previewDigest]);assert.equal(receipt.html.before,sha(before));assert.equal(receipt.html.after,sha(after));
 }finally{rmSync(temp,{recursive:true,force:true})}
});
