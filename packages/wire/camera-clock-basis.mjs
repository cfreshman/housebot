// Staged phone/Box monotonic clock receipt helpers. No media capture, network access or UI itself.
export function phoneClockId(clock=performance){return {clockBasis:'performance-monotonic',timeOriginMs:clock.timeOrigin}}
export async function measurePairedClock(exchange,clock=performance){
 const phoneSentMs=clock.now(),reply=await exchange({type:'capture-clock-ping',phoneSentMs,phoneClock:phoneClockId(clock)}),phoneReceivedMs=clock.now()
 if(reply?.type!=='capture-clock-pong'||reply.phoneSentMs!==phoneSentMs||typeof reply.boxClockEpoch!=='string'||!Number.isFinite(reply.boxReceivedMs)||!Number.isFinite(reply.boxSentMs)||reply.boxSentMs<reply.boxReceivedMs)throw Error('Invalid paired clock receipt')
 const rtt=(phoneReceivedMs-phoneSentMs)-(reply.boxSentMs-reply.boxReceivedMs)
 if(rtt<0)throw Error('Inconsistent monotonic clock exchange')
 const phoneMidMs=(phoneSentMs+phoneReceivedMs)/2,boxMidMs=(reply.boxReceivedMs+reply.boxSentMs)/2
 return {phoneClock:phoneClockId(clock),boxClockEpoch:reply.boxClockEpoch,phoneSentMs,phoneReceivedMs,boxReceivedMs:reply.boxReceivedMs,boxSentMs:reply.boxSentMs,phoneMidMs,boxMidMs,roundTripMs:rtt,offsetIntervalMs:[boxMidMs-phoneMidMs-rtt/2,boxMidMs-phoneMidMs+rtt/2],basis:'two-way monotonic exchange; unknown network asymmetry'}
}
export function audioContextAnchor(context,clock=performance){
 const before=clock.now(),contextTimeSeconds=context.currentTime,after=clock.now()
 if(!Number.isFinite(contextTimeSeconds)||!Number.isFinite(context.sampleRate)||context.sampleRate<=0)throw Error('Invalid audio context clock')
 return {phoneClock:phoneClockId(clock),contextTimeSeconds,sampleRate:context.sampleRate,phoneTimeIntervalMs:[before,after],basis:'AudioContext processing clock (mic hardware capture latency not established)'}
}
export function audioChunkReceipt({recordingId,firstSampleIndex,firstContextFrame,sampleCount,sampleRate}){
 if(typeof recordingId!=='string'||![firstSampleIndex,firstContextFrame,sampleCount,sampleRate].every(Number.isSafeInteger)||firstSampleIndex<0||firstContextFrame<0||sampleCount<=0||sampleRate<=0)throw Error('Invalid audio sample timeline')
 return {recordingId,firstSampleIndex,firstContextFrame,sampleCount,sampleRate,lastSampleIndexExclusive:firstSampleIndex+sampleCount,contextStartSeconds:firstContextFrame/sampleRate,contextEndSecondsExclusive:(firstContextFrame+sampleCount)/sampleRate,timeBasis:'AudioWorklet currentFrame, not hardware exposure timestamp'}
}
export function samplePhoneTime(anchor,receipt,sampleIndex){
 if(anchor.sampleRate!==receipt.sampleRate||sampleIndex<receipt.firstSampleIndex||sampleIndex>=receipt.lastSampleIndexExclusive)throw Error('Sample outside anchored audio chunk')
 const dt=((receipt.firstContextFrame+sampleIndex-receipt.firstSampleIndex)/receipt.sampleRate-anchor.contextTimeSeconds)*1000
 return {phoneTimeIntervalMs:anchor.phoneTimeIntervalMs.map(t=>t+dt),basis:'phone audio processing timeline; input latency uncertainty unmeasured'}
}
