"""Exact on-demand projection of committed older sensor records. No inference or capture."""
import base64
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import time
import sqlite3

import sensory_workspace as ws
from sensory_workspace import ledger as k
from image_evidence import target_links
from timing_support import support
from decision_views import selected_view
from localization_quality import prediction

DECISION="decision_evidence"
SCENE="local-scene-description"
SPACE="spatial-geometry-receipt"


def _require(value):
    if not value:
        raise ValueError("unknown or damaged sensory reference")


def _one(rows):
    values=list(rows)
    _require(len(values)<=1)
    return values[0] if values else None


def _evidence(c,key):
    r=c.execute("SELECT * FROM evidence WHERE id=?",(key,)).fetchone()
    if not r:
        r=_one(c.execute("""SELECT * FROM evidence WHERE source_id=? AND source_kind IN (?,?)
                             OR source_kind=? AND receipt_sha=?""",(key,DECISION,SPACE,SCENE,key)))
    if not r:
        # Only the exact original scene assertion is a selector, never an authored association.
        r=_one(c.execute("""SELECT e.* FROM assertion a JOIN assertion_evidence x ON a.id=x.assertion_id
                  JOIN evidence e ON e.id=x.evidence_id WHERE a.id=? AND e.source_kind=?
                  AND a.semantics IN ('local-VLM-description','local-audio-description',
                   'local-audiovisual-description','local-media-description')""",(key,SCENE)))
        if r:
            a=c.execute("SELECT value_json,recorded_at FROM assertion WHERE id=?",(key,)).fetchone()
            _require(k.digest(json.loads(a[0]))==r["receipt_sha"])
            r=dict(r)
            r["recorded_at"]=max(r["recorded_at"],a[1])
    if r:
        _require(k.digest([r["source_kind"],r["source_id"],r["receipt_sha"]])==r["id"])
    return r


def _native(identity):
    cfg=ws.config()
    # Only explicitly configured local receipt stores. No archived media paths here.
    paths=[s.get("evidenceDb") for s in (cfg,*cfg.get("backends",{}).values())]
    for path in dict.fromkeys(paths):
        if not path or not Path(path).is_file():
            continue
        with closing(k.ro(Path(path))) as c:
            row=c.execute("SELECT receipt FROM decision_evidence WHERE id=?",(identity,)).fetchone()
        if row:
            r=json.loads(row[0])
            k.verify_native(r,identity)
            return r


def _envelope(tool,rid,points,row,*,received=None):
    _require(points and all(s and at for s,at in points))
    stamps=sorted((at for _,at in points),key=k.stamp)
    times=[received] if received else []
    if row:
        times.append(k.iso(row["recorded_at"]))
        stamps.append(k.iso(row["observed_at"]))
        stamps.sort(key=k.stamp)
    # Undated spatial files acquire no invented historical filing time.
    if times:
        filed=max(times,key=k.stamp)
    else:
        # Use the same host clock as _allowed. Truncate sub-microsecond ticks
        # so serialization cannot put an otherwise current read in the future.
        sampled=time.time()
        filed=k.iso(sampled)
        if k.stamp(filed)>sampled:
            filed=k.iso(sampled-0.000001)
    dates=dict(startAt=stamps[0],endAt=stamps[-1]) if stamps[-1]!=stamps[0] else None
    req=ws.envelope(tool,rid,[s for s,_ in points],stamps[-1],filed,dates)
    req["projection"]="exact-historical-receipt"
    if row is None:req["filingTimeBasis"]="Lookup upper bound only. The original spatial file recorded no filing timestamp."
    req["evidenceIds"]=[row["id"]] if row else []
    return req


