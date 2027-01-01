"""Existing Rain base audio: bounded realtime PCM to selected native output.

Fixed owner-SSH stdio interface. No new listener, arbitrary route/command,
capture, text or stored audio. Direct single output is intentionally separate
from scheduled group synchronization, but uses the same native physical
endpoint and its existing postmix reference. Do not activate before owner
route and physical AEC validation.
"""
import hashlib,json,math,os,select,struct,subprocess,sys,time
MAX_FRAME=2048*8
RATE=48000
def read_exact(fd,n,deadline):
    out=bytearray()
    while len(out)<n:
        left=deadline-time.monotonic()
        if left<=0 or not select.select([fd],[],[],left)[0]:raise TimeoutError("continuous PCM gap")
        b=os.read(fd,n-len(out))
        if not b:raise EOFError("continuous PCM closed")
        out.extend(b)
    return bytes(out)
def frames(fd):
    # No fixed utterance length: bounded frames and bounded idle only.
    first=True
    while True:
        n=struct.unpack("!I",read_exact(fd,4,time.monotonic()+(30 if first else 3)))[0]
        first=False
        if n==0:return
        if not 0<n<=MAX_FRAME or n%8:raise ValueError("invalid stereo frame")
        x=read_exact(fd,n,time.monotonic()+.25)
        if not all(math.isfinite(v[0]) and abs(v[0])<=1.001 for v in struct.iter_unpack("<f",x)):raise ValueError("invalid PCM")
        yield x
def selected_physical(sink,run=subprocess.run):
    # Reuse the existing native route's exact identity predicate and no-fallback
    # policy. Never accept a client-provided target or change physical volume.
    rows=run([sink.PACTL,"list","short","sinks"],check=True,timeout=3,capture_output=True,text=True).stdout.splitlines()
    matches=[r.split()[1] for r in rows if len(r.split())>1 and sink.JBL.fullmatch(r.split()[1])]
    if len(matches)!=1:raise RuntimeError("base physical output unavailable")
    dest=matches[0]
    if run([sink.PACTL,"get-sink-mute",dest],check=True,timeout=3,capture_output=True,text=True).stdout.strip()!="Mute: no":raise RuntimeError("base output muted")
    return dest
def native_command(sink,target):
    return [sink.PLAY,"--target="+target,"--media-role=Communication","--volume=1.0","--latency=20ms","-P",sink.PROPS,"--raw","--rate=48000","--channels=2","--channel-map=stereo","--format=f32","-"]
def deliver(source,sink,receipt,*,resolve=selected_physical,player=subprocess.Popen):
    child=None;count=0
    try:
        for block in source:
            if child is None:
                target=resolve(sink);child=player(native_command(sink,target),stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                os.set_blocking(child.stdin.fileno(),False)
            if child.poll() is not None:raise RuntimeError("base output stopped")
            sink.send_all(child.stdin.fileno(),block,time.monotonic()+.2)
            count+=len(block)//8
            if count==len(block)//8:receipt({"state":"first-pcm-submitted","frames":count})
        if child is None:raise ValueError("empty stream")
        child.stdin.close()
        if child.wait(timeout=.5)!=0:raise RuntimeError("base output unconfirmed")
        return {"state":"delivered","frames":count}
    finally:
        if child is not None and child.poll() is None:
            child.terminate()
            try:child.wait(timeout=.5)
            except subprocess.TimeoutExpired:child.kill();child.wait(timeout=.5)
def verify(source,receipt):
    sha=hashlib.sha256();n=0
    for block in source:
        if n==0:receipt({"state":"first-pcm-verified","frames":len(block)//8})
        n+=len(block)//8;sha.update(block)
    if not n:raise ValueError("empty stream")
    return {"state":"verified-no-playback","frames":n,"sha256":sha.hexdigest()}
def serve(sink,fd,receipt,*,read=os.read):
    receipt({"state":"session-ready","version":1,"rate":RATE,"channels":2,"format":"f32le"})
    while True:
        op=read(fd,1)
        if not op:return
        if op not in (b"V",b"P"):raise ValueError("fixed continuous operation")
        selected_physical(sink)
        receipt({"state":"ready","rate":RATE,"channels":2,"format":"f32le"})
        result=verify(frames(fd),receipt) if op==b"V" else deliver(frames(fd),sink,receipt)
        receipt(result);receipt({"state":"job-complete","version":1})
if __name__=="__main__":
    import rain_stream_voice as sink
    if sys.argv[1:]:raise SystemExit("fixed continuous base interface")
    def receipt(x):print(json.dumps(x,separators=(",",":")),flush=True)
    try:serve(sink,sys.stdin.fileno(),receipt)
    except (OSError,ValueError,RuntimeError,TimeoutError,EOFError,subprocess.SubprocessError):
        message=str(sys.exc_info()[1])
        e=sys.exc_info()[1]
        if isinstance(e,EOFError):reason="source-eof"
        elif isinstance(e,TimeoutError):reason="native-backpressure" if "backpressure" in message else "source-gap"
        elif isinstance(e,ValueError):reason="invalid-pcm"
        elif "output stopped" in message:reason="native-output-exit"
        elif "output unavailable" in message or "output muted" in message:reason="output-unavailable"
        elif "output unconfirmed" in message:reason="native-output-failure"
        else:reason="unknown"
        receipt({"state":"interrupted","reason":reason});raise SystemExit(1)
