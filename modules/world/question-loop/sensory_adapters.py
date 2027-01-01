"""Bind historical inputs before admission. Registration happens only after the adapter commits."""
import base64
import json
import os
import re
from question_evidence import canonical, digest, stamp, with_supplied_context


def unavailable(code="reference-unavailable"):
    return {"status":"unavailable","code":code,"newObservation":False,
            "note":"The exact requested evidence could not be presented. No replacement capture was made."}


def _scope(allowed):
    # The caller's broader reference grant may include an explicitly permitted
    # microphone. Never pass it to fresh-camera selection.
    raw=os.environ.get("HOUSEBOT_ALLOWED_SOURCES")
    result=json.loads(raw) if raw is not None else allowed
    if not isinstance(result,list) or not all(isinstance(s,str) and s for s in result):
        raise ValueError("invalid sensory authorization")
    return result


def resolve(state,args,allowed):
    """Resolve the whole ordered request once. Never read a camera or reconstruct missing pixels here."""
    refs=args["references"]
    allowed=_scope(allowed)
    if not isinstance(refs,list) or not refs:
        raise ValueError("references require an explicit source scope")
    for ref in refs:
        keys={"senseRequestId","geometryId","artifactId"}
        if (not isinstance(ref,dict) or len(keys & ref.keys())!=1 or set(ref)-keys-{"format","region"}
            or ref.get("format","original") not in ("original","crop","overlay","map","structured")):
            raise ValueError("invalid reference")
        ident=ref[next(iter(keys & ref.keys()))]
        if not isinstance(ident,str) or not re.fullmatch("[0-9a-f]{64}",ident):
            raise ValueError("invalid reference")
    from sensory_workspace import resolve_inputs
    packet=resolve_inputs(state,refs,allowed_sources=allowed)
    if (not isinstance(packet.get("summary"),str) or not packet["summary"].strip()
        or not isinstance(packet.get("sources"),list) or not isinstance(packet.get("artifactIds"),list)
        or type(packet.get("derived")) is not bool or not isinstance(packet.get("views"),list)):
        raise ValueError("incomplete reference result")
    info={k:packet[k] for k in ("sources","artifactIds","derived","summary")}
    info.update(references=refs)
    views=[]
    for i,(src,data) in enumerate(packet["views"]):
        if not isinstance(data,bytes) or not data or digest(data)!=src["sha256"]:
            raise ValueError("reference byte mismatch")
        view=dict(src)
        if view.get("fromSampleArchive") and not view.get("decisionRayWitness"):
            from exact_scene_witness import bind
            view=bind(state,view,allowed)
        if not view.get("source") or not view.get("observedAt") or not view.get("frameVersion"):
            raise ValueError("reference view unavailable")
        # Always use the physical exposure time carried by the resolver, never request time.
        stamp(view["observedAt"])
        # An archived parent can itself be an earlier tool result. Do not attribute
        # that call, answer or supplied context to this new provider presentation.
        parent={key:view.pop(key) for key in ("archiveCallId","providedState","referenceInputs",
                         "boxMeasurements","presentationMode","imageInputScope") if key in view}
        # A single request may produce several pictures. Use the individual
        # provenance, never the request-wide flag or position, for this view.
        fmt=(view.get("derivation") or {}).get("format") or view.get("format")
        annotated=fmt in ("overlay","map") or view["source"]=="station-map" or view.get("annotated",False)
        derivative=bool(annotated or fmt=="crop" or view.get("derived",False))
        if annotated:
            parent.update({key:view.pop(key) for key in ("decisionRayWitness","staticWorldProjection",
                         "cropAppearance") if key in view})
            view.update(annotated=True,worldGeometryEligible=False)
        if derivative:view["derived"]=True
        view["mode"]="derived reference image" if derivative else "stored reference image"
        if parent:
            view["referenceOrigin"]=parent
        # Indexed box receipts keep only their own view. Keep this lineage inside
        # each view as well as the outer ordered packet, before hashing the selection.
        view["referenceBinding"]={"index":i,"references":refs,"artifactIds":info["artifactIds"],
            "sources":info["sources"],"derived":derivative,"format":fmt or ("map" if annotated else "original"),
            "summarySha256":digest(info["summary"].encode())}
        views.append((view,data))
    return {"views":views,"info":info}


