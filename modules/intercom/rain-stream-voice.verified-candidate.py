"""Managed streaming speech sink; fixed owner-local SSH stdin, no network listener.
Protocol: uint32 big-endian byte length, mono signed 16-bit LE PCM 24kHz.
0 length is explicit end; EOF before it is cancelled. No client device selectors.
"""
import hashlib,json,os,select,struct,subprocess,sys,time
from timers import voice_target,PACTL,PLAY,JBL,SpeechInterrupted
from intercom_playback_duck import PlaybackReadyLease
from voice_playback_lock import playback_lock
MAX_BYTES=24_000*2*30
MAX_FRAME=16_384
PROPS='{ node.dont-fallback = true node.dont-reconnect = true application.name = "Housebot Managed Voice" }'
def read_exact(fd,n,deadline,clock=time.monotonic):
 data=bytearray()
 while len(data)<n:
  left=deadline-clock()
  if left<=0 or not select.select([fd],[],[],left)[0]:raise TimeoutError("PCM receive deadline")
  b=os.read(fd,n-len(data))
  if not b:raise EOFError("incomplete PCM stream")
  data.extend(b)
 return bytes(data)
def frames(fd,clock=time.monotonic):
 total=0;end=clock()+45
 while True:
  n=struct.unpack("!I",read_exact(fd,4,min(end,clock()+8),clock))[0]
  if n==0:return
  if n>MAX_FRAME or n%2 or total+n>MAX_BYTES:raise ValueError("invalid bounded PCM frame")
  data=read_exact(fd,n,min(end,clock()+3),clock);total+=n
  yield data
def exact_target(run=subprocess.run):
 rows=run([PACTL,"list","short","sinks"],check=True,timeout=3,capture_output=True,text=True).stdout.splitlines()
 physical=[r.split()[1] for r in rows if len(r.split())>1 and JBL.fullmatch(r.split()[1])]
 if len(physical)!=1:raise RuntimeError("managed physical identity unavailable")
 target=voice_target(rows,physical[0],run)
 if target!="housebot_voice":raise RuntimeError("verified linked voice route unavailable")
 muted=run([PACTL,"get-sink-mute",target],check=True,timeout=3,capture_output=True,text=True).stdout.strip()
 if muted!="Mute: no":raise RuntimeError("managed voice route muted")
 return target
def send_all(fd,data,deadline,clock=time.monotonic):
 view=memoryview(data)
 while view:
  left=deadline-clock()
  if left<=0 or not select.select([],[fd],[],left)[1]:raise TimeoutError("managed sink backpressure")
  try:n=os.write(fd,view)
  except BlockingIOError:continue
  if not n:raise BrokenPipeError("managed sink stopped")
  view=view[n:]
def deliver(iterator,*,resolve=exact_target,player=subprocess.Popen,lease_factory=PlaybackReadyLease,lock=playback_lock,writer=send_all,clock=time.monotonic,receipt=lambda _:None):
 started=clock();total=0;child=None;lease=None;finished=False
 # No audio or duck before first actual framed PCM is present.
 first=next(iterator,None)
 if first is None:raise ValueError("empty PCM stream")
 with lock():
  target=resolve()
  command=[PLAY,"--target="+target,"--media-role=Notification","--volume=.33","-P",PROPS,"--raw","--rate=24000","--channels=1","--channel-map=mono","--format=s16","-"]
  lease=lease_factory()
  try:
   lease.start()
   child=player(command,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
   fd=child.stdin.fileno();os.set_blocking(fd,False)
   for chunk in (first,):
    writer(fd,chunk,clock()+2,clock);total+=len(chunk)
   receipt({"state":"first-pcm-submitted","samples":total//2,"elapsedMs":round((clock()-started)*1000)})
   for chunk in iterator:
    if child.poll() is not None:raise RuntimeError("managed player exited")
    writer(fd,chunk,clock()+2,clock);total+=len(chunk)
   child.stdin.close()
   if child.wait(timeout=40)!=0:raise RuntimeError("managed player failed")
   finished=True
   return {"state":"delivered","samples":total//2}
  finally:
   if child is not None and child.poll() is None:
    child.terminate()
    try:child.wait(timeout=1)
    except subprocess.TimeoutExpired:child.kill();child.wait(timeout=1)
   if lease:lease.finish(finished)
def verify_only(iterator,receipt=lambda _:None,clock=time.monotonic):
 started=clock();sha=hashlib.sha256();total=0;chunks=0
 for chunk in iterator:
  if not chunks:receipt({"state":"first-pcm-verified","samples":len(chunk)//2,"elapsedMs":round((clock()-started)*1000)})
  sha.update(chunk);total+=len(chunk);chunks+=1
 if not chunks:raise ValueError("empty PCM stream")
 return {"state":"verified-no-playback","samples":total//2,"chunks":chunks,"pcmSha256":sha.hexdigest()}
def main():
 verify=sys.argv[1:]==["--verify-only"]
 if sys.argv[1:] and not verify:raise SystemExit("fixed streaming protocol only")
 def receipt(x):print(json.dumps(x,separators=(",",":")),flush=True)
 try:
  exact_target()
  receipt({"state":"ready","rate":24000,"channels":1,"format":"s16le"})
  source=iter(frames(sys.stdin.fileno()))
  receipt(verify_only(source,receipt=receipt) if verify else deliver(source,receipt=receipt))
 except (OSError,ValueError,RuntimeError,EOFError,TimeoutError,subprocess.SubprocessError):
  receipt({"state":"interrupted"});raise SystemExit(1)
if __name__=="__main__":main()



