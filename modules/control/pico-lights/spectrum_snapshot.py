"""Latest-only numeric light frame, no audio bytes or device accesses."""
import json,math,os,pathlib,stat,tempfile,time
class LatestSpectrum:
    def __init__(self,mode,path=None):
        if mode not in ("volume","centroid"):raise ValueError("invalid mode")
        self.mode=mode
        self.path=pathlib.Path(path) if path is not None else pathlib.Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")/"th-spectrum"/"latest.json"
        self.seq=0
    def publish(self,values,active=True,visual_rms=None,visual_centroid=None):
        if type(active) is not bool or not isinstance(values,(list,tuple)) or len(values)!=6 or any(type(v) is not int or not 0<=v<=100 for v in values):raise ValueError("invalid numeric frame")
        d=self.path.parent
        try:
            d.mkdir(mode=0o700,parents=True,exist_ok=True)
            info=d.lstat()
            if not stat.S_ISDIR(info.st_mode) or (hasattr(os,"getuid") and info.st_uid!=os.getuid()) or (os.name!="nt" and info.st_mode & 0o077):return False
            self.seq=max(self.seq+1,time.monotonic_ns()//1000)
            obj={"version":1,"seq":self.seq,"atMs":time.time_ns()//1000000,
                 "bands":[v/100 for v in values],"mode":self.mode,"active":active}
            if type(visual_rms) in (float,int) and math.isfinite(visual_rms) and 0<=visual_rms<=1:
                visual={"rms":visual_rms}
                if type(visual_centroid) in (float,int) and math.isfinite(visual_centroid) and 0<=visual_centroid<=5:visual["centroid"]=visual_centroid
                obj["visual"]=visual
            fd,tmp=tempfile.mkstemp(prefix=".frame-",dir=d)
            try:
                with os.fdopen(fd,"w") as f:json.dump(obj,f,separators=(",",":"))
                os.replace(tmp,self.path)
            finally:
                if os.path.exists(tmp):os.unlink(tmp)
            return True
        except OSError:
            # A display snapshot failure must never interrupt the real lights.
            return False
    def close(self):return self.publish([0]*6,False)
