"""Durable offline initial-camera localization queue, diagnostic-only.
No automatic geometry authority writes. No raw image retention: exact frame identity and
numeric hypothesis/evidence only; independent current frame read for each later stage.
"""
import os,sys,time,sqlite3,json,hashlib,argparse
from pathlib import Path
import importlib.util
import numpy as np,cv2
from initial_camera_calibration import STATE,discover
from initial_camera_render import load_room_mesh,rasterize,compare
ROOT=Path(__file__).parent
DB=STATE/"initial-camera-calibration-candidates.sqlite"
def database(path=DB):
 d=sqlite3.connect(path,timeout=2);d.execute("pragma journal_mode=WAL")
 d.execute("create table if not exists attempts(id text primary key,source text not null,stage text not null,at real not null,result text not null)")
 d.execute("create index if not exists attempt_source on attempts(source,stage,at)")
 d.execute("create table if not exists lease(slot integer primary key,owner text not null,expires real not null)")
 d.commit();return d
def acquire(d,owner):
 d.execute("begin immediate");r=d.execute("select owner,expires from lease where slot=1").fetchone()
 if r and r[1]>time.time():d.rollback();return False
 d.execute("insert or replace into lease values(1,?,?)",(owner,time.time()+180));d.commit();return True
def release(d,owner):
 d.execute("delete from lease where slot=1 and owner=?",(owner,));d.commit()
def write(d,source,stage,result):
 # Numeric and provenance only; no raw image, no certificate, no model outputs as bytes.
 raw=json.dumps(result,sort_keys=True,separators=(",",":"),allow_nan=False)
 uid=hashlib.sha256((source+stage+raw).encode()).hexdigest()
 d.execute("insert or ignore into attempts values(?,?,?,?,?)",(uid,source,stage,time.time(),raw));d.commit();return uid
def rows(d,src,stage,cap=30):
 return [(i,json.loads(x)) for i,x in d.execute("select id,result from attempts where source=? and stage=? order by at desc limit ?",(src,stage,cap))]
def candidate_module():
 p=ROOT/"inloc_dense_initial_camera.queue-candidate.py"
 spec=importlib.util.spec_from_file_location("queued_inloc",p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def difference(a,b):
 # Rotation comparison geodesic and candidate center distance in common scan units.
 Ra=cv2.Rodrigues(np.asarray(a["rvec"],float))[0];Rb=cv2.Rodrigues(np.asarray(b["rvec"],float))[0]
 ca=-Ra.T@np.asarray(a["tvec"],float);cb=-Rb.T@np.asarray(b["tvec"],float)
 angle=float(np.degrees(np.arccos(np.clip((np.trace(Ra@Rb.T)-1)/2,-1,1))))
 return {"centerDistanceScanUnits":float(np.linalg.norm(ca-cb)),"rotationDifferenceDegrees":angle,"focalRelativeDifference":abs(a["focalPx"]-b["focalPx"])/max(a["focalPx"],b["focalPx"])}
def run_one(d,rec,row):
 src=rec["id"];at,m,raw=row
 previous=rows(d,src,"match")
 render_rows=rows(d,src,"render")
 checks={x.get("hypothesisAttemptId") for i,x in render_rows}
 accepted=[(i,x) for i,x in previous if x.get("hypothesis",{}).get("independentGeometryVerified") is True]
 # Terminal means human/root review, never automatic geometry publication.
 # Require two distinct geometrically accepted scan references plus independent render receipts.
 # Record their discrepancy even if they disagree; disagreement prevents a review-ready claim.
 for i,a in accepted:
  for j,b in accepted:
   if i>=j or a.get("scanView")==b.get("scanView") or i not in checks or j not in checks:continue
   discrepancy=difference(a["hypothesis"],b["hypothesis"])
   # In unscaled scan units, compare center discrepancy to actual mesh diagonal.
   vertices,_,_,_=load_room_mesh(STATE);extent=float(np.linalg.norm(vertices.max(axis=0)-vertices.min(axis=0)))
   relevant=[r for _,r in render_rows if r.get("hypothesisAttemptId") in (i,j)]
   render_comparable=all(r.get("render",{}).get("coverageFraction",0)>=.25 and r.get("visual",{}).get("coveredTiles",0)>=8 for r in relevant)
   if render_comparable and discrepancy["centerDistanceScanUnits"]<=.03*extent and discrepancy["rotationDifferenceDegrees"]<=5 and discrepancy["focalRelativeDifference"]<=.10:
    result={"source":src,"state":"review-ready-not-published","acceptedGeometryAttempts":[i,j],"crossReferenceDiscrepancy":discrepancy,"scanExtent":extent,"worldGeometryEligible":False}
    write(d,src,"terminal",result);return result
 for attempt_id,prior in previous:
  if attempt_id in checks or not prior.get("hypothesis"):continue
  # Static hypothesis needs a physically separate query observation, not same JPEG/clock receipt.
  if prior.get("frameSha256")==m["sha256"]:continue
  from datetime import datetime
  gap=abs(datetime.fromisoformat(prior["observedAt"]).timestamp()-datetime.fromisoformat(m["observedAt"]).timestamp())
  if gap<8:continue
  pose=prior["hypothesis"];verts,cols,faces,mesh=load_room_mesh(STATE)
  rgb,z,mask,stats=rasterize(verts,cols,faces,pose["rvec"],pose["tvec"],pose["focalPx"],pose["radialK1"],pose["width"],pose["height"])
  actual=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR);visual=compare(rgb,mask,actual)
  result={"source":src,"hypothesisAttemptId":attempt_id,"frameSha256":m["sha256"],"observedAt":m["observedAt"],"independentFrameGapSeconds":gap,"render":stats,"mesh":mesh,"visual":visual,"state":"render-evidence-only","worldGeometryEligible":False}
  write(d,src,"render",result);return result
 # Alternate scan reference, not same single image repeatedly. Retry only after a useful static observation interval.
 used={v.get("scanView") for _,a in previous for v in a.get("evaluations",[]) if v.get("scanView") is not None}
 if len(used)>=12:
  result={"source":src,"state":"bounded-sweep-finished-needs-new-reference-or-view","attemptedViews":sorted(used),"worldGeometryEligible":False}
  write(d,src,"terminal",result);return result
 out=candidate_module().run(rec,row,pair_cap=1,exclude_views=used)
 if not isinstance(out,dict):return {"source":src,"state":"no-attempt-receipt"}
 if out.get("state")=="no-remaining-depth-supported-view":
  write(d,src,"terminal",out);return out
 hyp=out.get("hypothesis");out["worldGeometryEligible"]=False
 if hyp:
  out["crossReferenceEvidence"]=[{"previousAttemptId":i,"previousScanView":p.get("scanView"),"independentReference":p.get("scanView")!=out.get("scanView"),**difference(hyp,p["hypothesis"])} for i,p in previous if p.get("hypothesis") and p.get("scanView")!=out.get("scanView")]
 write(d,src,"match",out);return out
