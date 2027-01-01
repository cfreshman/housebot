"""Privacy-preserving numeric health: no frames, transcripts, commandlines, or secrets."""
import argparse,datetime as dt,json,os,pathlib,platform,subprocess,time,ctypes
from ctypes import wintypes
import sys,re
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent/"world"))
from camera_validity import current_validity
sys.path.append(str(pathlib.Path(__file__).resolve().parent.parent/"perception"))
from sample_freshness import freshness as camera_sample_freshness
DEFAULT_SOURCES=("kitchen","living")
def stamp(x):
    if type(x) in (int,float):return float(x)
    try:return dt.datetime.fromisoformat(x.replace("Z","+00:00")).timestamp()
    except (ValueError,TypeError,AttributeError):return None
def age(now,x):
    t=stamp(x);return round((now-t)*1000,1) if t is not None else None
def read_json(path):
    try:return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError,ValueError):return {}
def n(v):return v if type(v) in (int,float) else None
def memory():
    try:
        import psutil
        v=psutil.virtual_memory();return {"totalMiB":round(v.total/2**20),"availableMiB":round(v.available/2**20)}
    except ImportError:pass
    if os.name=="nt":
        class M(ctypes.Structure):
            _fields_=[("dwLength",wintypes.DWORD),("dwMemoryLoad",wintypes.DWORD)]+[(k,ctypes.c_ulonglong) for k in ("ullTotalPhys","ullAvailPhys","ullTotalPageFile","ullAvailPageFile","ullTotalVirtual","ullAvailVirtual","ullAvailExtendedVirtual")]
        m=M();m.dwLength=ctypes.sizeof(m)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):return {"totalMiB":round(m.ullTotalPhys/2**20),"availableMiB":round(m.ullAvailPhys/2**20)}
    elif platform.system()=="Linux":
        try:
            d={l.split(":")[0]:int(l.split()[1]) for l in pathlib.Path("/proc/meminfo").read_text().splitlines() if l.startswith(("MemTotal:","MemAvailable:"))};return {"totalMiB":round(d["MemTotal"]/1024),"availableMiB":round(d["MemAvailable"]/1024)}
        except (OSError,ValueError,KeyError):pass
    return {"totalMiB":None,"availableMiB":None}
def cpu_times():
    if os.name=="nt":
        a,b,c=(wintypes.FILETIME() for _ in range(3))
        if ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(a),ctypes.byref(b),ctypes.byref(c)):
            t=lambda x:(x.dwHighDateTime<<32)+x.dwLowDateTime
            return t(a),t(b)+t(c)
    elif platform.system()=="Linux":
        try:
            p=list(map(int,pathlib.Path("/proc/stat").read_text().splitlines()[0].split()[1:]));return p[3]+p[4],sum(p[:8])
        except (OSError,ValueError,IndexError):pass
    return None
def cpu_percent(old,new):
    if old and new and new[1]>old[1]:return round(100*(1-(new[0]-old[0])/(new[1]-old[1])),1)
    return None
def gpu():
    try:
        kwargs={"capture_output":True,"text":True,"timeout":1.5,"check":True}
        if os.name=="nt":kwargs["creationflags"]=subprocess.CREATE_NO_WINDOW
        # Start is a conservative lower bound. A query already in flight at
        # a model change cannot certify the GPU state after that change.
        started_ns=time.monotonic_ns()
        started_at=dt.datetime.now(dt.timezone.utc).isoformat()
        text=subprocess.run(["nvidia-smi","--query-gpu=memory.total,memory.used,memory.free,utilization.gpu,temperature.gpu","--format=csv,noheader,nounits"],**kwargs).stdout
        rows=[]
        for row in text.strip().splitlines():
            total,used,free,util,temp=[int(x.strip()) for x in row.split(",")]
            # Total minus used includes driver-reserved framebuffer memory.
            # Use the available counter from the same device and the same query.
            rows.append(dict(totalMiB=total,usedMiB=used,freeMiB=free,utilizationPct=util,temperatureC=temp))
        if rows:return {**rows[0],"devices":rows,"sampleStartedAt":started_at,"sampleStartedMonotonicNs":started_ns}
    except (OSError,ValueError,subprocess.SubprocessError):pass
    return {"freeMiB":None,"backend":"unmeasured"}

class TransitionCapacity:
    """One admission or readiness boundary, with no shared cache writes."""
    def __init__(self, after):
        self.after=after
        self.after_ns=time.monotonic_ns()
        self.last_refresh=None

    def _fresh(self, reading):
        at=stamp(reading.get("sampleStartedAt"))
        ns=reading.get("sampleStartedMonotonicNs")
        return (at is not None and self.after<=at<=time.time() and
                type(ns) is int and self.after_ns<=ns<=time.monotonic_ns())

    def cached(self, report, ram, vram, *, require_new_report=True):
        """False declines this poll. None asks for a fresh numeric GPU sample."""
        published=stamp(report.get("at"))
        available=n((report.get("ram") or {}).get("availableMiB"))
        if (published is None or (require_new_report and published<self.after)
                or available is None or not available>=ram):
            return False
        reading=report.get("gpu") or {}
        free=n(reading.get("freeMiB"))
        if free is None:
            return False
        if self._fresh(reading):
            return free>=vram
        # A legacy publisher has no GPU clock. Never use the report's own
        # timestamp to certify its cached value. Probe once per publication.
        return False if self.last_refresh==published else None

    def enough(self, report, ram, vram, *, require_new_report=True):
        cached=self.cached(report,ram,vram,require_new_report=require_new_report)
        if cached is not None:
            return cached
        self.last_refresh=stamp(report["at"])
        reading=gpu()
        free=n(reading.get("freeMiB"))
        return free is not None and self._fresh(reading) and free>=vram

