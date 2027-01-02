import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {packMeeting} from '../packages/media/intercom/group-meeting-view.mjs';
const rect=(b)=>({left:b.x,right:b.x+b.w,top:b.y,bottom:b.y+b.h});
for(const [width,height] of [[375,670],[302,510],[1920,1080]]){
 for(const ratios of [[16/9],[16/9,9/16],[16/9,9/16,4/3],[16/9,16/9,9/16,4/3]]){
  const center=packMeeting(ratios,width,height),top=packMeeting(ratios,width,height,8,null,ratios.map(()=>1),'top');
  assert.deepEqual(top.rows,center.rows);assert.equal(top.area,center.area);
  assert(Math.abs(Math.min(...top.boxes.map(b=>b.y)))<1e-8);
  for(const [i,b] of top.boxes.entries()){
   assert(Math.abs(b.w/b.h-ratios[i])<1e-8);
   assert(b.x>=-1e-8&&b.y>=-1e-8&&b.x+b.w<=width+1e-8&&b.y+b.h<=height+1e-8);
   assert.equal(Math.round(b.w*1e5),Math.round(center.boxes[i].w*1e5));
   for(const prior of top.boxes.slice(0,i)){const a=rect(prior),c=rect(b);assert(a.right<=c.left+1e-8||a.left>=c.right-1e-8||a.bottom<=c.top+1e-8||a.top>=c.bottom-1e-8);}
  }
 }
}
const patch=JSON.parse(readFileSync(new URL('../tools/ui-releases/guest-call-dock/guest-ui.json',import.meta.url)));
assert.equal(Object.keys(patch).length,7);
const source=readFileSync(new URL('../packages/media/intercom/group-meeting-view.mjs',import.meta.url));
assert.equal(createHash('sha256').update(source).digest('hex'),patch['public/housebot/guest/group-meeting-view.mjs'].after);
const text=k=>patch[k].patches.map(p=>p[2]).join(' ');
for(const k of ['public/housebot/guest/guest.mjs','public/housebot/guest/new-host-guest.mjs']){
 const s=text(k);assert(s.includes('mountCallDock'));assert(s.includes('removeCallDock'));assert(s.includes('nav.prepend(b)'));assert(s.includes('!inlineRoot&&'));
}
const consolePatch=text('intercom-static/intercom-guest-console.candidate.mjs');
assert(consolePatch.includes('mute.before(flip)'));assert(consolePatch.includes('heading:false'));
console.log('PASS shared Kiosk/Guest native-aspect fair packing, unchanged sizes, top gravity, bounds, exact source/replay and single-dock presentation scope');

const final=JSON.parse(readFileSync(new URL('../tools/ui-releases/guest-self-preview/guest-ui.json',import.meta.url)));
assert.equal(Object.keys(final).length,3);
for(const [k,row] of Object.entries(final))assert.equal(row.before,patch[k].after);
const css=final['public/housebot/guest/guest.css'].patches.map(p=>p[2]).join(' ');
assert(css.includes('aspect-ratio:auto!important'));assert(css.includes('background:transparent!important'));assert(css.includes('position:static!important'));assert(css.includes('height:auto!important'));
assert.equal(final['public/housebot/guest/guest.css'].after,'c738669ac8b3fbeaeef04ebe311ce24e08b8bb490da5813718ea907a5e145761');
console.log('PASS final floating self-preview intrinsic-height CSS, no backing, and three exact following-release hash links');

const cover=JSON.parse(readFileSync(new URL('../tools/ui-releases/guest-self-preview-cover/guest-ui.json',import.meta.url)));
assert.equal(Object.keys(cover).length,3);
for(const [k,row] of Object.entries(cover))assert.equal(row.before,final[k].after);
const coverCss=cover['public/housebot/guest/guest.css'].patches.map(p=>p[2]).join(' ');
assert(coverCss.includes('position:absolute!important;inset:0!important'));
assert(coverCss.includes('height:100%!important'));assert(coverCss.endsWith('object-fit:cover'));
assert.equal(cover['public/housebot/guest/guest.css'].after,'1b144f966d87405c74784fd0a9ebc225608a7667e858808faf0d75edf02e2901');
console.log('PASS final full-bleed self-preview frame and cover rule, three exact latest postimages');
