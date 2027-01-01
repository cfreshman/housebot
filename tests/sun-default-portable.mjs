// Neutral fresh guest build; deployment metadata is operator-owned and unchanged.
import assert from 'node:assert/strict';
import {mkdtemp,readFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';
import {sunDefaultGuestTheme} from '../tools/sun-default-followup.mjs';
const stage=await mkdtemp(join(tmpdir(),'housebot-sun-portable-'));
try{
 const out=join(stage,'public'),builder=fileURLToPath(new URL('../tools/guest-ui.mjs',import.meta.url));
 const build=spawnSync(process.execPath,[builder,'--portable',out,'2027.01.01.271'],{encoding:'utf8',windowsHide:true});
 assert.equal(build.status,0,build.stderr);
 const raw=await readFile(join(out,'housebot','guest','index.html'),'utf8');
 // Emulate the independently configured social preview of an existing home.
 // Its share origin is neither supplied by nor changed by the Sun renderer.
 for(const origin of ['https://example.invalid','https://another.example.invalid']){
  const url=new URL('/housebot/guest-share.png?v=fixture',origin).href;
  const og='<meta property="og:image" content="'+url+'">';
  const tw='<meta name="twitter:image" content="'+url+'">';
  const before=raw.replace(/<meta name="theme-color" content="[^"]+">/,'<meta name="theme-color" content="#130D21">').replace('</head>',og+tw+'</head>');
  const actual=sunDefaultGuestTheme(before);
  assert(actual.includes(og)&&actual.includes(tw));
  assert(actual.includes('<meta name="theme-color" content="#000000">'));
  assert(actual.includes('/housebot/housebot-sun-271.css')&&actual.includes('/housebot/housebot-sun-271.js'));
  assert.equal(actual.split(url).length-1,2);
 }
 console.log('PASS portable guest Sun theme preserves both unrelated configured share origins');
}finally{await rm(stage,{recursive:true,force:true})}
