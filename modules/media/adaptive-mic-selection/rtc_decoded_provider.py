"""Decoded LiveKit owner sensor audio adapter, source-only.
Existing official native_host rtc.AudioStream 20ms contract. No SDK import
or network in unit tests; actual credential and room remain external.
"""
from dataclasses import dataclass
import numpy as np
@dataclass(frozen=True)
class DecodedFrame:
    source_id:str
    source_epoch:str
    rtc_epoch:str
    track_sid:str
    generation:int
    decoded_start48:int
    samples:int
    received_monotonic_ms:float
    native_clock_verified:bool=False

class DecodeAdapter:
    def __init__(self,grant,sink):
        self.g=grant;self.sink=sink;self.track=None;self.generation=0;self.next=0;self.last=None
    def offer(self,*,identity,track_sid,kind,source,e2ee,lease_valid,frame,at_ms,loss_observed=None,latency_bound_ms=None):
        if not lease_valid or identity!=self.g['publisherIdentity'] or kind!='audio' or source!='microphone' or e2ee is not True or not track_sid:return False
        if frame.sample_rate!=48000 or frame.num_channels!=1 or frame.samples_per_channel!=960 or len(frame.data)!=960:return False
        # Track switch or receiver-observed jitter/PLC raises a new generation.
        # SDK AudioStream decoded counters are NOT original native/RTP samples.
        changed=track_sid!=self.track or (self.last is not None and at_ms-self.last>100) or (loss_observed is not None and loss_observed>0)
        if changed:self.generation+=1;self.next=0;self.track=track_sid
        timing=DecodedFrame(self.g['sourceId'],self.g['sourceEpoch'],self.g['epoch'],track_sid,self.generation,self.next,960,at_ms)
        self.next+=960;self.last=at_ms
        # No measured source clock latency -> not eligible for live provider promotion.
        quality={'mediaClockBasis':'rtc decoded receiver sample count, not original capture sequence',
                 'lossObserved':loss_observed,'latencyBoundMs':latency_bound_ms,
                 'clockVerified':False,'promotionEligible':False}
        pcm=np.asarray(frame.data,dtype=np.int16).copy()
        self.sink(timing,pcm,quality);return True

