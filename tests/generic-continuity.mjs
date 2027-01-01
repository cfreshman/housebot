import assert from 'node:assert/strict';
import {continuityPatchPairs} from '../tools/continuity-followup.mjs';
for(const uri of ['wss://relay.example.invalid','wss://another.example.invalid:8443/live']){
 const declaration=`const NATIVE_SFU='${uri}';`;
 const pairs=continuityPatchPairs(declaration,'room');
 assert.equal(pairs.flat().filter(s=>s.includes(declaration)).length,2);
 assert(!pairs.flat().some(s=>s.includes('__HOUSEBOT_CONTINUITY_NATIVE_SFU__')));
}
assert.throws(()=>continuityPatchPairs('','room'),/existing native SFU binding/);
console.log('Neutral existing SFU preimage preserved in both exact patch sides');
