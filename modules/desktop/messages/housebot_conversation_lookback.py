"""Transient verified pink frames for an already-active conversation.
One ordinary gate/decoder; no device, archive, clock fabrication or second ASR.
"""
from collections import deque
from housebot_conversation_gate import CONVERSATION_PREROLL_FRAMES
class ConversationLookback:
    def __init__(self,max_frames=750,pre_frames=CONVERSATION_PREROLL_FRAMES,tail_frames=25):
        self.max_frames=max_frames;self.pre=deque(maxlen=pre_frames);self.tail_frames=tail_frames
        self.session=None;self.frames=deque();self.dropped=0;self.voiced=False;self.quiet=0
    def bind(self,session):
        if self.session!=session:self.clear();self.session=session
    def clear(self):
        self.frames.clear();self.pre.clear();self.session=None;self.dropped=0;self.voiced=False;self.quiet=0
    def _append(self,frame):
        if len(self.frames)>=self.max_frames:self.dropped+=1;return False
        self.frames.append(frame);return True
    def offer(self,session,pcm,speaking,at):
        self.bind(session)
        if not session or pcm is None or len(pcm)!=2560:return False
        frame=(bytes(pcm),bool(speaking),at)
        if not self.voiced:
            if not speaking:self.pre.append(frame);return False
            for prefix in self.pre:self._append(prefix)
            self.pre.clear();self.voiced=True;self.quiet=0
        self._append(frame)
        if speaking:self.quiet=0
        else:self.quiet+=1
        if self.quiet>=self.tail_frames:self.voiced=False;self.quiet=0
        return True
    def drain(self,gate):
        self.bind(gate.session)
        while self.frames and gate.phase in ("conversation-idle","listening"):
            pcm,speaking,at=self.frames.popleft()
            gate.feed(pcm,speaking=speaking,capture_end_ms=at,lookback=True)
        return not self.frames