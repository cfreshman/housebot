"""PulseAudio monitor PCM with signed native timing metadata.
Separate from existing origin/render; owner-local route only. Never saves audio.
Docs: https://www.freedesktop.org/software/pulseaudio/doxygen/structpa__timing__info.html
Use --self-test for pure arithmetic; explicit --capture only after deployment approval.
"""
import argparse,ctypes as C,ctypes.util,json,re,struct,sys,time
RATE=16000;FRAME_BYTES=4;V=C.c_void_p;I=C.c_int;U=C.c_uint32;U64=C.c_uint64;S64=C.c_int64;Z=C.c_size_t;P=C.POINTER
class Spec(C.Structure):
    _fields_=[("format",I),("rate",U),("channels",C.c_uint8)]
class ChannelMap(C.Structure):
    _fields_=[("channels",C.c_uint8),("map",I*32)]
class Attr(C.Structure):
    _fields_=[(x,U) for x in ("maxlength","tlength","prebuf","minreq","fragsize")]
class Timeval(C.Structure):
    _fields_=[("tv_sec",C.c_long),("tv_usec",C.c_long)]
class Timing(C.Structure):
    _fields_=[("timestamp",Timeval),("synchronized_clocks",I),("sink_usec",U64),("source_usec",U64),("transport_usec",U64),("playing",I),("write_index_corrupt",I),("write_index",S64),("read_index_corrupt",I),("read_index",S64),("configured_sink_usec",U64),("configured_source_usec",U64),("since_underrun",S64)]
# Binary packet: start native monotonic ns, source sample index, frames,
# flags(1 timing valid, 2 discontinuity), signed latency us, timing age us,
# latency query span ns, native timing update/read/write indices.
PACKET=struct.Struct("<QQIIqIIqq")
def signed_anchor(before_ns,after_ns,latency_usec,negative):
    signed=int(latency_usec)*(-1 if negative else 1)
    return (before_ns+after_ns)//2-signed*1000,signed
def lib():
    l=C.CDLL(ctypes.util.find_library("pulse") or "libpulse.so.0")
    defs={"pa_mainloop_new":([],V),"pa_mainloop_get_api":([V],V),"pa_mainloop_iterate":([V,I,P(I)],I),"pa_mainloop_free":([V],None),"pa_context_new":([V,C.c_char_p],V),"pa_context_connect":([V,C.c_char_p,I,V],I),"pa_context_get_state":([V],I),"pa_context_disconnect":([V],None),"pa_context_unref":([V],None),"pa_stream_new":([V,C.c_char_p,P(Spec),V],V),"pa_stream_connect_record":([V,C.c_char_p,P(Attr),I],I),"pa_stream_get_state":([V],I),"pa_stream_get_device_name":([V],C.c_char_p),"pa_stream_get_sample_spec":([V],P(Spec)),"pa_stream_get_channel_map":([V],P(ChannelMap)),"pa_stream_get_latency":([V,P(U64),P(I)],I),"pa_stream_get_timing_info":([V],P(Timing)),"pa_stream_update_timing_info":([V,V,V],V),"pa_operation_unref":([V],None),"pa_stream_readable_size":([V],Z),"pa_stream_peek":([V,P(V),P(Z)],I),"pa_stream_drop":([V],I),"pa_stream_disconnect":([V],I),"pa_stream_unref":([V],None)}
    for name,(args,ret) in defs.items():
        f=getattr(l,name);f.argtypes=args;f.restype=ret
    return l
