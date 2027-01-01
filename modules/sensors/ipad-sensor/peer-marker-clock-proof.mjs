// Numeric-only, transport-independent latency evidence for known generated
// marker sequence. Never treats RTP RTT/decoded sample index as native ADC.
const finite=x=>typeof x==='number'&&Number.isFinite(x);
export function offsetInterval(x){
 const {t0,t1,t2,t3}=x??{};
 if(![t0,t1,t2,t3].every(finite)||t3<t0||t2<t1)return null;
 const lo=t2-t3,hi=t1-t0;
 if(hi<lo)return null;
 return {lo,hi,center:(t0+t3)/2,roundTripMs:hi-lo};
}
export function qualifyClock(exchanges,markerSenderMs,{measuredRateUncertaintyPpm,maxAgeMs}){
 // Measured/explicit clock uncertainty, no hidden assumed hardware rate.
 if(![markerSenderMs,measuredRateUncertaintyPpm,maxAgeMs].every(finite)||measuredRateUncertaintyPpm<0||maxAgeMs<=0)return null;
 let lo=-Infinity,hi=Infinity,count=0,bracket=[false,false];
 for(const e of exchanges){
  const p=offsetInterval(e);if(!p||Math.abs(markerSenderMs-p.center)>maxAgeMs)continue;
  const drift=Math.abs(markerSenderMs-p.center)*measuredRateUncertaintyPpm/1e6;
  lo=Math.max(lo,p.lo-drift);hi=Math.min(hi,p.hi+drift);count++;
  bracket[0] ||= p.center<=markerSenderMs;bracket[1] ||= p.center>=markerSenderMs;
 }
 if(count<2||!bracket.every(Boolean)||hi<lo)return null;
 return {lo,hi,uncertaintyMs:(hi-lo)/2,count,clockBasis:'monotonic-four-timestamp-interval'};
}
export function markerLatency({senderStampMs,consumerStampMs,senderTimestampBasis,clock,markerId,receiverMarkerId}){
 if(!finite(senderStampMs)||!finite(consumerStampMs)||!clock||!finite(clock.lo)||!finite(clock.hi)||markerId!==receiverMarkerId)return null;
 // Sender timestamp MUST describe how marker was emitted. Generated injection
 // or capture callback is not physical ADC, and is never relabelled as such.
 if(!['generated-track-injection','capture-callback','native-adc-measured'].includes(senderTimestampBasis))return null;
 const lower=consumerStampMs-senderStampMs-clock.hi,upper=consumerStampMs-senderStampMs-clock.lo;
 if(upper<0||upper<lower)return null;
 return {markerId,lowerMs:Math.max(0,lower),upperMs:upper,uncertaintyMs:clock.uncertaintyMs,senderTimestampBasis,physicalAdcVerified:senderTimestampBasis==='native-adc-measured',basis:'independent-capture-to-owner-delivery'};
}
