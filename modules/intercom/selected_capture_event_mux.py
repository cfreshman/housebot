"""Existing native callback queue API plus a coalesced remote wakeup.
No frame bytes from remote on native queue, no second speech engine."""
from collections import deque
from threading import Condition
from queue import Empty,Full
from time import monotonic
REMOTE=object()
class CaptureEventMux:
    def __init__(self,maxsize=96):
        self.maxsize=maxsize;self.pc=deque();self.remote=False;self.cv=Condition()
    def put_nowait(self,frame):
        with self.cv:
            if len(self.pc)>=self.maxsize:raise Full
            self.pc.append(frame);self.cv.notify()
    def notify_remote(self):
        with self.cv:self.remote=True;self.cv.notify()
    def qsize(self):
        with self.cv:return len(self.pc)
    def get_nowait(self):
        # The existing native capture flush must never consume remote events.
        with self.cv:
            if not self.pc:raise Empty
            return self.pc.popleft()
    def get(self,timeout=None):
        deadline=None if timeout is None else monotonic()+timeout
        with self.cv:
            while not self.pc and not self.remote:
                left=None if deadline is None else deadline-monotonic()
                if left is not None and left<=0:raise Empty
                self.cv.wait(left)
            if self.remote:
                self.remote=False
                return REMOTE
            return self.pc.popleft()
