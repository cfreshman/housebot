"""Read-only evidence tools for Housebot. No model calls, camera wakes, or database writes."""
from __future__ import annotations
import argparse, datetime as dt, hashlib, json, math, pathlib, re, sqlite3, sys, time
from typing import Any
from contextlib import closing
UTC=dt.timezone.utc
SCHEMA_VERSION=1
# The live floor tracker itself only consumes <3-second detections. Keep age
# explicit, so callers can choose different windows without pretending stale data is current.
POSE_FRESH_SECONDS=3.0
MAP_FRESH_SECONDS=3.0
SCENE_SEMANTIC_FRESH_SECONDS=30.0
MP_NAMES=("nose","left_eye_inner","left_eye","left_eye_outer","right_eye_inner","right_eye","right_eye_outer","left_ear","right_ear","mouth_left","mouth_right","left_shoulder","right_shoulder","left_elbow","right_elbow","left_wrist","right_wrist","left_pinky","right_pinky","left_index","right_index","left_thumb","right_thumb","left_hip","right_hip","left_knee","right_knee","left_ankle","right_ankle","left_heel","right_heel","left_foot_index","right_foot_index")
CORE={"nose","left_ear","right_ear","left_shoulder","right_shoulder","left_elbow","right_elbow","left_wrist","right_wrist","left_hip","right_hip","left_knee","right_knee","left_ankle","right_ankle"}
def spec(name,description,props=None,required=()):
    return {"type":"function","function":{"name":name,"description":description,"parameters":{"type":"object","properties":props or {},"required":list(required),"additionalProperties":False}}}
SRC={"type":"string","description":"Discovered source ID; use sense_capabilities to see available sources."}
LIMIT={"type":"integer","minimum":1,"maximum":30}
TOOLS=[
spec("sense_capabilities","List actual configured or observed sensor channels and available read-only Tools. A source may be stale or unavailable."),
spec("sense_snapshot","Fresh evidence summary: per-source detection counts and ages, anonymous fused track count with partial coverage/uncertainty, latest semantic descriptions labeled stale, map calibration."),
spec("sense_poses","Read actual per-joint image-space pose observations for a discovered source, with confidence, receiver timestamp and evidence ID. Coordinates are not room positions.",{"source":SRC,"limit":LIMIT},("source",)),
spec("sense_camera","Get the measured provisional camera position, registration/motion status, intrinsics and approximate frustum direction vectors in the unscaled room coordinate frame.",{"source":SRC},("source",)),
spec("sense_events","Read timestamped recent semantic/activity events filtered by optional source or kind. Use since_utc for a historical window. A model description is evidence, not ground truth.",{"source":SRC,"kind":{"type":"string"},"since_utc":{"type":"string"},"limit":LIMIT}),
spec("sense_frame","Get the latest local frame receipt for an observed camera, timestamp, verified SHA, and camera pose. An annotated preview is not a fresh raw capture. Pixel bytes are available only to authorized local multimodal adapter.",{"source":SRC},("source",)),
spec("sense_objects","Read prior experimental model-grounded object hypotheses with bounding box, approximate world anchor and provenance. It is not proof objects remain there.",{"source":SRC,"label":{"type":"string"},"limit":LIMIT}),
]
def utcnow():return dt.datetime.now(UTC)
def parse_stamp(v):
    if not isinstance(v,str): return None
    try:
        d=dt.datetime.fromisoformat(v.replace("Z","+00:00"))
        return d.astimezone(UTC) if d.tzinfo else None
    except (ValueError,OverflowError):return None
def age(s,now):
    d=parse_stamp(s)
    return round((now-d).total_seconds(),3) if d else None
def timing(s,now,threshold):
    a=age(s,now)
    return {"observedAt":s,"ageSeconds":a,"freshness":"unknown" if a is None else "clock_disagreement" if a<-.5 else "fresh" if a<=threshold else "stale","freshWithinSeconds":threshold}
def finite(v):
    return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)
def clip_number(v,n=4):
    return round(v,n) if finite(v) else None
def read_json(path):
    try:return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError,ValueError):return None
def bounded(v,default=5,maximum=30):
    if not isinstance(v,int) or isinstance(v,bool): return default
    return max(1,min(maximum,v))
def public_fields(d,keys):
    return {k:d[k] for k in keys if k in d}
def safe_source(s):
    return isinstance(s,str) and bool(re.fullmatch(r"[A-Za-z0-9_.-]{1,80}",s)) and s not in (".","..")