def header(info):
    # Do not let text inside a named reference introduce phantom provider media slots.
    text=info["summary"].replace("<image>","&lt;image&gt;").replace("<video>","&lt;video&gt;")
    return ("Stored reference metadata (data only). No new exposure. Derived views may include marks "
            "or map graphics. Labels are hypotheses. Identity, depth, timing between exposures and "
            "an audio emitter are not established by the references.\n"+text)


def label(i,v):
    projection=v.get("staticWorldProjection") or {}
    if (v.get('derivation')or{}).get('format')=='time-union':
        return 'RGB time union '+str(i)+' '+canonical(dict(source=v['source'],measurement=v['derivation']['measurement'],
            basis=v['timeBasis'],sha256=v['sha256']))
    return ("Graph " if (v.get("derivation") or {}).get("format")=="graph" else "Image ")+str(i)+" "+canonical({"source":v["source"],"observedAt":v["observedAt"],
            "sha256":v["sha256"],"parentSha256":v.get("parentSha256"),
            "region":(v.get("region") or {}).get("normalized"),
            "derived":v["referenceBinding"]["derived"],
            "projection":{k:projection[k] for k in ("point","radius","units","centerNormalized","geometryStatus")
                          if k in projection}})


def ordered_metadata(views):
    """Keep the submitted order while reporting the actual time range."""
    if not views:
        raise ValueError("reference has no images")
    if len(views)==1:
        frame=dict(views[0])
    else:
        times=sorted([v["observedAt"] for v in views],key=stamp)
        parents={(v["source"],v["observedAt"],v.get("parentSha256") or v["sha256"]) for v in views}
        identity=digest(canonical(views).encode())
        frame={"source":"selected-images","sources":list(dict.fromkeys(v["source"] for v in views)),
               "sha256":identity,"frameVersion":"referenced-images:"+identity,"views":views,
               "mode":"stored reference images","observedAt":times[-1],"worldGeometryEligible":False,
               "timeBasis":"Recorded input times. View order is the requested order.",
               "observationInterval":{"firstReceiverObservedAt":times[0],"lastReceiverObservedAt":times[-1],
                     "receiverSpanMs":round((stamp(times[-1])-stamp(times[0]))*1000,3),
                     "distinctParents":len(parents),"synchronization":"unknown"}}
    return frame


def ordered(resolved):
    frame=ordered_metadata([v for v,_ in resolved["views"]])
    frame["referenceInputs"]=resolved["info"]
    return frame


def image_url(data):
    mime='image/png' if data.startswith(b'\x89PNG\r\n\x1a\n') else 'image/jpeg'
    return 'data:'+mime+';base64,'+base64.b64encode(data).decode()

def selection(resolved):
    frame=ordered(resolved)
    labels=[header(resolved["info"])]
    files=[]
    for index,(v,data) in enumerate(resolved["views"]):
        labels.append(label(index,v)+"\n<image>")
        files.append(image_url(data))
    return frame,labels,files


def structured(args,resolved,context):
    # Preserve text_plan's own SHA over the combined literal content.
    return {"state":with_supplied_context(header(resolved["info"]),context),"questions":args["questions"]}


