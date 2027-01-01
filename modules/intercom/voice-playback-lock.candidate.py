"""Only serialize actual managed/normal local speech playback; no audio or settings."""
import contextlib,fcntl,os,time
from pathlib import Path
LOCK=Path.home()/".local/state/turtle-hares-timers/voice-playback.lock"
@contextlib.contextmanager
def playback_lock(path=LOCK,wait_s=0,cancelled=lambda:False,clock=time.monotonic,pause=time.sleep):
 path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
 fd=os.open(path,os.O_RDWR|os.O_CREAT,0o600)
 try:
  end=clock()+wait_s
  while True:
   if cancelled():raise InterruptedError("cancelled before managed playback")
   try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);break
   except BlockingIOError:
    if clock()>=end:raise
    pause(min(.025,max(0,end-clock())))
  yield
 finally:os.close(fd)

