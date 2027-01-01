import {createDuckingLease} from '../../messages/housebot-duck.mjs';
export function createIntercomDucking({path,ownerActive=()=>true,clock=Date.now,freshMs=4500,pendingMaxMs=15000,makeLease=createDuckingLease}){
 let closed=false,accepted=new Map(),pending=new Map(),requested=new Map();
 const fresh=at=>clock()-at>=0&&clock()-at<freshMs;
 const validCall=r=>r?.state==='accepted'&&typeof r.id==='string'&&r.id.length>0&&typeof r.sessionId==='string'&&r.sessionId.length>0&&Number.isSafeInteger(r.epoch);
 const active=()=>!closed&&ownerActive()&&([...accepted.values()].some(fresh)||[...pending].some(([id,until])=>clock()<until&&fresh(requested.get(id))));
 const lease=makeLease({path,clock,active});const sync=()=>lease.update({active:active(),phase:'listening'});
 function observe(rows){if(closed||!Array.isArray(rows))return;accepted=new Map(rows.filter(validCall).map(r=>[r.id,clock()]));requested=new Map(rows.filter(r=>r?.state==='requested'&&typeof r.id==='string').map(r=>[r.id,clock()]));for(const id of pending.keys())if(!requested.has(id))pending.delete(id);sync()}
 function decision(row){if(closed)return;if(validCall(row)){accepted.set(row.id,clock());requested.delete(row.id);pending.delete(row.id);sync()}else if(['ended','declined','rejected','revoked','cancelled','expired'].includes(row?.state)){if(typeof row.id==='string'){accepted.delete(row.id);requested.delete(row.id);pending.delete(row.id)}sync()}}
 function beginPending(id){if(closed||typeof id!=='string'||!fresh(requested.get(id)))return false;pending.set(id,clock()+pendingMaxMs);sync();return true}
 function endPending(id){pending.delete(id);sync()}
 // Native timer owns the playback-ready attack, after synthesis. This scope starts
 // at the delivered-phrase receipt so the user's response is never un-ducked.
 function wrapSpeak(speak){return async args=>closed||!ownerActive()||!args.active()?{state:'cancelled'}:speak(args)}
 return {observe,decision,beginPending,endPending,wrapSpeak,active,close(){closed=true;lease.close()}}
}