def _spatial(path,key,row):
    x=json.loads(path.read_bytes())
    r=x["result"]
    _require(x["schema"]==1 and x["id"]==key==ws._sha(r))
    _require(not row or row["receipt_sha"]==k.digest(r))
    op=r["operation"]
    rays=[]
    if op in ("raycast_scan","ray_search"):
        rays=[r["rayEvidence"]]
        if r.get("corroboration"):
            rays.append(r["corroboration"]["evidence"])
    elif op=="catalog_mask":
        rays=r["rays"]
    cameras=[ray["camera"] for ray in rays]
    if op=="resolve_crop":
        cameras=[r["camera"]]
    elif op=="match_points":
        cameras=r["observations"]
    elif not cameras:
        raise ValueError("unsupported geometry receipt")
    req=_envelope("spatial_query",key,[(v["source"],v["observedAt"]) for v in cameras],row)
    # Include only actual observation sources. Omit projected peer crops and unauthored labels.
    fields={k:r[k] for k in ("coordinateFrame","units","mapTransformSha256","scanMeshSha256",
             "meshToStationSha256","point","region","rayDistance","depthInterval","status") if k in r}
    if rays:
        fields.update(origin=rays[0]["originXYZ"],direction=rays[0]["centerDirectionXYZ"])
    if r.get("point"):
        fields["center"]=r["point"]
    shape="point3d" if "center" in fields or op=="catalog_mask" else "cone3d"
    fields.update(geometryType=shape,operation=op,geometryReceiptId=key,
                  basis="Recorded geometric estimate only. No object identity, visibility or live depth.")
    steps=[{k:v[k] for k in ("source","observedAt","frameSha256","decisionEvidenceId","geometryId",
                              "lensEpoch","registrationSha256") if k in v} for v in cameras]
    fields["observationBindings"]=steps
    if op=="catalog_mask" and r.get("estimate",{}).get("centerXYZ"):
        fields["center"]=r["estimate"]["centerXYZ"]
    return req,[],dict(kind="point" if shape=="point3d" else "ray",slot=op,fields=fields,payload={"receiptId":key})


def _authorization(tool,record,frame,index,views,timed):
    # Pointers only. Retention and current grant are rechecked on each byte read.
    if timed or frame.get("referenceInputs"):
        return
    actor=record.get("actorContext") or {}
    call=frame.get("archiveCallId")
    if not call and tool=="describe_scene" and record.get("requestMode")=="current-stills":
        matches=[s for s in record.get("segments",[]) if (s.get("inputs") or {}).get("viewIndexes")==[index]]
        if len(matches)==1:
            call=matches[0].get("archiveCallId")
            views=[views[index]]
            index=0
    if not call or actor.get("kind")!="scheduled":
        return
    return dict(actor=actor,call=call,tool=tool,index=index,hashes=[v["sha256"] for v in views],
                sources=list(dict.fromkeys(v["source"] for v in views)))


def archive_bytes(item,allowed):
    """Read only a bound, eligible still, validate its actual digest, never write media."""
    data=item.get("payload") or {}
    view=data.get("view") or {}
    auth=data.get("archivePointer")
    if not auth:
        return
    ws._scope(item["sources"],allowed)
    ws._scope([view["source"]],allowed)
    ws._scope(auth["sources"],allowed)
    observed=k.stamp(view["observedAt"])
    deadline=observed+3600
    if time.time()>=deadline:
        return
    from tool_call_archive import CONFIG
    cfg=json.loads(CONFIG.read_bytes())
    actor=auth["actor"]
    agent=actor["agent"]
    if (not cfg.get("enabled") or actor.get("kind")!="scheduled" or agent not in cfg.get("agents",[])
            or not re.fullmatch("[A-Za-z0-9_-]+",agent) or not re.fullmatch("[a-f0-9]{32}",auth["call"])):
        return
    base=Path(cfg["root"]).resolve()
    filed=k.stamp(item["recordedAt"])
    dates={k.iso(t)[:10] for t in (observed,min(filed,deadline))}
    paths=[(base/agent/day/(auth["call"]+".json")).resolve() for day in dates]
    match=_one(p for p in paths if p.is_relative_to(base) and p.is_file())
    if not match:
        return
    doc=json.loads(match.read_bytes())
    _require(doc.get("schema")==1 and doc.get("kind")=="model-tool-call" and doc.get("state")=="completed"
             and doc.get("actor")==actor and doc.get("tool")==auth["tool"] and doc["callId"]==auth["call"]
             and observed<=k.stamp(doc["at"])<=filed)
    req=doc["request"]
    if auth["tool"]=="ask_decision":
        images=req["images"]
    else:
        images=[p["image_url"]["url"] for m in req["messages"] if m.get("role")=="user"
                for p in m["content"] if p.get("type")=="image_url"]
        frame=doc["frame"]
        original=(frame.get("views") or [frame])[auth["index"]]
        _require(all(original.get(f)==view.get(f) for f in ("source","observedAt","sha256","parentSha256","region")))
    idx=auth["index"]
    _require(len(images)==len(auth["hashes"]) and auth["hashes"][idx]==view["sha256"])
    prefix="data:image/jpeg;base64,"
    _require(images[idx].startswith(prefix))
    raw=base64.b64decode(images[idx][len(prefix):],validate=True)
    _require(hashlib.sha256(raw).hexdigest()==view["sha256"])
    if time.time()<deadline:
        return raw


