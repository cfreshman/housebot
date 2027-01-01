"""Distinguish a recently decoded old picture from resumption of fresh samples. Pure arithmetic."""
from fractions import Fraction
import math

def packet_delay_ms(snapshot,report):
    cc=snapshot.get('captureClock')or{}
    if not isinstance(cc,dict)or not isinstance(report,dict):return None
    if not (snapshot.get('source') and report.get('source')==snapshot['source']
            and cc.get('transportEpoch') and cc.get('transportEpoch')==report.get('sourceEpoch')
            and cc.get('decoderEpoch')and cc.get('decodedArrivalAt')==snapshot.get('observedAt')):return None
    p=cc.get('sourcePts');n=cc.get('sourceTimebaseNumerator');d=cc.get('sourceTimebaseDenominator')
    decoded=cc.get('decodedArrivalMonotonicNs')
    if not all(type(v)is int for v in (p,n,d,decoded)) or min(n,d,decoded)<=0:return None
    ticks=Fraction(p*n*90000,d)
    if ticks.denominator!=1:return None
    values=report.get('videoPTS')
    if not isinstance(values,list):return None
    same=[v for v in values if isinstance(v,dict)and v.get('pts90k')==ticks.numerator%(1<<33)]
    if len(same)!=1:return None
    item=same[0];u=item.get('arrivalUtcNs');m=item.get('arrivalMonoNs')
    if not all(type(v)is int and v>0 for v in (u,m)):return None
    from datetime import datetime
    try:
        stamp=datetime.fromisoformat(snapshot['observedAt'].replace('Z','+00:00'))
        if stamp.tzinfo is None:return None
        wall=(round(stamp.timestamp()*1e6)*1000-u)/1e6
        elapsed=(decoded-m)/1e6
    except (AttributeError,KeyError,OverflowError,TypeError,ValueError):return None
    if not (wall>=0 and elapsed>=0 and math.isfinite(wall+elapsed)):return None
    return min(wall,elapsed)

def freshness(age,snapshot,report,stale_ms):
    # Keep normal decoded-arrival behavior. Only classify a late delivery
    # when both elapsed clocks show the image was already stale at decode.
    delay=packet_delay_ms(snapshot,report)
    if delay is None or delay<stale_ms:return age
    return age+delay

class CaptureEpoch:
    """Bind an existing decoder to observed timing evidence after a camera clock reset."""
    def __init__(self,source):
        self.source=source
        self.bound=None
        self.decoder=None
        self.last_pts=None

    def observe(self,clock,report):
        if not clock or not isinstance(clock,dict):return clock
        decoder=clock.get('decoderEpoch')
        if not decoder:return clock
        if decoder!=self.decoder:
            self.bound=None;self.decoder=decoder;self.last_pts=None
        pts=clock.get('sourcePts')
        if type(pts)is not int:return clock
        if self.last_pts is not None and pts<=self.last_pts:self.bound=None
        self.last_pts=pts
        reported=report.get('sourceEpoch') if isinstance(report,dict)and report.get('source')==self.source else None
        original=clock.get('transportEpoch')
        def result(key,basis):
            return dict(clock,transportEpoch=key,transportEpochAtOpen=original,transportEpochBasis=basis)
        if isinstance(reported,str)and reported:
            # An epoch change may be published after the decoder was opened. An older
            # clock file is not enough to move an observation to another stream.
            if self.bound and self.bound!=reported:self.bound=None
            current=result(reported,'same-source-published-pts')
            packet=dict(source=self.source,captureClock=current,observedAt=clock.get('decodedArrivalAt'))
            if packet_delay_ms(packet,report)is not None:
                self.bound=reported
                return current
            if self.bound==reported:return result(self.bound,'continuous-decoder')
            if original!=reported:return result(None,'unconfirmed-epoch-change')
        return result(self.bound,'continuous-decoder')if self.bound else clock

    def from_file(self,clock,path):
        import json
        try:
            report=json.loads(path.read_text(encoding='utf-8-sig'))
        except (OSError,ValueError):
            report=None
        return self.observe(clock,report)