def camera_status(state,s,now,pose_age,pose_fresh):
    """Separate the camera recovery input from the annotated inference output.
    Keep feedFresh and feedAgeMs bound to feeds/ for the existing model gates.
    """
    raw=read_json(state/"segmentation-input"/(s+".json"))
    ms=None;elapsed=None
    if isinstance(raw,dict) and raw.get("source")==s and re.fullmatch("[0-9a-f]{64}",str(raw.get("sha256",""))):
        t=stamp(raw.get("observedAt"))
        if t is not None and now-t>=-.5:
            elapsed=camera_sample_freshness(max(0.,(now-t)*1000),raw,read_json(state/("camera-clock-"+s+".json")),2500)
            ms=round(elapsed,1)
    return {"feedKind":"annotated-pose-output","poseOutputAgeMs":pose_age,"poseOutputFresh":pose_fresh,
            "rawCameraAgeMs":ms,"rawCameraFresh":elapsed is not None and elapsed<=2500,
            "rawCameraSource":"segmentation-input","poseInferenceSuspended":raw.get("perceptionSuspended") if ms is not None else None}

def health(state,now=None,sources=DEFAULT_SOURCES):
    now=time.time() if now is None else now;state=pathlib.Path(state);rows={}
    gd=read_json(state/"camera-registration-validity.json")
    for s in sources:
        f=read_json(state/"feeds"/(s+".json"));g=read_json(state/"segmentation"/(s+".json"));m=read_json(state/"calibration"/(s+"-motion-state.json"))
        fa=age(now,f.get("observedAt"));ga=age(now,g.get("frameTimestamp"));ma=age(now,m.get("observedAt"))
        validity=current_validity(state,s,now,guarddoc=gd)
        rows[s]={"feedAgeMs":fa,"feedFresh":fa is not None and -500<=fa<=2500,"receiverQueueAgeMs":n(f.get("receiverQueueAgeMs")),"segmentationAgeMs":ga,"segmentationRoundtripMs":n(g.get("roundtripMs")),"segmentationInferenceMs":n(g.get("elapsedMs")),"motionAgeMs":ma,"backgroundMotionStable":m.get("status")=="stable" and not m.get("needsRelocalization"),"registrationStable":validity["validForWorldGeometry"],"registrationValidity":validity}
        rows[s].update(camera_status(state,s,now,fa,rows[s]["feedFresh"]))
    w=read_json(state/"zone-world-state.json");wa=age(now,w.get("asOf"))
    a=read_json(state/"audio-events.json"); aa=age(now,a.get("observedAt")); return {"at":dt.datetime.fromtimestamp(now,dt.timezone.utc).isoformat(),"sources":rows,"world":{"ageMs":wa,"fresh":w.get("worldEvidenceFresh") is True and wa is not None and -500<=wa<=2000},"audio":{"ageMs":aa,"fresh":aa is not None and -500<=aa<=2000,"sampleAgeMs":n(a.get("sampleAgeMs")),"inferenceMs":n(a.get("inferenceMs"))}}
def write_atomic(path,value):
    temp=path.with_name(path.name+"."+str(os.getpid())+".tmp")
    try:
        temp.write_text(json.dumps(value,separators=(",",":")),encoding="utf8")
        for _ in range(5):
            try:os.replace(temp,path);return True
            except PermissionError:time.sleep(.012)
        return False
    except OSError:return False
    finally:
        try:temp.unlink(missing_ok=True)
        except OSError:pass
def main():
    p=argparse.ArgumentParser();p.add_argument("--state",required=True,type=pathlib.Path);p.add_argument("--source",action="append");p.add_argument("--watch",type=float,default=0);p.add_argument("--output",type=pathlib.Path);a=p.parse_args()
    previous=cpu_times();time.sleep(.25);next_gpu=0;gr={}
    while True:
        at=time.monotonic()
        if at>=next_gpu:gr=gpu();next_gpu=at+5
        current=cpu_times();v=health(a.state,sources=a.source or DEFAULT_SOURCES);v.update(ram=memory(),cpu={"logical":os.cpu_count(),"utilizationPct":cpu_percent(previous,current)},gpu=gr);previous=current
        if a.output:write_atomic(a.output,v)
        if not a.watch:print(json.dumps(v));return
        time.sleep(max(.1,a.watch-(time.monotonic()-at)))
if __name__=="__main__":main()


