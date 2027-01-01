"""Run at most one diagnostic phase only under sustained spare capacity; no scheduler install.
Stops its own process tree if existing live feed/registration/CPU deteriorates.
"""
import os,sys,time,json,subprocess,argparse
from pathlib import Path
ROOT=Path(__file__).parent;STATE=ROOT.parents[1]/"state"
def health():
 try:
  p=json.loads((STATE/"perception-health.json").read_text(encoding="utf-8-sig"));s=json.loads((STATE/"camera-calibration-status.json").read_text(encoding="utf-8-sig"))
  from datetime import datetime
  age=time.time()-datetime.fromisoformat(p["at"]).timestamp()
  active=[(k,v) for k,v in s["sources"].items() if k in p["sources"]]
  ok=bool(active) and age<5 and p["cpu"]["utilizationPct"]<80 and p["ram"]["availableMiB"]>=1800 and all(v.get("validCameraGeometry") is True and p["sources"][k].get("feedFresh") is True for k,v in active)
  return ok,{"cpu":p["cpu"]["utilizationPct"],"ramMiB":p["ram"]["availableMiB"],"healthAgeSec":age,"cameraGuards":{k:bool(v.get("validCameraGeometry")) for k,v in active},"feeds":{k:bool(p["sources"][k].get("feedFresh")) for k,v in active}}
 except (KeyError,ValueError,OSError):return False,{"status":"health-unavailable"}
def main():
 a=argparse.ArgumentParser();a.add_argument("--source");a.add_argument("--transport");a=a.parse_args()
 samples=[]
 for i in range(3):
  ok,report=health();samples.append(report)
  if not ok:print(json.dumps({"state":"deferred-unhealthy","samples":samples}));return
  if i<2:time.sleep(3)
 cmd=[sys.executable,str(ROOT/"offline_camera_calibration_queue.py"),"--child"]
 if a.source:cmd.extend(["--source",a.source])
 if a.transport:cmd.extend(["--transport",a.transport])
 proc=subprocess.Popen(cmd,creationflags=(0x08000000|0x4000) if os.name=="nt" else 0)
 # Guard loss immediately aborts this isolated job; two >85% samples stop CPU oversubscription.
 high=0
 while proc.poll() is None:
  ok,report=health()
  if report.get("cpu",100)>85:high+=1
  else:high=0
  if high>=2 or not report.get("cameraGuards") or not all(report["cameraGuards"].values()) or not all(report.get("feeds",{}).values()):
   if os.name=="nt":subprocess.run(["taskkill","/PID",str(proc.pid),"/T","/F"],capture_output=True)
   else:proc.terminate()
   proc.wait(timeout=15);print(json.dumps({"state":"stopped-own-diagnostic-health-guard","health":report}));return
  time.sleep(2)
 print(json.dumps({"state":"one-phase-exited","exitCode":proc.returncode,"after":health()[1]}))
if __name__=="__main__":main()

