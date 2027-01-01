"""Map decoded RTC PCM into exactly the existing source-specific AEC engine.
Decoded counters are scoped to track/receiver generation, never native ADC.
The exact original mic archive is untouched.
"""
import numpy as np
class RtcAecBridge:
 def __init__(self,engine):
  self.engine=engine;self.receipts={}
 def offer(self,timing,pcm,quality):
  if timing.samples!=960 or pcm.shape!=(960,) or pcm.dtype!=np.int16:return False
  if quality.get('mediaClockBasis')!='rtc decoded receiver sample count, not original capture sequence':return False
  epoch=f'{timing.source_epoch}/{timing.rtc_epoch}/{timing.track_sid}/{timing.generation}'
  self.receipts[timing.source_id]={'originSourceEpoch':timing.source_epoch,'rtcEpoch':timing.rtc_epoch,'trackSid':timing.track_sid,'receiverGeneration':timing.generation,'clockVerified':False,'receiverDecodedStart48':timing.decoded_start48}
  # Exact integer-to-f32 conversion; no extra gain or audio synthesis.
  body=(pcm.astype(np.float32)/32768.).astype('<f4').tobytes()
  meta={'sourceId':timing.source_id,'epoch':epoch,'sequence':timing.decoded_start48//960,'sampleTime':timing.decoded_start48,'sampleCount':960,'sampleRate':48000,'channels':1,'format':'f32le','monotonicMs':None,'provenance':{'clockBasis':'rtc-decoded-only','nativeClockVerified':False}}
  return self.engine.offer(meta,body)

