"""Optional conversation gate for the existing 80ms microphone capture.
No microphone/device here. Idle/waiting and assistant playback never emit PCM.
"""
import base64, uuid
from collections import deque
FRAME_BYTES=2560
FRAME_MS=80
CONVERSATION_PREROLL_FRAMES=18
SHORT_REPLY_SILENCE_MS=CONVERSATION_PREROLL_FRAMES*FRAME_MS

class ConversationGate:
    def __init__(self, emit, *, silence_ms=2000, idle_ms=30000, max_turn_ms=600000, wake_grace_ms=2400):
        self.emit=emit;self.silence_ms=silence_ms;self.idle_ms=idle_ms;self.max_turn_ms=max_turn_ms;self.wake_grace_ms=wake_grace_ms
        self.session=None;self.turn=None;self.phase='waiting';self.default_pre_frames=CONVERSATION_PREROLL_FRAMES;self.pre=deque(maxlen=self.default_pre_frames)
        self.idle=0;self.quiet=0;self.voiced=0;self.part=0
        self.capture_start_ms=self.capture_end_ms=None;self.capture_continuous=True;self.wake_pending=False;self.turn_lookback=False
    def event(self,kind,**data):
        self.emit({'kind':kind,'session':self.session,'turn':self.turn,**data})
    def start(self,preroll=(),session_id=None):
        if self.session:return False
        self.session=session_id or str(uuid.uuid4());self.turn=None;self.phase='conversation-idle';self.idle=0;self.pre.clear()
        self.capture_start_ms=self.capture_end_ms=None;self.capture_continuous=True;self.wake_pending=False;self.turn_lookback=False
        self.event('housebotStart')
        if preroll:
            # Capture begins before the wake threshold. Do not wait for a post-cue VAD onset:
            # the first request words may have arrived during wake-model inference.
            self.turn=str(uuid.uuid4());self.phase='listening';self.part=self.quiet=self.voiced=0;self.wake_pending=True
            self.event('housebotTurnStart',wakePreRollFrames=len(preroll))
            for pcm,at in preroll:self.chunk(pcm,at)
        return True
    def close(self,reason):
        if self.session:self.event('housebotEnd',reason=reason)
        self.session=self.turn=None;self.phase='waiting';self.pre.clear();self.idle=self.quiet=self.voiced=self.part=0
        self.capture_start_ms=self.capture_end_ms=None;self.capture_continuous=True;self.wake_pending=False;self.turn_lookback=False
    def cancel(self): self.close('capture-error')
    def interrupt(self,preroll=()):
        if self.session and self.phase in ('thinking','speaking'):
            self.close('barge-in');return self.start(preroll)
        return False
    def chunk(self,pcm,capture_end_ms=None):
        if type(capture_end_ms) is int:
            if self.part==0:self.capture_start_ms=capture_end_ms-FRAME_MS
            elif self.capture_end_ms is None or not 0<capture_end_ms-self.capture_end_ms<=120:self.capture_continuous=False
            self.capture_end_ms=capture_end_ms
        else:
            self.capture_continuous=False;self.capture_end_ms=None
        self.event('housebotChunk',part=self.part,samples=base64.b64encode(pcm).decode('ascii'));self.part+=1
    def feed(self,pcm,speaking=False,capture_end_ms=None,lookback=False):
        if len(pcm)!=FRAME_BYTES:self.cancel();raise ValueError('Invalid microphone frame')
        if not self.session or self.phase in ('thinking','speaking'):return
        if self.phase=='conversation-idle':
            if lookback and self.pre.maxlen<CONVERSATION_PREROLL_FRAMES:self.pre=deque(self.pre,maxlen=CONVERSATION_PREROLL_FRAMES)
            self.pre.append((pcm,capture_end_ms))
            if not speaking:
                self.idle+=FRAME_MS
                if self.idle>=self.idle_ms:self.close('session-silence')
                return
            self.turn=str(uuid.uuid4());self.phase='listening';self.part=self.quiet=0;self.voiced=FRAME_MS
            self.capture_start_ms=self.capture_end_ms=None;self.capture_continuous=True;self.wake_pending=False;self.turn_lookback=False
            self.turn_lookback=bool(lookback);self.event('housebotTurnStart',lookback=self.turn_lookback)
            for p,at in self.pre:self.chunk(p,at)
            self.pre.clear();return
        if self.phase!='listening':return
        self.turn_lookback=self.turn_lookback or bool(lookback);self.chunk(pcm,capture_end_ms)
        if speaking:self.voiced+=FRAME_MS;self.quiet=0;self.wake_pending=False
        else:self.quiet+=FRAME_MS
        silence=self.wake_grace_ms if self.wake_pending else self.silence_ms
        if self.quiet>=silence or self.part*FRAME_MS>=self.max_turn_ms:
            self.phase='thinking'
            self.event('housebotTurnEnd',part=self.part,bytes=self.part*FRAME_BYTES,
                       captureStartMs=self.capture_start_ms,captureEndMs=self.capture_end_ms,
                       captureTimingContinuous=self.capture_continuous,lookback=self.turn_lookback)
    def command(self,command):
        if command.get('session')!=self.session or not self.session:return False
        action=command.get('action')
        if action=='end':
            if command.get('turn')!=self.turn:return False
            self.close('semantic-end');return True
        if command.get('turn')!=self.turn:return False
        if action=='speaking' and self.phase=='thinking':self.phase='speaking';self.pre.clear();return True
        if action=='resume' and self.phase in ('thinking','speaking'):
            self.turn=None;self.phase='conversation-idle';self.idle=self.quiet=self.voiced=self.part=0;self.pre=deque(maxlen=self.default_pre_frames);return True
        return False

class DualWakeGate:
    """Both model scores remain independent; exactly one session owns capture."""
    def __init__(self,jarvis,housebot,threshold):
        self.jarvis=jarvis;self.housebot=housebot;self.threshold=threshold
    @property
    def session(self):return self.housebot.session or self.jarvis.session
    @property
    def recording(self):return bool(self.jarvis.session or self.housebot.phase=='listening')
    def cancel(self):self.jarvis.cancel();self.housebot.cancel()
    def feed(self,pcm,score=0,house_score=0,speaking=False):
        if self.housebot.session:return self.housebot.feed(pcm,speaking)
        if self.jarvis.session:return self.jarvis.feed(pcm,speaking=speaking)
        # Ambiguous simultaneous activations do not route to the wrong agent.
        if house_score>=self.threshold and score>=self.jarvis.threshold:return self.jarvis.feed(pcm,score=0)
        if house_score>=self.threshold:return self.housebot.start()
        return self.jarvis.feed(pcm,score=score)
    def command(self,msg):return self.housebot.command(msg)
