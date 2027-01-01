"""Windows group origin over an explicitly enrolled source-only render endpoint.

No route/default/mute changes, no driver installation, no physical capture.
A separate user-approved driver/Windows Sound setting creates the virtual sink.
The existing native WASAPI capture reports real device positions and native QPC.
"""
import argparse, json, math, pathlib, struct, subprocess, sys, threading, time
from array import array
PACKET=struct.Struct("<QQII")
GROUP=struct.Struct("<QII")
ROLES=frozenset(("console","multimedia","communications"))
NEW_WINDOW=getattr(subprocess,"CREATE_NO_WINDOW",0)
def verify_route(outputs,source,physical,expected_label):
    if not source or not physical or source.casefold()==physical.casefold():
        raise ValueError("source-only UID must differ from physical render UID")
    by_uid={str(x.get("uid","")).casefold():x for x in outputs}
    origin=by_uid.get(source.casefold());speaker=by_uid.get(physical.casefold())
    if origin is None or speaker is None:raise RuntimeError("enrolled source or physical device unavailable")
    # Enrollment records the actual specifically authorized virtual sink identity.
    # Do not infer a virtual device based on its generic label or fallback to default.
    if origin.get("name")!=expected_label:raise RuntimeError("enrolled virtual source identity changed")
    if origin.get("channels")!=2 or not 8000<=origin.get("nominalRate",0)<=192000:
        raise RuntimeError("source must be in a stereo Windows mix format")
    if not ROLES.issubset(origin.get("defaultRoles",[])):raise RuntimeError("source is not Windows default for all three playback roles")
    if set(speaker.get("defaultRoles",[]))&ROLES:raise RuntimeError("physical output remains a Windows default")
    return {"sourceUid":origin["uid"],"sourceLabel":origin["name"],"physicalUid":speaker["uid"],
            "nativeRate":origin["nominalRate"],"channels":origin["channels"],
            "defaultRoles":origin["defaultRoles"],"selection":"owner-enrolled source-only sink; physical renderer excluded"}
def discover(renderer,run=subprocess.check_output):
    return json.loads(run([renderer,"discover"],timeout=5,creationflags=NEW_WINDOW))
def exact_read(stream,n):
    data=bytearray()
    while len(data)<n:
        block=stream.read(n-len(data))
        if not block:raise EOFError("origin capture ended")
        data.extend(block)
    return bytes(data)
def native_header(line,source,rate):
    if len(line)>4096:raise ValueError("native header too large")
    h=json.loads(line)
    if h.get("type")!="physical-playback-pcm" or h.get("source")!="wasapi-loopback" or str(h.get("endpointUid")).casefold()!=source.casefold() or h.get("format")!="f32le" or h.get("channels")!=2 or h.get("rate")!=rate:
        raise ValueError("exact virtual WASAPI capture format mismatch")
    return {"type":"origin-stereo-pcm","format":"f32le","channels":2,"rate":rate,
            "sourceEndpointUid":source,"clockBasis":"original source virtual endpoint WASAPI QPC 100ns timestamps, not acoustic output",
            "packet":"u64 QPC ns,u32 frames,u32reserved,f32le stereo"}
def blocks(stream,rate):
    previous=None
    while True:
        header=stream.read(PACKET.size)
        if not header:return
        if len(header)!=PACKET.size:header+=exact_read(stream,PACKET.size-len(header))
        position,qpc,frames,flags=PACKET.unpack(header)
        if not 0<frames<=rate*2:raise ValueError("invalid source packet frame count")
        data=exact_read(stream,frames*8)
        # Timestamp error flag is explicitly not usable. Preserve evidence gap,
        # never invent time or inject synthetic samples into the source mix.
        if flags&4 or not qpc:continue
        values=array("f");values.frombytes(data)
        if sys.byteorder!="little":values.byteswap()
        if not all(math.isfinite(x) for x in values):raise ValueError("nonfinite source sample")
        if previous is not None and position<previous[0]:raise ValueError("source device clock reset; new origin epoch required")
        ns=qpc*100
        if previous is not None and ns<previous[1]:raise ValueError("source QPC regressed")
        # Native packet QPC belongs to its first frame; splitting retains exact
        # integer relative sample time. No rate conversion here: mixer accepts native rate.
        for i in range(0,frames,4096):
            n=min(4096,frames-i);stamp=ns+round(i*1e9/rate)
            yield GROUP.pack(stamp,n,0)+data[i*8:(i+n)*8]
        previous=(position+frames,ns)