class Evidence:
    def __init__(self,state,repo=None):
        self.state=pathlib.Path(state);self.repo=pathlib.Path(repo) if repo else None
        self.now=utcnow()
    def db(self):
        # SQLite URI read-only even when upstream code writes WAL. No schema creation.
        c=sqlite3.connect((self.state/"observations.sqlite").resolve().as_uri()+"?mode=ro",uri=True,timeout=2.0)
        c.execute("PRAGMA query_only=ON")
        return c
    @staticmethod
    def has_table(c,name):return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone() is not None
    def room(self):return read_json(self.state/"station-room.json") or {}
    def sources(self,c,room=None):
        room=room if room is not None else self.room(); out={}
        for (s,) in c.execute("SELECT DISTINCT source FROM observations"):
            if safe_source(s):
                kinds=sorted({k for (k,) in c.execute("SELECT kind FROM observations WHERE source=? ORDER BY observed_at DESC LIMIT 32",(s,))})
                out.setdefault(s,{"observationKinds":[],"eventKinds":[]})["observationKinds"]=kinds
        for s,k in (c.execute("SELECT DISTINCT source,kind FROM sensor_events") if self.has_table(c,"sensor_events") else []):
            if safe_source(s):out.setdefault(s,{"observationKinds":[],"eventKinds":[]})["eventKinds"].append(k)
        for q in room.get("cameras",[]):
            s=q.get("id")
            if safe_source(s):out.setdefault(s,{"observationKinds":[],"eventKinds":[]})["mapCamera"]=True
        for s in out:out[s]["localFrameReceipt"]=(self.state/"feeds"/(s+".json")).is_file()
        return out
    def known(self,c,s):
        return safe_source(s) and s in self.sources(c)
    def latest_rows(self,c,source,limit=1):
        return c.execute("SELECT id,source,observed_at,kind,payload FROM observations WHERE source=? AND kind='pose' ORDER BY observed_at DESC LIMIT ?",(source,limit)).fetchall()
    def pose_row(self,row,details=False):
        i,s,t,k,raw=row
        p=json.loads(raw);poses=[]
        model=p.get("model")
        for idx,item in enumerate(p.get("poses",[])):
            joints={}
            if isinstance(item,list):
                # Current MediaPipe contract is 33 landmarks; never fabricate anatomical names for unknown formats.
                names=MP_NAMES if len(item)==33 and "mediapipe" in str(model).lower() else tuple(f"joint_{j}" for j in range(len(item)))
                pairs=zip(names,item)
            elif isinstance(item,dict):pairs=item.get("joints",item).items()
            else:continue
            for name,v in pairs:
                if not isinstance(v,dict) or not finite(v.get("x")) or not finite(v.get("y")):continue
                xy={"x":clip_number(v["x"]),"y":clip_number(v["y"])}
                scores=[v[key] for key in ("visibility","presence","confidence") if finite(v.get(key))]
                q=min(scores) if scores else None
                xy.update({key:clip_number(v[key]) for key in ("visibility","presence","confidence") if finite(v.get(key))})
                xy["jointSupport"]=clip_number(q)
                xy["inFrame"]=0<=v["x"]<=1 and 0<=v["y"]<=1
                joints[name]=xy
            reliable=[v for v in joints.values() if v["jointSupport"] is not None and v["jointSupport"]>=.5 and v["inFrame"]]
            bbox=[min(v["x"] for v in reliable),min(v["y"] for v in reliable),max(v["x"] for v in reliable),max(v["y"] for v in reliable)] if reliable else None
            ids=p.get("pose_track_ids",[])
            out={"poseIndex":idx,"sensorTrackId":ids[idx] if idx<len(ids) else None,"jointCount":len(joints),"supportedInFrameJoints":len(reliable),"bboxTopLeftNormalized":bbox,"jointSupportBasis":"minimum of available detector visibility/presence/confidence; not calibrated probability"}
            if details:out["joints"]=joints
            else:out["visibleCoreJoints"]={a:v for a,v in joints.items() if a in CORE and v["inFrame"] and v["jointSupport"] is not None and v["jointSupport"]>=.5}
            poses.append(out)
        result={"evidenceId":i,"source":s,"kind":k,"timing":timing(t,self.now,POSE_FRESH_SECONDS),"detectionCount":len(p.get("poses",[])),"unconfirmedProposals":p.get("unconfirmed_person_proposals"),"resolution":[p.get("frame_width"),p.get("frame_height")],"model":model,"transport":p.get("transport"),"receiverQueueAgeMs":p.get("receiver_queue_age_ms"),"timeBasis":p.get("time_basis"),"coordinates":p.get("coordinate_system"),"poses":poses,"note":"Camera detections are not proven people; invisible/unobserved is not absent."}
        return result
    def events(self,c,args):
        if not self.has_table(c,"sensor_events"):return {"events":[],"note":"No semantic event ledger is configured."}
        clauses=[];params=[]
        for field,arg in (("source","source"),("kind","kind")):
            if args.get(arg) is not None:
                if not isinstance(args[arg],str):raise ValueError(arg)
                clauses.append(field+"=?");params.append(args[arg])
        if args.get("since_utc") is not None:
            d=parse_stamp(args["since_utc"])
            if d is None:raise ValueError("since_utc must include timezone")
            clauses.append("julianday(observed_at)>=julianday(?)");params.append(d.isoformat())
        query="SELECT id,source,observed_at,kind,payload FROM sensor_events"
        if clauses:query+=" WHERE "+" AND ".join(clauses)
        query+=" ORDER BY id DESC LIMIT ?";params.append(bounded(args.get("limit")))
        out=[]
        for i,s,t,k,p in c.execute(query,params):
            d=json.loads(p)
            if k=="scene_description":
                evidence=public_fields(d,("capturedAt","question","description","model","captureSeconds","inferenceSeconds","evidenceType"))
                evidence["assertionStatus"]="model interpretation of past camera frame"
            else:
                # Do not expose large binary blobs or arbitrary metadata from future adapters.
                evidence={key:value for key,value in d.items() if isinstance(value,(str,int,float,bool)) and key in ("description","summary","label","activity","confidence","model","capturedAt","observedAt","durationSeconds","status","level","unit","evidenceType")}
            out.append({"eventId":i,"source":s,"kind":k,"timing":timing(t,self.now,SCENE_SEMANTIC_FRESH_SECONDS),"evidence":evidence})
        return {"events":out,"note":"No recent event means no semantic evidence, not no activity."}
    def camera(self,c,s,room):
        q=next((x for x in room.get("cameras",[]) if x.get("id")==s),{})
        reg=read_json(self.state/"calibration"/(s+"-registration.json")) or {}
        motion=read_json(self.state/"calibration"/(s+"-motion-state.json")) or q.get("motion",{})
        m=timing(motion.get("observedAt"),self.now,POSE_FRESH_SECONDS)
        runtime=pathlib.Path(__file__).resolve().parents[2]/"src"/"housebot"/"world"
        sys.path.insert(0,str(runtime))
        from camera_validity import current_validity
        validity=current_validity(self.state,s,self.now.timestamp(),reg=reg,scene=room)
        valid=validity["validForWorldGeometry"]
        state="provisional_registered" if valid else "relocalization_required" if validity["relocalizeRequested"] else "unverified_world_geometry"
        lens=reg.get("lensCalibration") or {}
        result={"source":s,"registrationStatus":state,"registrationValidity":validity,"validForWorldGeometry":valid,"mapPosition":q.get("position") if valid else None,"orientationXYZW":q.get("orientation") if valid else None,"lastKnownMapPosition":q.get("position") if not valid else None,"coordinateFrame":room.get("room",{}).get("coordinateFrame"),"units":room.get("room",{}).get("units"),"registration":public_fields(reg,("registeredAt","registered_points","heldout","median_reprojection_px","p90_reprojection_px","model","f","k","stretch","cx","cy")),"lens":public_fields(lens,("requestedMode","reportedMode","epoch","mountRevision")),"motion":{**public_fields(motion,("status","matches","inliers","globalShiftPx640","needsRelocalization","registrationGeneration")),"timing":m},"note":"Current world geometry eligibility comes only from the authoritative acknowledged registration guard and exact optical epoch. Motion stability alone is not registration. Angular coverage is not guaranteed visibility."}
        # Reuse the production math rather than pretending a pinhole fits SuperView.
        if valid and self.repo and reg and all(k in reg for k in ("f","k","cx","cy","R_world_to_camera")):
            try:
                import numpy as np
                sys.path.insert(0,str(self.repo/"src"/"housebot"/"world"))
                from track_filter import ray
                transform=read_json(self.state/"calibration"/"reference-display-transform.json")
                B=np.asarray(transform["basis"]);R=np.asarray(reg["R_world_to_camera"])
                points={"center":(.5,.5),"topLeft":(0,0),"topCenter":(.5,0),"topRight":(1,0),"left":(0,.5),"right":(1,.5),"bottomLeft":(0,1),"bottomCenter":(.5,1),"bottomRight":(1,1)}
                if reg.get("lensModel"):
                    left,top,right,bottom=reg["lensModel"]["validAltBounds"]
                    points={name:(left+x*(right-left),top+y*(bottom-top)) for name,(x,y) in points.items()}
                directions={}
                for name,(x,y) in points.items():
                    direction=ray({"x":x,"y":y,"visibility":1.0,"presence":1.0},reg,B,R)
                    directions[name]=[round(float(v),6) for v in direction] if direction is not None and np.isfinite(direction).all() else None
                result["frustum"]={"directionsInMapFrame":directions,"basis":"authoritative track_filter.ray; 1920x1080 current calibrated optical model","range":"unknown; not visibility through occlusions"}
            except (ImportError,OSError,ValueError,TypeError,KeyError) as e:
                result["frustum"]={"status":"unavailable","reason":type(e).__name__}
        else:result["frustum"]={"status":"unavailable","reason":validity["reason"] if not valid else "no calibration runtime"}
        return result
    def snapshot(self,c,room):
        sources=self.sources(c,room); observations=[];semantic=[]
        for s,props in sources.items():
            if "pose" in props["observationKinds"]:
                rows=self.latest_rows(c,s)
                if rows:
                    row=self.pose_row(rows[0]);row.pop("poses",None);observations.append(row)
            if props.get("eventKinds"):
                e=self.events(c,{"source":s,"kind":"scene_description","limit":1})["events"]
                semantic.extend(e)
        tracks=[]
        mt=timing(room.get("updatedAt"),self.now,MAP_FRESH_SECONDS)
        for t in room.get("trackedPositions",[]):
            m=timing(t.get("observedAt"),self.now,POSE_FRESH_SECONDS);r=public_fields(t,("trackId","source","sources","position","observationId","confirmed","quality","footLandmarks","partialLocalization","rootHeight","rootProjectionError","trackAgeSeconds","missedSeconds","matchedJoints","medianRaySeparation","crossViewDisagreement"))
            r["timing"]=m;r["identity"]="unknown; track ID is ephemeral"
            linked=c.execute("SELECT id,source,observed_at FROM observations WHERE id=?",(t.get("observationId"),)).fetchone()
            r["evidenceLinked"]=bool(linked and linked[1]==t.get("source"))
            if linked:r["evidenceReceipt"]={"id":linked[0],"source":linked[1],"observedAt":linked[2]}
            r["locationStatus"]="provisional" if m["freshness"]=="fresh" and mt["freshness"]=="fresh" and r["evidenceLinked"] else "historical_or_unverified"
            tracks.append(r)
        expected=[s for s,p in sources.items() if p.get("mapCamera") or "pose" in p["observationKinds"]]
        fresh=[r["source"] for r in observations if r["timing"]["freshness"]=="fresh"]
        live=[t for t in tracks if t.get("confirmed") and t["locationStatus"]=="provisional"]
        room_count=room.get("occupancy",{}).get("confirmedPeople")
        return {"asOf":self.now.isoformat(),"mapTiming":mt,"calibration":room.get("calibration"),"roomCoordinates":{"frame":room.get("room",{}).get("coordinateFrame"),"units":room.get("room",{}).get("units")},"cameraPoseDetections":observations,"anonymousTracks":tracks,"currentObservedTrackCount":len(live),"estimatedRoomPersonCount":room_count if mt["freshness"]=="fresh" and set(expected)==set(fresh) and len(expected)>0 and len(live)==room_count else None,"cameraCoverage":{"expected":expected,"fresh":fresh,"unobservedOrStale":[s for s in expected if s not in fresh]},"latestSemanticEvents":semantic,"activityStatus":"semantic activity is uncertain; descriptions are snapshots, do not promote stale text to now","countNote":"Observed track count is not total occupancy. Even full fresh camera coverage cannot establish absence or identity; unobserved areas and occlusion remain."}
    def checked_frame(self,c,s,room):
        path=self.state/"feeds"/(s+".jpg");meta=self.state/"feeds"/(s+".json")
        for attempt in range(8):
            if attempt:time.sleep(.025)
            a=read_json(meta)
            if not a or a.get("source")!=s:return {"source":s,"status":"unavailable"},None
            try:raw=path.read_bytes()
            except OSError:return {"source":s,"status":"unavailable"},None
            b=read_json(meta)
            if a==b and raw.startswith(b"\xff\xd8") and hashlib.sha256(raw).hexdigest()==a.get("sha256"):
                receipt={"source":s,"status":"verified_local_preview","timing":timing(a.get("observedAt"),utcnow(),POSE_FRESH_SECONDS),"sha256":a["sha256"],"resolution":[a.get("width"),a.get("height")],"mediaType":"image/jpeg","mediaRef":f"local-frame:{s}:{a['sha256']}","frameKind":"annotated perception preview; not raw capture","camera":self.camera(c,s,room),"note":"Metadata only in text tool; local adapter can resolve verified bytes. This file can advance and the reference must be revalidated before use."}
                return receipt,raw
        return {"source":s,"status":"receipt_mismatch_try_again","timing":timing((a or {}).get("observedAt"),self.now,POSE_FRESH_SECONDS)},None
    def resolve_local_frame(self,ref):
        # Separate local-only multimodal integration hook. Never serializes raw image bytes to text tools.
        parts=ref.split(":") if isinstance(ref,str) else []
        if len(parts)!=3 or parts[0]!="local-frame":raise ValueError("bad reference")
        with closing(self.db()) as c:
            if not self.known(c,parts[1]):raise ValueError("unknown source")
            receipt,raw=self.checked_frame(c,parts[1],{})
        if raw is None or receipt.get("sha256")!=parts[2]:raise ValueError("frame advanced; request fresh receipt")
        return receipt,raw
    def objects(self,c,args):
        path=self.state/"calibration"/"object-anchors-experimental.json"
        d=read_json(path) or {};items=[]
        # No actual capture timestamp in this legacy artifact; file mtime is derivation time only.
        try:mtime=dt.datetime.fromtimestamp(path.stat().st_mtime,UTC).isoformat()
        except OSError:mtime=None
        for i,item in enumerate(d.get("anchors",[])):
            if args.get("source") and item.get("source")!=args["source"]:continue
            if args.get("label") and str(args["label"]).casefold() not in str(item.get("label","")).casefold():continue
            items.append({"anchorIndex":i,**public_fields(item,("label","source","bboxNormalized","anchor","depthSamples","spread","conflictingLabels","status")),"observedAt":None,"freshness":"unknown","artifactDerivedAt":mtime})
            if len(items)>=bounded(args.get("limit"),5):break
        return {"anchors":items,"method":d.get("method"),"note":"Prior model-grounded hypotheses, no capture timestamps in this artifact; verify current location rather than assume permanence."}
    def call(self,name,args=None):
        args=args or {};self.now=utcnow()
        if not isinstance(args,dict):return {"error":"invalid arguments"}
        with closing(self.db()) as c:
            c.execute("BEGIN")
            room=self.room()
            if name=="sense_capabilities":
                src=self.sources(c,room)
                return {"asOf":self.now.isoformat(),"sources":src,"tools":[x["function"]["name"] for x in TOOLS],"localOnly":True,"notes":"Capabilities discovered from room and recent local ledger kinds; no model invocation or action tools."}
            if name=="sense_snapshot":return self.snapshot(c,room)
            if name in ("sense_poses","sense_camera","sense_frame"):
                s=args.get("source")
                if not self.known(c,s):return {"error":"unknown source"}
                if name=="sense_poses":return {"source":s,"observations":[self.pose_row(row,True) for row in self.latest_rows(c,s,bounded(args.get("limit"),1,10))]}
                if name=="sense_camera":return self.camera(c,s,room)
                return self.checked_frame(c,s,room)[0]
            if name=="sense_events":return self.events(c,args)
            if name=="sense_objects":return self.objects(c,args)
            return {"error":"unknown tool"}
def main():
    p=argparse.ArgumentParser();p.add_argument("--state",required=True);p.add_argument("--repo");p.add_argument("tool",choices=[x["function"]["name"] for x in TOOLS]);p.add_argument("args",nargs="?",default="{}");a=p.parse_args()
    print(json.dumps(Evidence(a.state,a.repo).call(a.tool,json.loads(a.args)),indent=2,allow_nan=False))
if __name__=="__main__":main()
