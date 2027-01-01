from dataclasses import dataclass
import math
from collections import deque

@dataclass(frozen=True)
class Evidence:
    source: str
    epoch: str
    available: bool
    reference_complete: bool
    voice_probability: float
    snr_db: float|None
    clipping: float=0.
    age_ms: float=0.
    clock_alignment_ms: float|None=None

@dataclass(frozen=True)
class Choice:
    source: str|None
    previous: str|None
    reason: str
    transition: str
    utterance_locked: bool

class Selector:
    """Scores only speech-conditioned quality, never raw amplitude.
    One source only; VAD is selection evidence, not a PCM gate."""
    def __init__(self,default=None,step_ms=80,margin_db=3.,quiet_ms=640,hold_ms=800,ttl_ms=8000):
        self.current=default;self.step=step_ms;self.margin=margin_db
        self.quiet_ms=quiet_ms;self.hold_ms=hold_ms;self.ttl=ttl_ms
        self.tick=0;self.quiet=quiet_ms;self.scores={};self.epoch={};self.challenger=None;self.dwell=0
    def update(self,rows):
        self.tick+=self.step
        good={r.source:r for r in rows if r.available and r.reference_complete and
              0<=r.age_ms<=240 and 0<=r.voice_probability<=1 and r.epoch}
        changed=set()
        for k,r in good.items():
            if self.epoch.get(k)!=r.epoch:
                if k in self.epoch: changed.add(k)
                self.scores.pop(k,None);self.epoch[k]=r.epoch
            if r.voice_probability>=.5 and r.snr_db is not None and math.isfinite(r.snr_db):
                # Clipping is an explicit penalty; no reward merely for being loud.
                s=max(-15,min(40,r.snr_db))-min(20,1000*r.clipping)
                h=self.scores.get(k)
                x=s if h is None else .8*h[0]+.2*s
                self.scores[k]=(x,self.tick)
        voiced=any(r.voice_probability>=.5 for r in good.values())
        self.quiet=0 if voiced else min(self.quiet+self.step,self.quiet_ms)
        locked=self.quiet<self.quiet_ms
        def score(k):
            h=self.scores.get(k)
            return h[0] if h and self.tick-h[1]<=self.ttl else None
        candidates=[k for k in good if score(k) is not None]
        candidates.sort(key=lambda k:(-score(k),k))
        old=self.current
        def result(reason,transition='none'):
            return Choice(self.current,old,reason,transition,locked)
        if old in changed and old in good:
            self.challenger=None;self.dwell=0
            return result('source-epoch-changed','discontinuity')
        if old not in good:
            self.current=candidates[0] if candidates else next(iter(sorted(good)),None)
            self.challenger=None;self.dwell=0
            # No invented continuity if old source drops or changes timing.
            return result('source-unavailable','discontinuity' if old is not None else 'start')
        if not candidates:return result('no fresh voiced evidence')
        best=candidates[0]
        oldscore=score(old)
        preferred=best!=old and (oldscore is None or score(best)-oldscore>=self.margin)
        if not preferred:
            self.challenger=None;self.dwell=0;return result('hold')
        if best==self.challenger:self.dwell+=self.step
        else:self.challenger=best;self.dwell=self.step
        if locked or self.dwell<self.hold_ms:return result('utterance/dwell hold')
        a,b=good[old],good[best]
        aligned=(a.clock_alignment_ms is not None and b.clock_alignment_ms is not None and
                 max(a.clock_alignment_ms,b.clock_alignment_ms)<=5)
        self.current=best;self.challenger=None;self.dwell=0
        return result('better recent speech quality','quiet-crossfade' if aligned else 'quiet-boundary')

