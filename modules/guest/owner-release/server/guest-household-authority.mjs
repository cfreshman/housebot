import {createHash,timingSafeEqual} from 'node:crypto';
const hex=/^[a-f0-9]{64}$/;
const digest=x=>createHash('sha256').update(x).digest('hex');
const ownerId=x=>typeof x==='string'&&x.length>0&&x.length<=128;
// Invoked only by the private reviewed transition operator after trusted receiver
// witness verification and exact current desktop/guest preimages; not a relay endpoint.
export function makeGuestHouseholdBinding({witness,desktopFingerprint,desktopHash,currentTransportOwner}){
 if(witness?.authority!=='receiver-verified-phone-replacement'||!ownerId(witness.previousOwner)||witness.previousOwner===currentTransportOwner||witness.currentOwner!==currentTransportOwner||witness.deskFingerprint!==desktopFingerprint||!hex.test(desktopFingerprint||'')||!hex.test(witness.transitionId||'')||!/^[\w-]{43}$/.test(desktopHash||''))throw Error('Verified same desktop household transition required');
 return {version:1,stableOwner:witness.previousOwner,deskFingerprint:desktopFingerprint,desktopAnchor:digest(desktopHash),transitionId:witness.transitionId};
}
// The transport phone code remains an exact current check; household identity is
// stable for the same protected desktop descriptor. No guest grant is rewritten.
export function guestHouseholdAuthority({transportOwner,desktopHash,binding=null}){
 if(binding&&(!ownerId(binding.stableOwner)||binding.version!==1||!hex.test(binding.deskFingerprint||'')||!hex.test(binding.transitionId||'')||binding.desktopAnchor!==digest(desktopHash)))throw Error('Household desktop binding unavailable');
 function owner(){const current=transportOwner();return ownerId(current)?binding?.stableOwner??current:null}
 function resolve(req,data){const current=transportOwner(),token=req.headers['x-th-key'];if(!ownerId(current)||data?.device!==current||typeof token!=='string'||!/^[\w-]{43}$/.test(token)||!/^[\w-]{43}$/.test(desktopHash))return null;const actual=createHash('sha256').update(token).digest('base64url');return timingSafeEqual(Buffer.from(actual),Buffer.from(desktopHash))&&transportOwner()===current?owner():null}
 return {owner,resolve};
}