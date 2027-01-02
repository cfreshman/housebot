import assert from 'node:assert/strict';import {readFileSync} from 'node:fs';
const rows=JSON.parse(readFileSync(new URL('../tools/ui-releases/owner-final-ui/hub-ui.json',import.meta.url)));
assert.equal(Object.keys(rows).length,6);const text=n=>rows['site/public/housebot/'+n].patches.map(x=>x[2]).join('');
const callSource=readFileSync(new URL('../modules/client-home/integration/calls-view.mjs',import.meta.url),'utf8');assert.match(callSource,/audio\.controls=false;audio\.hidden=true/);assert.match(text('calls-view.css'),/calc\(100% - var\(--range-thumb\)\)/);assert.match(text('calls-view.css'),/#shell\.hb-home #nowSeek/);
const guest=readFileSync(new URL('../modules/client-home/integration/guest-owner-settings.mjs',import.meta.url),'utf8');assert.match(guest,/accessExpiryBasis:'redemption'/);assert.match(guest,/aria-busy/);assert.doesNotMatch(guest,/Last confirmed invitations/);for(const n of ['guest-owner-settings.mjs','root-guest-owner-settings.mjs'])assert.doesNotMatch(text(n),/Last confirmed invitations/);
assert.doesNotMatch(text('style.css'),/100lvh|hb-settings-keyboard|height:100dvh/);assert.doesNotMatch(text('owner-video-startup-276.js'),/focusin|focusout|settingsKeyboard/);
console.log('PASS final composed owner leaf source scope, no rejected layout or cached status line, one player and shared seek, independent expiry');