def capture(device,metadata_seconds=0):
    if not re.fullmatch(r"bluez_output\.[A-Za-z0-9_.:-]+\.monitor",device):raise ValueError("exact physical Bluetooth monitor required")
    l=lib();ml=l.pa_mainloop_new();ctx=stream=None;dummy=I()
    if not ml:raise RuntimeError("Pulse mainloop failed")
    try:
        ctx=l.pa_context_new(l.pa_mainloop_get_api(ml),b"Housebot physical output reference")
        if not ctx or l.pa_context_connect(ctx,None,0,None)<0:raise RuntimeError("Pulse context failed")
        deadline=time.monotonic()+8
        def pump():
            if l.pa_mainloop_iterate(ml,0,C.byref(dummy))<0:raise RuntimeError("Pulse mainloop terminated")
        while l.pa_context_get_state(ctx)!=4:
            if l.pa_context_get_state(ctx) in (5,6) or time.monotonic()>deadline:raise RuntimeError("Pulse context unavailable")
            pump();time.sleep(.002)
        spec=Spec(3,RATE,2);d=0xffffffff;attrs=Attr(d,d,d,d,1280*FRAME_BYTES)
        channel_map=ChannelMap();channel_map.channels=2;channel_map.map[0]=1;channel_map.map[1]=2 # PA_CHANNEL_POSITION_FRONT_LEFT/RIGHT
        stream=l.pa_stream_new(ctx,b"Housebot actual speaker monitor",C.byref(spec),C.cast(C.byref(channel_map),V))
        # Interpolate + auto timing + stay on exact source. Do not adjust the hardware latency.
        if not stream or l.pa_stream_connect_record(stream,device.encode(),C.byref(attrs),0x0002|0x0008|0x0200)<0:raise RuntimeError("Pulse monitor failed")
        while l.pa_stream_get_state(stream)!=2:
            if l.pa_stream_get_state(stream) in (3,4) or time.monotonic()>deadline:raise RuntimeError("Pulse monitor unavailable")
            pump();time.sleep(.002)
        if l.pa_stream_get_device_name(stream)!=device.encode():raise RuntimeError("physical monitor identity changed")
        def verify_format():
            ss=l.pa_stream_get_sample_spec(stream);cm=l.pa_stream_get_channel_map(stream)
            if not ss or not cm or (ss.contents.format,ss.contents.rate,ss.contents.channels)!=(3,RATE,2) or cm.contents.channels!=2 or list(cm.contents.map[:2])!=[1,2]:raise RuntimeError("negotiated stereo monitor format changed")
        verify_format()
        out=sys.stdout.buffer;out.write((json.dumps({"type":"rain-physical-monitor-stereo-timed","endpointUid":device,"rate":RATE,"channels":2,"channelMap":["front-left","front-right"],"format":"s16le","packet":"<QQIIqIIqq","clockBasis":"Rain monotonic signed Pulse monitor latency estimate; not a hardware emission timestamp"})+"\n").encode());out.flush()
        index=0;prev=None;hole=True;next_timing=0.;stop=time.monotonic()+metadata_seconds if metadata_seconds else None
        while l.pa_stream_get_state(stream)==2 and (stop is None or time.monotonic()<stop):
            pump()
            if time.monotonic()>=next_timing:
                o=l.pa_stream_update_timing_info(stream,None,None)
                if o:l.pa_operation_unref(o)
                next_timing=time.monotonic()+.10
            if l.pa_stream_get_device_name(stream)!=device.encode():raise RuntimeError("physical monitor identity changed")
            verify_format()
            n=l.pa_stream_readable_size(stream)
            if n==0:time.sleep(.002);continue
            if n==Z(-1).value:raise RuntimeError("monitor read unavailable")
            data=V();size=Z();lat=U64();negative=I()
            a=time.monotonic_ns();ok=l.pa_stream_get_latency(stream,C.byref(lat),C.byref(negative))==0;b=time.monotonic_ns()
            info=l.pa_stream_get_timing_info(stream);wall=time.time_ns()
            if l.pa_stream_peek(stream,C.byref(data),C.byref(size))<0:raise RuntimeError("monitor peek failed")
            if not size.value:continue
            if size.value%FRAME_BYTES or size.value>RATE*FRAME_BYTES*2:raise RuntimeError("monitor frame invalid")
            n=size.value//FRAME_BYTES
            if not data:
                index+=n;hole=True;prev=None;l.pa_stream_drop(stream);continue
            payload=None if metadata_seconds else C.string_at(data,size.value)
            start,signed=signed_anchor(a,b,lat.value,negative.value);age=0xffffffff;ri=wi=-1;valid=False
            if info:
                t=info.contents;age=max(0,min(0xffffffff,(wall-(t.timestamp.tv_sec*1_000_000_000+t.timestamp.tv_usec*1000))//1000));ri=t.read_index;wi=t.write_index
                valid=ok and bool(t.synchronized_clocks) and not(t.read_index_corrupt or t.write_index_corrupt) and age<250000 and b-a<2_000_000 and abs(signed)<2_000_000
            discontinuity=hole or (valid and prev is not None and abs(start-prev)>15_000_000)
            if metadata_seconds:
                out.write((json.dumps({"startNs":start if valid else None,"sampleIndex":index,"frames":n,"valid":valid,"discontinuity":discontinuity,"signedLatencyUs":signed,"timingAgeUs":age,"querySpanNs":b-a,"readIndex":ri,"writeIndex":wi})+"\n").encode())
            else:out.write(PACKET.pack(start if valid and start>0 else 0,index,n,(1 if valid else 0)|(2 if discontinuity else 0),signed,age,min(0xffffffff,b-a),ri,wi)+payload)
            out.flush()
            prev=start+round(n*1e9/RATE) if valid else None;hole=False;index+=n
            if l.pa_stream_drop(stream)<0:raise RuntimeError("monitor drop failed")
    finally:
        if stream:l.pa_stream_disconnect(stream);l.pa_stream_unref(stream)
        if ctx:l.pa_context_disconnect(ctx);l.pa_context_unref(ctx)
        l.pa_mainloop_free(ml)
def main():
    a=argparse.ArgumentParser();a.add_argument("--self-test",action="store_true");a.add_argument("--capture",action="store_true");a.add_argument("--device");a.add_argument("--metadata-seconds",type=int,default=0);o=a.parse_args()
    if o.self_test:
        assert signed_anchor(1_000_000_000,1_002_000_000,50_000,0)==(951_000_000,50_000)
        assert signed_anchor(1_000_000_000,1_002_000_000,50_000,1)==(1_051_000_000,-50_000)
        assert PACKET.unpack(PACKET.pack(1,2,3,1,-500,40,100,10,20))[4]==-500
        print("signed monitor timestamp, negative-latency and packet arithmetic pass; no capture")
    elif o.capture and o.device and 0<=o.metadata_seconds<=15:capture(o.device,o.metadata_seconds)
    else:a.error("explicit approved --capture with exact physical monitor or --self-test")
if __name__=="__main__":main()

