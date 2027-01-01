"""Advance an existing retry when a lost camera path returns during backoff.

Pure scheduling, no I/O. Network availability does not prove camera identity,
stream readiness or successful recovery. The ordinary source checks still run.
"""
from dataclasses import dataclass

@dataclass
class CameraReturnSignal:
    # Current diagnostics cycle every 15 s and the foreground loop polls every 3 s.
    cadence:float=15.
    last:float=-1.
    offline:bool=False
    consecutive:int=0
    used:bool=False

    def clear(self,now):
        self.last=now
        self.offline=False
        self.consecutive=0
        self.used=False

    def advance(self,now,state,measurement):
        if state not in ('backoff','attempt'):
            self.clear(now)
            return False
        if state=='attempt':
            self.consecutive=0
        if self.used or not measurement:return False
        at,observed_state,available=measurement
        if at<=self.last or at>now:return False
        delta=at-self.last
        self.last=at
        if (observed_state not in ('attempt','backoff') or
                now-at>self.cadence or type(available)is not bool):
            self.consecutive=0
            return False
        if not available:
            self.offline=True
            self.consecutive=0
            return False
        if not self.offline or observed_state!='backoff' or state!='backoff':
            self.consecutive=0
            return False
        if delta>2*self.cadence:self.consecutive=0
        self.consecutive+=1
        if self.consecutive<2:return False
        # Consume the observed transition only once in this interruption.
        self.used=True
        return True
