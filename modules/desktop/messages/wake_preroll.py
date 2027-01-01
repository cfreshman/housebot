"""Bounded in-memory pre-wake capture. No disk, inference, or network I/O."""
from collections import deque

FRAME_MS=80
FRAME_BYTES=2560

class WakePreRoll:
    def __init__(self, milliseconds=2000):
        if type(milliseconds) is not int or not FRAME_MS<=milliseconds<=4000 or milliseconds%FRAME_MS:
            raise ValueError("Expected a bounded whole-frame pre-roll")
        self.frames=deque(maxlen=milliseconds//FRAME_MS)
    def clear(self):
        self.frames.clear()
    def push(self, pcm, capture_end_ms):
        if len(pcm)!=FRAME_BYTES or type(capture_end_ms) is not int:
            self.clear()
            return False
        if self.frames and not 0<capture_end_ms-self.frames[-1][1]<=120:
            # Never attach audio across an unobserved discontinuity.
            self.clear()
        self.frames.append((bytes(pcm),capture_end_ms))
        return True
    def take(self):
        result=tuple(self.frames)
        self.clear()
        return result
