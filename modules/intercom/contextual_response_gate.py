"""Pending intercom response only; existing capture frames, no file/network."""
from collections import deque
import base64, time, uuid
class ContextualResponseGate:
    def __init__(self,emit,clock=time.monotonic):
        self.emit=emit;self.clock=clock;self.session=None;self.pre=deque(maxlen=4);self.deadline=0;self.started=False;self.part=0;self.quiet=0
    def open(self,session):
        try:uuid.UUID(session)
        except (ValueError,TypeError,AttributeError):return False
        if self.session:return False
        self.session=session;self.deadline=self.clock()+12.;self.started=False;self.part=0;self.quiet=0;self.pre.clear()
        return True
    def close(self,reason="cancelled"):
        if self.session:self.emit({"kind":"intercom-response-cancel","session":self.session,"reason":reason})
        self._clear()
    def _clear(self):
        self.session=None;self.pre.clear();self.started=False;self.part=0;self.quiet=0
    def _chunk(self,pcm):
        self.emit({"kind":"intercom-response-chunk","session":self.session,"part":self.part,"samples":base64.b64encode(pcm).decode("ascii")});self.part+=1
    def offer(self,pcm,speaking):
        if not self.session:return False
        if self.clock()>=self.deadline:
            if self.started:self._finish()
            else:self.close("no-speech")
            return False
        if pcm is None or len(pcm)!=2560:
            if not self.started:self.pre.clear();return True
            self.close("clean-frame-unavailable");return False
        if not self.started:
            self.pre.append(pcm)
            if not speaking:return True
            self.started=True;self.emit({"kind":"intercom-response-onset","session":self.session})
            for frame in self.pre:self._chunk(frame)
            self.pre.clear();return True
        self._chunk(pcm)
        self.quiet=0 if speaking else self.quiet+1
        if self.quiet>=6 or self.part>=100:self._finish()
        return True
    def _finish(self):
        self.emit({"kind":"intercom-response-end","session":self.session,"part":self.part,"bytes":self.part*2560})
        self._clear()

def residual_dominated(pink, far_frames, threshold=.65):
    """Only gate VAD onset on existing aligned playback-reference coherence.
    Never modify the pink samples passed to the existing decoder.
    """
    import numpy as np
    x=np.asarray(pink,dtype=np.float64);x=x-x.mean();xx=float(np.dot(x,x))
    if xx<=1:return False
    for far in far_frames:
        f=np.asarray(far,dtype=np.float64)
        if f.shape!=x.shape:continue
        f=f-f.mean();ff=float(np.dot(f,f))
        if ff>1 and abs(float(np.dot(x,f)))/(xx*ff)**.5>=threshold:return True
    return False