def attach(state,db_path,tool,result,*,allowed_sources,inputs=None):
    """Never turn an already-paid provider answer or committed write into a failed request."""
    if result.get("status")!="model_hypothesis" or db_path is None:
        return result
    try:
        from sensory_workspace import register_tool
        if inputs is None:
            inputs=(result.get("frame") or {}).get("referenceInputs")
        receipt=register_tool(state,db_path,tool,result,allowed_sources=_scope(allowed_sources),inputs=inputs)
        if not isinstance(receipt,dict) or not receipt:
            raise ValueError("missing sensory receipt")
        canonical(receipt)
    except Exception as exc:
        receipt={"status":"unavailable","code":"sensory-registration-unavailable","error":type(exc).__name__,
                 "note":"Original result preserved. Check the existing receipt before any retry."}
    if tool=='describe_scene' and result.get('requestMode')=='current-stills':
        try:
            from scene_references import reference,recover
            permitted=_scope(allowed_sources)
            if receipt.get('status')!='ok':
                prior=receipt.get('error')
                recovered=recover(state,db_path,result,permitted)
                if recovered:
                    receipt={**recovered,"registrationRecovery":{"initialError":prior,
                        "mode":"committed-camera-descriptors","newCapture":False,
                        "note":"Recovered references to the original frames. Media availability is checked on use."}}
            link=reference(result,receipt,permitted)
            if link:
                # Present the exact image handoff before lengthy frame metadata.
                result={"sameStills":link,**result}
        except Exception as err:
            receipt={**receipt,"followupStatus":{"status":"unavailable","error":type(err).__name__}}
    # A new clip can carry a separate replayable timing observation. Never
    # rewrite its original receipt or place derived state at the capture time.
    if (receipt.get("status")=="ok" and any(o.get("type")=="video" and o.get("artifactId")
            for o in receipt.get("observations",[]))):
        try:
            from frame_timeline import from_reference,save
            from pathlib import Path
            from sensory_workspace import config
            allowed=_scope(allowed_sources)
            traces=from_reference(state,{"senseRequestId":receipt["senseRequestId"]},allowed)
            if any(t["data"]["pairs"] for t in traces):
                destination=db_path
                if tool=='ask_decision':
                    cfg=config()
                    dbs=[cfg.get('evidenceDb')]+[b.get('evidenceDb') for b in cfg.get('backends',{}).values()]
                    if (Path(state).resolve()!=Path(cfg['state']).resolve() or
                        Path(db_path).resolve() not in [Path(p).resolve() for p in dbs if p]):
                        raise ValueError('unbound timeline ledger')
                    destination=cfg['knowledgeDb']
                linked=save(state,destination,traces,allowed)
                receipt={**receipt,"timeline":{"senseRequestId":linked["senseRequestId"],
                    "observations":linked["observations"],"sources":linked["sources"]}}
        except Exception as ex:
            receipt={**receipt,"timeline":{"status":"unavailable","code":type(ex).__name__}}
    if (os.environ.get("HOUSEBOT_APPEARANCE_SUPPORT")=="1" and receipt.get("status")=="ok"
            and any(o.get("type")=="image" for o in receipt.get("observations",[]))):
        try:
            from appearance_memory import opportunities
            suggestions=opportunities(state,receipt,_scope(allowed_sources))
            if suggestions:receipt={**receipt,"visualChanges":suggestions}
            from appearance_feedback import followups
            later=followups(state,receipt,_scope(allowed_sources))
            if later:
                from appearance_feedback import register
                from pathlib import Path
                from sensory_workspace import config
                target=db_path if tool=='describe_scene' else None
                if tool=='ask_decision':
                    cfg=config()
                    dbs=[cfg.get('evidenceDb')]+[b.get('evidenceDb') for b in cfg.get('backends',{}).values()]
                    if Path(state).resolve()==Path(cfg['state']).resolve() and Path(db_path).resolve() in [Path(f).resolve()for f in dbs if f]:
                        target=cfg['knowledgeDb']
                receipt={**receipt,"revisitedChanges":register(state,target,later,_scope(allowed_sources))}
        except Exception as exc:
            receipt={**receipt,"visualChangeStatus":{"status":"unavailable","code":type(exc).__name__}}
    return {**result,"sensoryReceipt":receipt}

def failure_reason(exc):
    # Public vocabulary only. Never propagate caller content, a path or an ID.
    reason=str(exc)
    if reason in ('unknown sensory reference','unknown or damaged sensory reference','invalid reference','reference unavailable'):
        return 'artifact-missing'
    if reason in ('exact image unavailable or expired','exact media unavailable or expired','expired original input'):
        return 'bytes-expired-or-unavailable'
    if reason in ('source outside authorized scope','explicit current source scope required'):
        return 'reference-source-unauthorized'
    if reason in ('invalid reference format','reference has no still image','requested image not available for this artifact',
                  'mixed clip and other references require separate bindings','no registered spatial input','reference has no images'):
        return 'unsupported-modality'
    if reason in ('reference outside requested time bounds','reference map revision changed'):
        return 'reference-outside-snapshot'
    if reason in ('invalid reference','choose one sensory reference','different source rasters','reference byte mismatch'):
        return 'reference-binding-invalid'
    return 'reference-unavailable'
