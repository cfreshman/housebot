import {createDuckingLease,readDuckingLease} from '../../messages/housebot-duck.mjs';
const wait=ms=>new Promise(r=>setTimeout(r,ms));
export function eitherProgramDuck(jarvisPath,intercomPath,now=Date.now()){return !!(jarvisPath&&readDuckingLease(jarvisPath,now)||intercomPath&&readDuckingLease(intercomPath,now))}
export function createIntercomDucking({path,ownerActive=()=>true,clock=Date.now,pause=wait,preRollMs=650,freshMs=4500,makeLease=createDuckingLease}){
 let closed=false,announcing=0,accepted=new Map();
 const active=()=>!closed&&ownerActive()&&(announcing>0||[...accepted.values()].some(at=>clock()-at>=0&&clock()-at<freshMs));
 const lease=makeLease({path,clock,active});
 const sync=()=>lease.update({active:active(),phase:announcing>0?'speaking':'listening'});
 const validCall=r=>r?.state==='accepted'&&typeof r.id==='string'&&r.id.length>0&&typeof r.sessionId==='string'&&r.sessionId.length>0&&Number.isSafeInteger(r.epoch);
 function observe(rows){if(closed||!Array.isArray(rows))return;accepted=new Map(rows.filter(validCall).map(r=>[r.id,clock()]));sync()}
 function decision(row){if(closed)return;if(validCall(row)){accepted.set(row.id,clock());sync()}else if(['ended','declined','rejected','revoked','cancelled','expired'].includes(row?.state)){if(typeof row.id==='string')accepted.delete(row.id);sync()}}
 function wrapSpeak(speak){return async args=>{if(closed||!ownerActive()||!args.active())return {state:'cancelled'};announcing++;sync();try{await pause(preRollMs);if(closed||!ownerActive()||!args.active())return {state:'cancelled'};return await speak(args)}finally{announcing--;sync()}}}
 return {observe,decision,wrapSpeak,active,close(){closed=true;lease.close()}}
}