def main():
 parser=argparse.ArgumentParser();parser.add_argument("--source");parser.add_argument("--transport");parser.add_argument("--child",action="store_true");args=parser.parse_args()
 # Child is intended to be launched by guarded supervisor; CLI explicit for review.
 if not args.child:raise SystemExit("Use guarded offline supervisor, no uncontrolled queue execution")
 d=database();owner=f"{os.getpid()}:{time.time_ns()}"
 if not acquire(d,owner):print(json.dumps({"state":"another-queue-step-active"}));return
 try:
  for rec,row in discover(STATE):
   if args.source and rec["id"]!=args.source:continue
   if args.transport and rec.get("transport")!=args.transport:continue
   if rows(d,rec["id"],"terminal",1):
    if args.source:print(json.dumps({"source":rec["id"],"state":"terminal-review-required"}));return
    continue
   if rec.get("transport")=="paired-browser-e2e":
    from local_clip_broker import live_samples
    now=time.time();recent=live_samples(STATE,rec["id"],now-4,now+.25,"video-frame")
    verified=[(stamp,meta) for stamp,meta,raw in recent if meta.get("source")==rec["id"] and meta.get("sha256")==hashlib.sha256(raw).hexdigest()]
    clocks=[(stamp,meta.get("captureClock",{})) for stamp,meta in verified]
    # Two actual advancing frames within same authenticated source epoch, not a one-off registration
    # or stale sample. Full-rate video is unnecessary for static calibration.
    if len(clocks)<2 or not clocks[-1][1].get("streamEpoch") or clocks[-1][1].get("streamEpoch")!=clocks[-2][1].get("streamEpoch") or not isinstance(clocks[-1][1].get("sequence"),int) or not isinstance(clocks[-2][1].get("sequence"),int) or clocks[-1][1]["sequence"]<=clocks[-2][1]["sequence"] or clocks[-1][0]<=clocks[-2][0]:
     print(json.dumps({"source":rec["id"],"state":"deferred-no-advancing-browser-frames","verifiedRecentFrames":len(verified)}));continue
   status=json.loads((STATE/"camera-calibration-status.json").read_text()).get("sources",{}).get(rec["id"],{})
   if status.get("validCameraGeometry") is True:continue
   print(json.dumps(run_one(d,rec,row),allow_nan=False),flush=True);return
  print(json.dumps({"state":"no-fresh-unregistered-source"}))
 finally:release(d,owner);d.close()
if __name__=="__main__":main()
