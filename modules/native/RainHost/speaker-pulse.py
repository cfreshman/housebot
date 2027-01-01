"""Native PulseAudio/PipeWire simple API stereo origin and renderer.
Run only after enrollment, verified group and physical calibration.
No volume changes; source and render use explicitly different devices.
"""
import argparse,ctypes as C,ctypes.util,struct,sys,time,os
from speaker_catchup import AdaptiveTimelineServo
RATE=48000;FLOAT32LE=5;PLAYBACK=1;RECORD=2;FRAMES=480
class Spec(C.Structure):
    _fields_=[("format",C.c_int),("rate",C.c_uint32),("channels",C.c_uint8)]
class Attr(C.Structure):
    _fields_=[(n,C.c_uint32) for n in ("maxlength","tlength","prebuf","minreq","fragsize")]
class Pulse:
    def __init__(self,dev,direction):
        lib=C.CDLL(ctypes.util.find_library("pulse-simple") or "libpulse-simple.so.0")
        lib.pa_simple_new.argtypes=[C.c_char_p,C.c_char_p,C.c_int,C.c_char_p,C.c_char_p,C.POINTER(Spec),C.c_void_p,C.POINTER(Attr),C.POINTER(C.c_int)]
        lib.pa_simple_new.restype=C.c_void_p
        lib.pa_simple_free.argtypes=[C.c_void_p]
        lib.pa_simple_write.argtypes=lib.pa_simple_read.argtypes=[C.c_void_p,C.c_void_p,C.c_size_t,C.POINTER(C.c_int)]
        lib.pa_simple_get_latency.argtypes=[C.c_void_p,C.POINTER(C.c_int)];lib.pa_simple_get_latency.restype=C.c_uint64
        spec=Spec(FLOAT32LE,RATE,2);DEFAULT=0xffffffff
        attr=Attr(DEFAULT,FRAMES*8*4,FRAMES*8,FRAMES*8,FRAMES*8)
        err=C.c_int()
        app=b"Housebot Group Renderer" if direction==PLAYBACK else b"Housebot Local Origin"
        self.ptr=lib.pa_simple_new(None,app,direction,dev.encode(),app,C.byref(spec),None,C.byref(attr),C.byref(err))
        if not self.ptr:raise RuntimeError(f"Pulse open failed ({err.value})")
        self.lib=lib
    def read(self,n):
        out=C.create_string_buffer(n);err=C.c_int()
        if self.lib.pa_simple_read(self.ptr,out,n,C.byref(err))<0:raise RuntimeError(f"Pulse read failed ({err.value})")
        return out.raw
    def write(self,data):
        out=C.create_string_buffer(data);err=C.c_int()
        if self.lib.pa_simple_write(self.ptr,out,len(data),C.byref(err))<0:raise RuntimeError(f"Pulse write failed ({err.value})")
    def latency_ns(self):
        err=C.c_int();value=self.lib.pa_simple_get_latency(self.ptr,C.byref(err))
        if value==0xffffffffffffffff:raise RuntimeError(f"Pulse latency failed ({err.value})")
        return value*1000
    def close(self):self.lib.pa_simple_free(self.ptr)
def origin(dev):
    if dev!="housebot_origin.monitor":raise ValueError("capture device must be source-only bus")
    p=Pulse(dev,RECORD);out=sys.stdout.buffer
    try:
        out.write(b'{"type":"origin-stereo-pcm","format":"f32le","channels":2,"rate":48000,"packet":"u64ns,u32frames,u32reserved,stereo"}\n');out.flush()
        while True:
            data=p.read(FRAMES*8);stamp=time.monotonic_ns()-p.latency_ns()-10_000_000
            out.write(struct.pack("<QII",max(0,stamp),FRAMES,0)+data);out.flush()
    finally:p.close()
def render(dev):
    if dev=="housebot_origin":raise ValueError("renderer cannot target origin bus")
    # Scoped to this native renderer process: never follow default, fallback or move to origin.
    os.environ["PULSE_PROP"]=" ".join([f"target.object={dev}","node.follow-default-target=false","node.dont-move=true","node.dont-reconnect=true","node.dont-fallback=true"])
    p=Pulse(dev,PLAYBACK)
    try:
        print("Housebot group renderer ready",file=sys.stderr,flush=True)
        prev=0;first=False;shift=0;next_write=0;catchup=AdaptiveTimelineServo();last_shift_log=0
        while True:
            hdr=sys.stdin.buffer.read(16)
            if not hdr:return
            if len(hdr)!=16:raise ValueError("truncated timestamp")
            stamp,frames,reserved=struct.unpack("<QII",hdr)
            if stamp<prev or reserved!=0 or frames<1 or frames>4096:raise ValueError("invalid render packet")
            data=sys.stdin.buffer.read(frames*8)
            if len(data)!=frames*8:raise ValueError("truncated PCM")
            prev=stamp+round(frames/RATE*1e9)
            # Independent physical calibration measures actual speaker arrival from this write schedule.
            target=next_write or stamp;now=time.monotonic_ns()
            if target<now:target=now+5_000_000
            shift=target-stamp;data=catchup.process(data,shift,target-now)
            next_write=target+round((len(data)//8)/RATE*1e9)
            if now-last_shift_log>500_000_000:
                print(f"native-timeline-shift shiftNs={max(0,shift)} signedShiftNs={shift}",file=sys.stderr,flush=True);last_shift_log=now
            wait=target-time.monotonic_ns()
            if wait>0:time.sleep(wait/1e9)
            if not first and any(data):
                actual=time.monotonic_ns();print(f"first-rendered hostNs={actual} scheduledNs={stamp}",file=sys.stderr,flush=True);first=True
            p.write(data)
    finally:p.close()
def main():
    a=argparse.ArgumentParser();a.add_argument("action",choices=["origin","render"]);a.add_argument("--device",required=True);o=a.parse_args()
    (origin if o.action=="origin" else render)(o.device)
if __name__=="__main__":main()