def media(item,allowed):
    try:
        return archive_bytes(item,allowed)
    except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError):
        return None


def _observations(r,row,decision=False):
    f=r["frame"]
    views=f.get("views") or ([f] if f.get("width") and f.get("height") else [])
    audio=f.get("audioCoverage") or {}
    times=[(v["source"],v["observedAt"]) for v in views]
    if audio.get("sampleCount"):
        times.extend((audio["source"],audio[k]) for k in ("actualStartAt","actualEndAt"))
    timed=bool(f.get("requestedRange") or f.get("videoTimeline") or audio.get("sampleCount"))
    if decision:
        ident=row["source_id"]
        req=_envelope("ask_decision",ident,times,row,received=r["receivedAt"])
        edges=target_links(views,[(ident,r,row["id"])])
        q=r["question"]
        answer=r["answer"]
        kind=answer["type"]
        target=selected_view(r,None)
        fields={"label":q["subject"],"basis":"Model hypothesis from an exact stored decision."}
        if target is not None:
            fields.update(source=target["source"],observed_at=target["observedAt"])
        if kind=="box":
            layout=prediction(r)
            if target and layout:
                fields.update(geometryType="box2d",confidence=answer.get("confidence"),
                    center=layout["predictedCenterXYpx"],bounds=layout["parentPixelBounds"],
                    coordinateFrame="parent image pixels XYXY, exclusive right and bottom",
                    parentSize=ws.sensor_view(target)["parentSize"])
        if kind=="temporal_grounding":
            fields["timingSupport"]=support(f,answer)
            if answer.get("estimatedReceiverRange") and "submittedViewIndexesInEstimate" in fields["timingSupport"]:
                fields.update(geometryType="time-range",estimatedReceiverRange=answer["estimatedReceiverRange"])
        body=dict(kind=kind,slot=q["id"],fields=fields,payload={"decisionEvidenceId":ident,"answer":answer})
    else:
        req=_envelope("describe_scene",row["id"],times,row)
        edges=[[row["id"]] for v in views]
        body=dict(kind="description",slot="answer",fields={"basis":"Historical description. No identity or sound origin established."},
                  payload={"sceneEvidenceId":row["id"],"text":r.get("description")})
    points=[]
    for i,(v,links) in enumerate(zip(views,edges)):
        if not links:
            continue
        payload={"view":v, "legacyProjection":True}
        auth=_authorization(req["kind"],r,f,i,views,timed)
        if auth:
            payload["archivePointer"]=auth
        points.append((i,payload))
        if decision and body["fields"].get("geometryType")=="box2d":
            _require(target is v)
            body["payload"].update(payload)
    if len(points)==1 and not timed:
        view=points[0][1]["view"]
        body["payload"].update(points[0][1])
        body["fields"].update(sampleSha256=view["sha256"],parentSha256=view.get("parentSha256") or view["sha256"])
        if "bounds" not in body["fields"]:
            body["fields"].update(ws.sensor_view(view))
    if audio.get("sampleCount"):
        body["audio"]=audio
    if timed:
        body["timed"]=True
    return req,points,body


