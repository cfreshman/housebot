import {randomUUID} from 'node:crypto'
// Two very short low-amplitude alert tones, not music. Raise no microphone
// gate and discard no user audio; the cue is never synthesized into ASR input.
export function wakeChimeWav(notes=[{hz:2200,ms:48},{hz:2800,ms:55}],gap=18){
 const rate=16000,frames=Math.round(rate*(notes[0].ms+gap+notes[1].ms)/1000)
 const b=Buffer.alloc(44+frames*2)
 b.write('RIFF');b.writeUInt32LE(b.length-8,4);b.write('WAVEfmt ',8);b.writeUInt32LE(16,16);b.writeUInt16LE(1,20);b.writeUInt16LE(1,22);b.writeUInt32LE(rate,24);b.writeUInt32LE(rate*2,28);b.writeUInt16LE(2,32);b.writeUInt16LE(16,34);b.write('data',36);b.writeUInt32LE(frames*2,40)
 let pos=0
 for(const [index,n] of notes.entries()){
 const count=Math.round(rate*n.ms/1000)
 for(let i=0;i<count;i++){const envelope=Math.sin(Math.PI*i/(count-1))**2;const sample=Math.round(Math.sin(2*Math.PI*n.hz*i/rate)*envelope*32767*.32);b.writeInt16LE(sample,44+(pos+i)*2)}
 pos+=count+(index===0?Math.round(rate*gap/1000):0)
 }
 return b
}
export function createWakeCue({rainTimers,wav=wakeChimeWav}){
 const audio=wav().toString('base64')
 return async ({id,active})=>{
 if(!active())return {state:'cancelled'}
 try{const result=await rainTimers({op:'speak',id,audio});return {state:result.timer?.status||'unconfirmed'}}catch{return {state:'unconfirmed'}}
 }
}

export function sleepChimeWav(){return wakeChimeWav([{hz:2500,ms:50},{hz:1550,ms:75}],22)}
export function createSleepCue({rainTimers}){return createWakeCue({rainTimers,wav:sleepChimeWav})}

export function thinkingChimeWav(){return wakeChimeWav([{hz:1850,ms:40},{hz:1850,ms:40}],38)}
export function createThinkingCue({rainTimers}){return createWakeCue({rainTimers,wav:thinkingChimeWav})}