def own_child_job(child):
    # Windows job kill-on-close prevents an orphaned native capture if the
    # endpoint supervisor terminates this Python adapter during route teardown.
    if sys.platform!="win32":return None
    import ctypes as c
    from ctypes import wintypes as w
    class Basic(c.Structure):
        _fields_=[("PerProcessUserTimeLimit",c.c_longlong),("PerJobUserTimeLimit",c.c_longlong),("LimitFlags",w.DWORD),
                  ("MinimumWorkingSetSize",c.c_size_t),("MaximumWorkingSetSize",c.c_size_t),("ActiveProcessLimit",w.DWORD),
                  ("Affinity",c.c_size_t),("PriorityClass",w.DWORD),("SchedulingClass",w.DWORD)]
    class Io(c.Structure):
        _fields_=[(x,c.c_ulonglong) for x in ("ReadOperationCount","WriteOperationCount","OtherOperationCount","ReadTransferCount","WriteTransferCount","OtherTransferCount")]
    class Extended(c.Structure):
        _fields_=[("BasicLimitInformation",Basic),("IoInfo",Io),("ProcessMemoryLimit",c.c_size_t),("JobMemoryLimit",c.c_size_t),
                  ("PeakProcessMemoryUsed",c.c_size_t),("PeakJobMemoryUsed",c.c_size_t)]
    kernel=c.WinDLL("kernel32",use_last_error=True)
    kernel.CreateJobObjectW.argtypes=[c.c_void_p,w.LPCWSTR];kernel.CreateJobObjectW.restype=w.HANDLE
    kernel.SetInformationJobObject.argtypes=[w.HANDLE,c.c_int,c.c_void_p,w.DWORD];kernel.SetInformationJobObject.restype=w.BOOL
    kernel.AssignProcessToJobObject.argtypes=[w.HANDLE,w.HANDLE];kernel.AssignProcessToJobObject.restype=w.BOOL
    kernel.CloseHandle.argtypes=[w.HANDLE];kernel.CloseHandle.restype=w.BOOL
    job=kernel.CreateJobObjectW(None,None)
    if not job:raise c.WinError(c.get_last_error())
    info=Extended();info.BasicLimitInformation.LimitFlags=0x2000 # KILL_ON_JOB_CLOSE
    if not kernel.SetInformationJobObject(job,9,c.byref(info),c.sizeof(info)) or not kernel.AssignProcessToJobObject(job,int(child._handle)):
        error=c.get_last_error();kernel.CloseHandle(job);raise c.WinError(error)
    return lambda:kernel.CloseHandle(job)
def serve(args,run=subprocess.check_output,popen=subprocess.Popen,out=None):
    out=out or sys.stdout.buffer
    check=lambda:verify_route(discover(args.renderer,run),args.source_uid,args.physical_uid,args.source_label)
    route=check()
    capture=popen([args.capture,"capture","--device-uid",route["sourceUid"]],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=NEW_WINDOW,bufsize=0)
    try:close_job=own_child_job(capture)
    except Exception:
        capture.terminate();capture.wait(timeout=2);raise
    stopped=threading.Event();failed=[]
    def monitor():
        while not stopped.wait(2):
            try:check()
            except Exception as e:
                failed.append(str(e));capture.terminate();return
    watcher=threading.Thread(target=monitor,daemon=True);watcher.start()
    try:
        h=native_header(capture.stdout.readline(4097),route["sourceUid"],route["nativeRate"])
        out.write(json.dumps({**h,"routeVerified":True},separators=(",",":")).encode()+b"\n");out.flush()
        for block in blocks(capture.stdout,h["rate"]):
            if failed:raise RuntimeError(failed[0])
            out.write(block);out.flush()
        if failed:raise RuntimeError(failed[0])
        raise RuntimeError("native origin exited")
    finally:
        stopped.set()
        if capture.poll() is None:
            capture.terminate()
            try:capture.wait(timeout=2)
            except subprocess.TimeoutExpired:capture.kill();capture.wait(timeout=2)
        watcher.join(timeout=2)
        if close_job:close_job()
def main():
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=("probe","origin"))
    for name in ("renderer","capture","source-uid","source-label","physical-uid"):p.add_argument("--"+name,required=True)
    a=p.parse_args()
    if a.action=="probe":print(json.dumps(verify_route(discover(a.renderer),a.source_uid,a.physical_uid,a.source_label)));return
    serve(a)
if __name__=="__main__":main()
