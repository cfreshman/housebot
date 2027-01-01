// Reviewed 258 -> 259 status text encoding only; no behavior change.
import {createHash} from 'node:crypto';
const sha=s=>createHash('sha256').update(s).digest('hex');
const one=(s,a,b)=>{if(s.split(a).length!==2)throw Error('Review status '+a);return s.replace(a,b)};
export function correctGuestStatusText(s){if(sha(s)!=='1ff13e5e38427cbdbe1332608a407f2bff3a52f4a55ed3e5525dd7da62180f5a')throw Error('Review exact 257 guest-media source');
 const spans=[['Room wireframe ready \u00c2\u00b7 loading points','Room wireframe ready \u00b7 loading points'],['Room ready \u00c2\u00b7 refining detail','Room ready \u00b7 refining detail'],['Live sampled frame \u00c2\u00b7 ','Live sampled frame \u00b7 '],['Room ready \u00e2\u20ac\u201c retrying detail','Room ready \u2013 retrying detail'],['Room preview ready \u00e2\u20ac\u201c retrying detail','Room preview ready \u2013 retrying detail']];
 for(const [a,b]of spans)s=one(s,a,b);if(sha(s)!=='f1a9fec97c779cf3eaca9e4e58b5a1cff4914c6a7104d2edf8f7966a368a067c')throw Error('Unexpected text correction bytes');return s}
export function statusTextCacheImport(s){if(sha(s)!=='74bbf619ef67c328031e5f1af5cbce9d6baafdd76148248f14bcc33db3a894ec')throw Error('Review exact 258 shared source');s=one(s,'guest-media.mjs?v=roomfit257','guest-media.mjs?v=roomfit259-text');if(sha(s)!=='61521c5d21adb8a74fa94a6373a332374a2e79f5e8b61f8985e5eb5b5ae8e0b9')throw Error('Unexpected import bytes');return s}
