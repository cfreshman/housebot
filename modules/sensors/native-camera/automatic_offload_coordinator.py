"""One scheduled cheap coordinator phase; heavy matching on enrolled local worker."""
import argparse,sys,json,time,hashlib,zipfile,uuid,subprocess,os
from pathlib import Path
ROOT=Path(__file__).parent;STATE=ROOT.parents[1]/"state";BUNDLES=ROOT/"offload-bundles"
sys.path.insert(0,str(STATE.parent/"src/housebot/world"));sys.path.insert(0,str(STATE.parent/"research/question-loop-stage"))
from camera_registration_runtime import Runtime,good,read,jsonatom
from browser_sensor_registry import sources
from external_camera_ring import latest
from automatic_calibration_transport import serve,sha
CHECK=ROOT/"automatic-calibration-checkpoint.json"
def load_query(path):
 with zipfile.ZipFile(path) as z:
  q=json.loads(z.read("manifest.json"))["queries"][0];b=z.read(q["file"])
  assert sha(b)==q["sha256"];return q,b
def ranked_query_change(q,m):
 # Only invalidate a stale query, never a calibrated camera or reference bank.
 if q.get("sourceId")!=m.get("source") or not q.get("sha256") or not m.get("sha256") or q["sha256"]==m["sha256"]:return None
 a=(q.get("width"),q.get("height"));b=(m.get("width"),m.get("height"))
 if all(type(x) is int and x>0 for x in (*a,*b)) and a!=b:return "negotiated-raster-changed"
 old=(q.get("captureClock") or {}).get("streamEpoch");new=(m.get("captureClock") or {}).get("streamEpoch")
 if isinstance(old,str) and isinstance(new,str) and old and new and old!=new:return "capture-stream-epoch-changed"
 return None