def plan(state,db,key,allowed,at=None,known=None):
    """Prove a source identity before materializing even a descriptor."""
    ws._id(key)
    with closing(k.ro(Path(db))) as c:
        c.execute("BEGIN")
        row=_evidence(c,key)
    if row and row["source_kind"]==DECISION:
        r=_native(row["source_id"])
        _require(r and k.digest(r)==row["receipt_sha"])
        req,images,body=_observations(r,row,True)
    elif row and row["source_kind"]==SCENE:
        r=json.loads(row["metadata"])
        _require(k.digest(r)==row["receipt_sha"] and r["frame"]["frameVersion"]==row["source_id"])
        req,images,body=_observations(r,row)
    elif row is None or row["source_kind"]==SPACE:
        ident=ws._id(row["source_id"] if row else key)
        path=Path(state)/"spatial-receipts"/(ident+".json")
        if path.is_file():
            req,images,body=_spatial(path,ident,row)
        else:
            # A receipt may have committed before its normal KB sync.
            _require(not row)
            r=_native(key)
            _require(r)
            ref=k.digest([DECISION,key,k.digest(r)])
            req,images,body=_observations(r,dict(id=ref,source_id=key,recorded_at=k.stamp(r["receivedAt"]),
                                                   observed_at=k.stamp(r["observedAt"])),True)
    else:
        raise ValueError("unsupported historical receipt")
    if req.get("filingTimeBasis") and known is not None and ws._at(known)<time.time():
        raise ValueError("reference outside requested time bounds")
    ws._allowed(req,allowed,at,known)
    return req,images,body


def _index(c,req,images,body):
    ev=req["evidenceIds"]
    parents=[]
    for i,payload in images:
        v=payload["view"]
        item=ws.add(c,req,"image",i,payload,source=v["source"],evidence=ev,
                    observed_at=v["observedAt"],sampleSha256=v["sha256"],
                    parentSha256=v.get("parentSha256") or v["sha256"],**ws.sensor_view(v))
        parents.append(item["artifactId"])
        if not body.get("timed"):
            req["observations"].append(ws.compact(item))
    if body.get("timed"):
        for source in dict.fromkeys(p["view"]["source"] for _,p in images):
            chosen=[(p["view"]["observedAt"],aid) for (_,p),aid in zip(images,parents) if p["view"]["source"]==source]
            times=[t for t,_ in chosen]
            end=max(times,key=k.stamp)
            item=ws.add(c,req,"video","video:"+source,dict(samples=times),source=source,
                parents=[aid for _,aid in chosen],observed_at=end,interval=dict(startAt=min(times,key=k.stamp),endAt=end),
                frameCount=len(times),evidence=ev,basis="Discrete recorded samples. Gaps remain unknown.")
            req["observations"].append(ws.compact(item))
    if "audio" in body:
        a=body["audio"]
        item=ws.add(c,req,"audio","audio",dict(coverage=a),source=a["source"],
                    observed_at=a["actualEndAt"],interval=dict(startAt=a["actualStartAt"],endAt=a["actualEndAt"]),
                    sampleCount=a["sampleCount"],sampleRate=a["sampleRate"],sampleSha256=a.get("sha256"),evidence=ev,
                    basis="Microphone measurement. Emitter unknown.")
        req["observations"].append(ws.compact(item))
    item=ws.add(c,req,body["kind"],body["slot"],body["payload"],sources=req["sources"],
                parents=list(req["artifactIds"]),interval=req.get("interval"),evidence=ev or None,**body["fields"])
    if not ev:
        ev.extend(item["evidenceIds"])
    req["observations"].append(ws.compact(item))
    for key in [req["senseRequestId"],*ev]:
        ws.alias(c,key,item["artifactId"])
        _require(c.execute("SELECT artifact FROM aliases WHERE alias=?",(key,)).fetchone()[0]==item["artifactId"])
    ws.finish(c,req,"Exact prior measurement or model hypothesis. No new acquisition or entity association.")
    return item