def invoke(name,*args):
 env=dict(os.environ,OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1",MKL_NUM_THREADS="1")
 p=subprocess.run([sys.executable,str(ROOT/name),*map(str,args)],capture_output=True,text=True,timeout=40,env=env,creationflags=0x08004000)
 if p.returncode:raise ValueError("calibration helper not successful")
 return json.loads(p.stdout.strip().splitlines()[-1])
def main():
 p=argparse.ArgumentParser();p.add_argument("--dry-run",action="store_true");a=p.parse_args()
 r=Runtime(STATE);doc=read(STATE/"camera-calibration-status.json");check=read(CHECK);items=check.setdefault("sources",{});mappath=STATE/"calibration/reference-display-transform.json";mapsha=sha(mappath.read_bytes())
 # Round-robin by last job launch, don't retry unchanged exhausted views.
 pool=[];deferred=[]
 for rec in sources(STATE,"camera"):
  s=rec["id"];st=doc.get("sources",{}).get(s,{})
  if st.get("validCameraGeometry") is True:continue
  # Existing initial source or exact same common motion authority re-localize request.
  reg=read(STATE/"calibration"/f"{s}-registration.json")
  if reg and not st.get("relocalizeRequested"):continue
  now=latest(s,age=2.5)
  if not now:continue
  _,meta,body=now
  old=items.get(s,{})
  if float(old.get("retryAfter",0))>time.time():continue
  if old.get("queryBundle") and old.get("mapFrameSha256")==mapsha:
   try:
    q,b=load_query(BUNDLES/old["queryBundle"])
    if q.get("sourceId")!=s or meta.get("source")!=s:
     deferred.append({"sourceId":s,"state":"deferred-reference-query-continuity","nativeStatus":"source-mismatch"});continue
    change=ranked_query_change(q,meta) if not reg and old.get("state")=="ranked" else None
    same={} if change else r.compare(r.feature(b),r.feature(body))
   except (OSError,ValueError,KeyError):same={};change=None
   if change:
    # The current native rank no longer describes the negotiated query raster/epoch.
    # Existing create_fresh_query_bundle verifies two advancing distinct frames.
    old={"selectionReason":change}
   elif same.get("status")=="stable" and same.get("coverageCells",0)>=5:
    if old.get("state")=="accepted":continue
    if old.get("state")=="exhausted":
     if old.get("expandedOnce") or len(old.get("attempts",[]))<3:continue
     old["expandedPending"]=True
   else:
    if same.get("status")!="moved" and not st.get("relocalizeRequested"):
     deferred.append({"sourceId":s,"state":"deferred-reference-query-continuity","nativeStatus":same.get("status","comparison-unavailable"),"matches":same.get("matches"),"coverageCells":same.get("coverageCells")});continue
    old={}
  else:old={}
  pool.append((float(old.get("lastLaunch",0)),s,reg,old))
 refinement=False
 if not pool:
  # Optional one-shot refinement proposals are separate from accepted calibration.
  # Never preempt pending initial/moved cameras or publish a refinement automatically.
  refs=read(ROOT/"automatic-calibration-refinements.json").get("requests",[])
  refstate=check.setdefault("refinements",{})
  for req in refs:
   s=req["sourceId"];reg=read(STATE/"calibration"/f"{s}-registration.json");st=doc.get("sources",{}).get(s,{})
   if not reg or reg.get("registeredAt")!=req["generation"] or st.get("validCameraGeometry") is not True or not latest(s,age=2.5):continue
   key=req["sourceId"]+":"+req["generation"]+":"+str(req["scanView"])
   old=refstate.get(key,{"ranked":[req["scanView"]],"attempts":[]})
   if old.get("state") in ("refinement-recorded","exhausted") or float(old.get("retryAfter",0))>time.time():continue
   pool=[(0,s,reg,old)];items=refstate;refinement=True;refinementKey=key;break
 if not pool:
  # Keep the existing camera job ordering. A completed room scan can use the
  # same enrolled coordinator when no camera calibration is pending.
  from native_enrolled_jobs import dispatch_pending
  room=dispatch_pending(STATE,serve,dry_run=a.dry_run)
  print(json.dumps(room or {"state":"no-fresh-initial-or-moved-source","deferredSources":deferred}));return
 _,s,reg,old=min(pool,key=lambda z:z[0])
 itemkey=refinementKey if refinement else s
 if old.get("state")=="candidate-await-fresh-witness":
  if a.dry_run:print(json.dumps({"state":"would-retry-current-witness","sourceId":s}));return
  try:
   args=["--candidate",old["candidateReceipt"],"--bundle",old["queryBundle"],"--publish"]
   if reg:args.extend(["--replace-generation",reg["registeredAt"]])
   x=invoke("publish_initial_camera.py",*args);old.update(state="accepted",acceptedAt=time.time(),lastReceipt=x["state"])
  except (ValueError,subprocess.TimeoutExpired):old.update(retryAfter=time.time()+180)
  items[itemkey]=old;jsonatom(CHECK,check);print(json.dumps({"sourceId":s,"state":old["state"]}));return
 phase="retrieve" if old.get("expandedPending") else "pair" if old.get("ranked") else "retrieve"
 remain=[i for i in old.get("ranked",[]) if i not in old.get("attempts",[])]
 if phase=="pair" and not remain:
  if not a.dry_run:old["state"]="exhausted";items[itemkey]=old;jsonatom(CHECK,check)
  print(json.dumps({"state":"bounded-reference-exhausted","sourceId":s}));return
 if a.dry_run:print(json.dumps({"state":"would-dispatch","sourceId":s,"phase":phase,"nextReference":remain[0] if remain else None}));return
 # Preserve latest actual frame and full native capture receipt for each job; old evidence only for same-view comparison.
 qjob=invoke("create_fresh_query_bundle.py",s)
 if qjob.get("state")!="bundle-ready":print(json.dumps(qjob));return
 qpath=Path(qjob["bundle"]);q,_=load_query(qpath);assert q["sourceId"]==s and q["sha256"]==qjob["query"]["sha256"]
 m={"jobId":uuid.uuid4().hex,"phase":phase,"sourceId":s,"mapFrameSha256":mapsha,"frameSha256":q["sha256"],"query":sha(qpath.read_bytes())}
 depth=None
 if old.get("expandedPending"):
  m.update(retrievalMode="reciprocal-root-sift-geometric-all-refs",excludeViews=old.get("attempts",[]))
 if phase=="pair":
  view=remain[0]
  try:
   dp=invoke("create_localization_depth_bundle.py",view);depth=Path(dp["bundle"])
  except (ValueError,subprocess.TimeoutExpired):
   old.setdefault("attempts",[]).append(view);items[itemkey]=old;jsonatom(CHECK,check);return
  with zipfile.ZipFile(depth) as z:dm=json.loads(z.read("manifest.json"))
  assert dm["mapFrameSha256"]==mapsha and dm["scanView"]==view
  m.update(depth=sha(depth.read_bytes()),scanView=view,referenceSha256=dm["referenceSha256"],depthSha256=dm["depthSha256"])
 bundle=BUNDLES/f"auto-{m['jobId']}.zip"
 with zipfile.ZipFile(bundle,"w",compression=zipfile.ZIP_STORED) as z:
  z.write(qpath,"query-bundle.zip")
  if depth:z.write(depth,"depth-bundle.zip")
  z.writestr("manifest.json",json.dumps(m,separators=(",",":"),allow_nan=False))
 old.update(lastLaunch=time.time(),queryBundle=qpath.name,mapFrameSha256=mapsha,state="dispatching",jobId=m["jobId"],registrationGeneration=reg.get("registeredAt"));items[itemkey]=old;jsonatom(CHECK,check)
 packet=serve(bundle)
 if not packet:old.update(state="waiting-worker",retryAfter=time.time()+300);jsonatom(CHECK,check);return
 result=packet["result"];receipt=ROOT/f"auto-{m['jobId']}.result.json";jsonatom(receipt,result)
 if result.get("state")=="deferred-resource-or-worker-failure":old.update(state="deferred-worker-resources",retryAfter=time.time()+300)
 elif phase=="retrieve":
  if old.get("expandedPending"):
   old.update(expandedOnce=True,expandedPending=False,priorAttempts=old.get("attempts",[]),retrievalMode=result.get("retrievalMode"))
   assert not set(old["priorAttempts"])&{x["scanView"] for x in result["results"][0]["rankedDepthSupportedReferences"]}
  old.update(state="ranked",ranked=[x["scanView"] for x in result["results"][0]["rankedDepthSupportedReferences"]],attempts=[])
 else:
  old.setdefault("attempts",[]).append(view)
  if result.get("hypothesis",{}).get("independentGeometryVerified") is True:
   t,h=result["train"],result["heldout"];metrics=dict(heldoutBeforePnP=True,registered_points=t["inliers"],heldout=h["inliers"],heldoutMatches=h["total"],trainingCoverageCells=t["cells"],heldoutCoverageCells=h["cells"],trainingMedianReprojectionPx=t["median"],median_reprojection_px=h["median"],p90_reprojection_px=h["p90"])
   if good(metrics) and not refinement:
    old.update(state="candidate-await-fresh-witness",candidateReceipt=receipt.name)
    try:
     args=["--candidate",receipt.name,"--bundle",qpath.name,"--publish"]
     if reg:args.extend(["--replace-generation",reg["registeredAt"]])
     x=invoke("publish_initial_camera.py",*args);old.update(state="accepted",acceptedAt=time.time(),lastReceipt=x["state"])
    except (ValueError,subprocess.TimeoutExpired):old["state"]="candidate-await-fresh-witness"
   else:old["state"]="next-reference"
  else:old["state"]="next-reference"
  if refinement:old.update(state="refinement-recorded",candidateReceipt=receipt.name)
 items[itemkey]=old;jsonatom(CHECK,check);print(json.dumps({"sourceId":s,"phase":phase,"state":old["state"],"jobId":m["jobId"]}))
if __name__=="__main__":main()