def _route(state,key):
    p=ws._folder(state)/"legacy-routes.sqlite"
    if p.is_file():
        with closing(k.ro(p)) as c:
            if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='routes'").fetchone():
                return
            row=c.execute("SELECT receipt FROM routes WHERE artifact=?",(key,)).fetchone()
            if row:
                return ws._id(row[0])


def _remember(state,items,key):
    # Only content ID pairs are cached. Never store a second receipt, raw bytes,
    # labels, source details, dates, scope decisions or an entity association.
    p=ws._folder(state)/"legacy-routes.sqlite"
    p.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(p,timeout=3)) as c, c:
        c.execute("CREATE TABLE IF NOT EXISTS routes(artifact TEXT PRIMARY KEY,receipt TEXT NOT NULL)")
        c.executemany("INSERT OR IGNORE INTO routes VALUES (?,?)",((i["artifactId"],key) for i in items))


def _build(req,images,body):
    # Use the real workspace serializer. Keep the projection in memory only.
    with closing(sqlite3.connect(":memory:")) as c:
        c.row_factory=sqlite3.Row
        c.executescript("""
            CREATE TABLE artifacts(id TEXT PRIMARY KEY, doc TEXT NOT NULL, sha TEXT NOT NULL);
            CREATE TABLE requests(id TEXT PRIMARY KEY, doc TEXT NOT NULL, sha TEXT NOT NULL);
            CREATE TABLE aliases(alias TEXT PRIMARY KEY, artifact TEXT NOT NULL);
        """)
        main=_index(c,req,images,body)
        items=[ws._get(c,"artifacts",v) for v in req["artifactIds"]]
        if req.get("filingTimeBasis"):
            # A file without a ledger filing supports an exact geometry lookup
            # but cannot establish a durable graph filing timestamp.
            req["evidenceIds"]=[]
            for item in items:
                item["evidenceIds"]=[]
                item["filingTimeBasis"]=req["filingTimeBasis"]
            main=items[-1]
        return req,items,main


def prior(state,db,key,allowed,at=None,known=None,*,group=False,required=False):
    """Check the active catalog first. A rejected or damaged entry never falls through."""
    key=ws._id(key)
    if (ws._folder(state)/"references.sqlite").is_file():
        with ws.connection(state) as c:
            if group and c.execute("SELECT 1 FROM requests WHERE id=?",(key,)).fetchone():
                return None
            if c.execute("SELECT 1 FROM aliases WHERE alias=? UNION ALL SELECT 1 FROM artifacts WHERE id=?",
                         (key,key)).fetchone():
                if group:
                    return None,[ws._artifact(c,key,allowed,at,known)]
                return None
    pointer=_route(state,key)
    db=db or ws.config()["knowledgeDb"]
    if not pointer:
        with closing(k.ro(Path(db))) as c:
            e=c.execute("SELECT * FROM evidence WHERE id=? AND source_kind='sensory-artifact'",(key,)).fetchone()
        if e:
            _require(key==k.digest([e["source_kind"],e["source_id"],e["receipt_sha"]]))
            with ws.connection(state) as c:
                item=ws._artifact(c,e["source_id"],allowed,at,known)
            _require(e["receipt_sha"]==k.digest({x:v for x,v in item.items() if x!="evidenceIds"}))
            _require(key in item["evidenceIds"])
            if e["recorded_at"]>ws._at(known) or e["observed_at"]>ws._at(at):
                raise ValueError("reference outside requested time bounds")
            return None,[item]
    req,images,body=plan(state,db,pointer or key,allowed,at,known)
    req,items,main=_build(req,images,body)
    if pointer:
        # Recompute every content address. A cache hit grants no authority.
        found=_one(a for a in items if a["artifactId"]==key)
        _require(found)
        return None,[found]
    if required and not main.get("geometryId"):
        raise ValueError("geometry required")
    _remember(state,items,req["senseRequestId"])
    return (req,items) if group else (None,[main])
