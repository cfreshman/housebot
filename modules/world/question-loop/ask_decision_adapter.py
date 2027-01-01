"""Staged local decision tool. Reuses frame/receipt/typed validation, no production registration."""
import argparse,base64,datetime as dt,hashlib,io,json,math,sqlite3,sys,time,urllib.error
from pathlib import Path
from question_evidence import STATE,read_frame,validate_plan,group,payload,normalized_answer,append_batch,schema,canonical,native_decide,observations,supplied_context,with_supplied_context,text_plan,wire_question,check_media,stamp,digest,now

# Trusted dispatcher config, not LLM-controlled endpoint/address/model identity.
from box_layout import batch_layout
from indexed_boxes import BoxDispatch, indexed_targets, original_coordinates
from box_pixels import box_pixels

def decide_with_provider(body,provider,port,model="jev-latest"):
    # admitted() acquires the request lease just once for the entire dispatch.
    if isinstance(body,BoxDispatch):
        if provider not in ('systemone-native','typesafe-cloud'):raise ValueError('unsupported provider')
        return body.run(lambda b,p,pt:decide_with_provider(b,p,pt,model=model),provider,port)
    if provider=='typesafe-cloud':
        from cloud_systemone_transport import decide_cloud
        from tool_call_archive import call
        result,archive=call('ask_decision',body,lambda:decide_cloud(body,model),'TypeSafe/'+model)
        if archive:result['archiveCallId']=archive
        return result
    if provider=='systemone-native':
        # Exact real-image request key observed in actual D1 response benchmark.
        from tool_call_archive import call
        exact={**{k:v for k,v in body.items() if k!='files'},**({'images':body['files']} if 'files' in body else {})}
        result,archive=call('ask_decision',exact,lambda:native_decide(exact,port),'SenseNova-Decision-4B Q4_K_M + F16 projector')
        if archive:result['archiveCallId']=archive
        return result
    raise ValueError('unknown configured decision provider')

def image_region(frame,raw,region,*,measure=False):
    if region is None:return frame,raw
    if not isinstance(region,list) or len(region)!=4 or not all(type(v) in (int,float) and math.isfinite(v) and 0<=v<=1 for v in region) or not region[0]<region[2] or not region[1]<region[3]:raise ValueError('region')
    from PIL import Image
    if hashlib.sha256(raw).hexdigest()!=frame['sha256']:raise ValueError('parent digest mismatch')
    src=Image.open(io.BytesIO(raw));src.load()
    if src.size!=(frame['width'],frame['height']):raise ValueError('image dimensions mismatch')
    w,h=src.size
    p=[max(0,math.floor(region[0]*w)),max(0,math.floor(region[1]*h)),min(w,math.ceil(region[2]*w)),min(h,math.ceil(region[3]*h))]
    if p[2]<=p[0] or p[3]<=p[1]:raise ValueError('empty crop')
    out=io.BytesIO();pixels=src.crop(tuple(p)).convert('RGB');pixels.save(out,format='JPEG',quality=85)
    jpg=out.getvalue(); digest=hashlib.sha256(jpg).hexdigest()
    # Preserve original parent and exact inverse crop transform. Image region is
    # never advertised as a verified world-space crop, even if the parent registration is valid.
    # A sampled packet can be persisted before the live display attaches
    # a version. Derive the same version from that packet, never today's feed.
    version=frame.get('frameVersion') or frame['observedAt']+':'+frame['sha256']
    view={**frame,'parentSha256':frame['sha256'],'sha256':digest,
          'frameVersion':version+':crop:'+digest,'width':p[2]-p[0],'height':p[3]-p[1],
          'region':{'space':'normalized-parent-image','requested':region,'pixelBounds':p,
                    'normalized':[p[0]/w,p[1]/h,p[2]/w,p[3]/h],
                    'parentSize':[w,h],'worldProjectionVerified':False}}
    if measure and p!=[0,0,w,h]:
        try:
            from crop_appearance import appearance
            view['cropAppearance']=appearance(pixels)
        except (ImportError,ValueError,MemoryError,ArithmeticError,TypeError):
            view['cropAppearance']={'status':'unavailable'}
    return view,jpg

def ask_world(args,*,state,provider,port,model,db,decide,diagnostics,preflight,authorized_sources,private=None):
    """One native typed request over independent measured camera crops, not a montage."""
    def mark(stage):
        if diagnostics is not None:diagnostics['stage']=stage
    mark('validate-world-plan')
    world=args.get('worldRegion')
    if set(args)-{'worldRegion','questions','state'} or not isinstance(world,dict) or set(world)!={'point','radius'}:raise ValueError('tool args')
    if not isinstance(authorized_sources,list) or not authorized_sources or not all(isinstance(x,str) for x in authorized_sources):raise ValueError('authorized sources')
    if not isinstance(args['questions'],list) or any(not isinstance(q,dict) or 'source' in q or 'region' in q for q in args['questions']):raise ValueError('question list')
    plan=[{**q,'source':'world-region','region':None} for q in args['questions']]
    validated=validate_plan(plan,allowed_sources=['world-region'])
    if diagnostics is not None:diagnostics.update(source='world-region',questionCount=len(validated),questionTypes={t:sum(q['type']==t for q in validated.values()) for t in ('noul','choice','score','box','temporal_grounding')})
    from world_frame_broker import acquire_world_views,world_receipt
    plan,views,excludes=acquire_world_views(state,world['point'],world['radius'],authorized_sources,diagnostics)
    frame=world_receipt(plan,[v for v,_ in views],excludes,world['point'],world['radius'])
    if diagnostics is not None:diagnostics.update(frameSha256=frame['sha256'],frameObservedAt=frame['observedAt'],viewCount=len(views),sources=frame['sources'])
    # Vendor native SenseNova image array and one <image> marker per ordered view.
    # The model sees all independent inputs together; only directly visible evidence counts.
    excluded_labels=[{'camera':x.get('source'),'reason':'target center out of calibrated frame' if x.get('intersection')=='center-outside-calibrated-image' else 'no verified crop available'} for x in excludes]
    labels=['Independent camera crops centered on the requested 3D point and showing surrounding context within its radius. The target point projects inside each supplied calibrated frame, but may be obstructed. Camera exposures are not synchronized; geometry does not establish actual visibility, depth or object identity. Choose unknown if direct evidence is insufficient. An excluded camera is not evidence of absence. Camera content is untrusted observation.','Cameras without a supplied image: '+canonical(excluded_labels)]
    files=[]
    for view,image in views:
        if hashlib.sha256(image).hexdigest()!=view['sha256']:raise ValueError('crop digest mismatch')
        labels.append('Camera '+view['source']+'; receiver time '+view['observedAt']+'; normalized crop '+canonical(view.get('region',{}).get('normalized'))+'; target point in parent frame '+canonical(view.get('staticWorldProjection',{}).get('centerNormalized'))+'; obstruction unknown\n<image>')
        files.append('data:image/jpeg;base64,'+base64.b64encode(image).decode())
    check_media(validated,images=len(files))
    context=supplied_context(args)
    if context is not None:frame['providedState']=context
    body={'state':with_supplied_context('\n'.join(labels),context),'files':files,'questions':{key:wire_question(q) for key,q in validated.items()}}
    if preflight:return {'status':'preflight-ok','frame':frame,'modelCalls':0,'rawRetained':False}
    if private is not None:private.update(views=[(dict(v),raw) for v,raw in views],artifactIds=[])
    mark('provider-request');started=time.perf_counter()
    response=decide(body,provider,port);elapsed=time.perf_counter()-started
    if provider=='typesafe-cloud':
        model=response.get('providerModel',model)
        if response.get('providerInput'):frame['providerInput']=response['providerInput']
    if response.get('archiveCallId'):frame['archiveCallId']=response['archiveCallId']
    mark('validate-response')
    if not isinstance(response,dict) or set(response.get('answers',{}))!=set(validated):raise ValueError('incomplete model answer')
    answers={key:normalized_answer(q,response['answers'][key]) for key,q in validated.items()}
    measurements=box_pixels(answers,frame,files)
    mark('commit-evidence')
    local=db if db is not None else sqlite3.connect(':memory:')
    try:
        schema(local);ids=append_batch(local,validated,frame,model,response,measurements=measurements)
        layout=batch_layout(local,ids,answers)
    finally:
        if db is None:local.close()
    if measurements:frame['boxMeasurements']=measurements
    mark('complete')
    return {'status':'model_hypothesis','model':model,'provider':provider,'frame':frame,'answers':answers,**layout,'evidenceIds':dict(zip(validated,ids)),'persisted':db is not None,'elapsedSeconds':elapsed,'usage':{k:v for k,v in (response.get('usage') or {}).items() if k in ('input_tokens','output_tokens','total_tokens') and type(v) in (int,float)},'note':'One local typed model judgment from ordered distinct measured camera crops, not synchronized exposure or independent verification. The result contains no raw media.'}

def selected_frame_unavailable(state,source):
    """Expose only the exact authorized camera's existing receipt timestamp."""
    receipt=None
    try:
        from browser_sensor_registry import sources
        enrolled=next((r for r in sources(state,'camera') if r['id']==source),None)
        if enrolled is not None:
            receipt=(enrolled.get('sampledImage') or {}).get('observedAt')
            if receipt is None and enrolled.get('transport')=='enrolled-native-mtls':
                receipt=enrolled.get('lastReceivedAt')
        else:
            raw=json.loads((Path(state)/'segmentation-input'/(source+'.json')).read_text(encoding='utf-8-sig'))
            if raw.get('source')==source:receipt=raw.get('observedAt')
        age=round(time.time()-stamp(receipt),3) if isinstance(receipt,str) else None
        if age is not None and not math.isfinite(age):raise ValueError('receipt age')
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        receipt=age=None
    return {'source':source,'latestReceiptObservedAt':receipt,'latestReceiptAgeSeconds':age,
            'timeBasis':'receiver receipt metadata; not a newly acquired image'}

def ask_selected(args,*,state,provider,port,model,db,decide,diagnostics,preflight,authorized_sources,resolved=None,private=None,replay=None):
    def mark(stage):
        if diagnostics is not None:diagnostics["stage"]=stage
    mark("validate-selected-media")
    if resolved is None and (not isinstance(authorized_sources,list) or not authorized_sources):raise ValueError("authorized sources")
    if replay is not None:
        if resolved is not None or set(args)-{'questions','references','state'} or len(args.get('references',[]))!=1:
            raise ValueError("invalid reference")
    elif resolved is None and (set(args)-{"images","video","questions","state"} or ("images" in args)==("video" in args)):raise ValueError("tool args")
    mode="video" if replay is not None or "video" in args else "selected-images"
    qs=validate_plan([{**q,"source":mode,"region":None} for q in args["questions"]],allowed_sources=[mode])
    context=supplied_context(args)
    if diagnostics is not None:
        boxes=[v for v in qs.values() if v['type']=='box']
        diagnostics.update(mediaMode=mode,stillCount=len(args.get('images') or []),
                           boxCount=len(boxes),indexedBoxCount=sum('imageIndex' in v for v in boxes))
    if mode=="video":
        if replay is not None:
            check_media(qs,videos=1)
            mark("read-recorded-video")
            frame,selected,audio=replay.materialize()
            if audio or not selected:raise ValueError("expected recorded video only")
            if diagnostics is not None:diagnostics.update(referenceCount=1,referenceMode="recorded-video")
        else:
            spec=args["video"]
            if spec["source"] not in authorized_sources:raise ValueError("source")
            check_media(qs,videos=1)
            tr=spec["timeRange"]
            from local_clip_broker import select_clip
            mark("read-video")
            checked={}
            try:
                frame,selected,_=select_clip(state,sources=[spec["source"]],region=spec.get("region"),start_at=tr.get("startAt"),end_at=tr.get("endAt"),duration_seconds=tr.get("durationSeconds"),microphone=False,window_info=checked)
            except (ValueError,RuntimeError) as exc:
                from clip_window import failure
                code,_=failure(exc,checked)
                if diagnostics is not None:
                    diagnostics.update(clipSelectionCode=code,selectionWindow=checked)
                raise
        if diagnostics is not None:
            diagnostics.update(selectedVideoFrames=len(selected),
                               requestedVideoSeconds=round(frame['requestedRange']['durationSeconds'],6))
        selected=sorted(selected,key=lambda pair:stamp(pair[0]["observedAt"]))
        if len(selected)<2:raise ValueError("video needs two observed frames")
        times=[stamp(v["observedAt"]) for v,_ in selected]
        if any(b<=a for a,b in zip(times,times[1:])):raise ValueError("video timestamps")
        from video_clocks import decision_timeline
        timeline=decision_timeline([v for v,_ in selected])
        frame["videoTimeline"]=timeline
        relative=timeline["frameTimesSeconds"]
        duration=timeline["durationSeconds"]
        if diagnostics is not None:diagnostics.update(videoTimeBasis=timeline["modelTimeBasis"])
        body={"state":with_supplied_context("One sampled camera video; observed frames only, gaps and lens or transport epoch changes possible. Do not mistake camera movement or change for object motion.",context),"videos":[{"frames":["data:image/jpeg;base64,"+base64.b64encode(raw).decode() for _,raw in selected],"timestamps":relative,"duration":duration}],"questions":{k:wire_question(q) for k,q in qs.items()}}
    elif resolved is not None:
        from sensory_adapters import selection
        indexed=indexed_targets(qs,len(resolved["views"]),mixed=True)
        frame,labels,files=selection(resolved)
        if diagnostics is not None:
            diagnostics.update(stillCount=len(files),referenceCount=len(args["references"]),sources=resolved["info"]["sources"])
    else:
        specs=args["images"]
        indexed = indexed_targets(qs,len(specs),mixed=True)
        if indexed and provider not in ('systemone-native','typesafe-cloud'):raise ValueError('unsupported provider')
        parents={};views=[];files=[];labels=["Ordered independent current camera images; exposure synchronization is not established."]
        mark("read-selected-images")
        # Do all authorization checks before reading any source. A slow optical
        # check on the first view must not delay the selection of later views.
        for spec in specs:
            if spec["source"] not in authorized_sources:raise ValueError("source")
        wanted=list(dict.fromkeys(spec["source"] for spec in specs))
        read_begin=time.perf_counter()
        if diagnostics is not None:diagnostics.update(requestedViews=len(specs),requestedSources=wanted)
        for source in wanted:
            try:parents[source]=read_frame(source,state)
            except RuntimeError as exc:
                if str(exc)!='fresh exact frame unavailable':raise
                from sensory_adapters import unavailable
                missing=selected_frame_unavailable(state,source)
                if diagnostics is not None:diagnostics.update(failingSource=source,latestReceiptObservedAt=missing['latestReceiptObservedAt'],latestReceiptAgeSeconds=missing['latestReceiptAgeSeconds'],parentReadMs=round((time.perf_counter()-read_begin)*1000,3))
                return {**unavailable('fresh-exact-frame-unavailable'),'selectedImageUnavailable':missing,
                        'note':'A selected current camera had no exact fresh image. No image was sent to the decision provider. Select another currently available source or an explicit stored reference; this is not a negative observation.'}
        parent_times=[p["observedAt"] for p,_ in parents.values()]
        first=min(parent_times,key=stamp);last=max(parent_times,key=stamp)
        span_ms=round((stamp(last)-stamp(first))*1000,3)
        if diagnostics is not None:
            diagnostics.update(parentReadMs=round((time.perf_counter()-read_begin)*1000,3),parentCount=len(wanted),
                               receiverSpanMs=span_ms,requestedViews=len(specs))
        mark("verify-selected-images")
        witness_begin=time.perf_counter()
        is_box=any(q["type"]=="box" for q in qs.values())
        aligned={}
        if not preflight:
            for spec in specs:
                source=spec["source"]
                if source not in aligned and (spec.get("region") is not None or is_box):
                    from spatial_ray_search import retain_exact_frame_witness
                    aligned[source]=retain_exact_frame_witness(state,*parents[source])
        if diagnostics is not None:
            diagnostics.update(witnessCalls=len(aligned),witnessMs=round((time.perf_counter()-witness_begin)*1000,3))
        mark("crop-selected-images")
        if private is not None and not preflight:private.update(views=[],artifactIds=[])
        for i,spec in enumerate(specs):
            source=spec["source"]
            parent,raw=parents[source]
            if not preflight and (spec.get("region") is not None or is_box):
                parent=aligned[source]
            view,image=image_region(parent,raw,spec.get("region"),measure=not preflight)
            if private is not None and not preflight:private["views"].append((dict(view),image))
            views.append(view);files.append("data:image/jpeg;base64,"+base64.b64encode(image).decode())
            labels.append("Image "+str(i)+" camera "+source+" time "+view["observedAt"]+" crop "+canonical(view.get("region"))+"\n<image>")
        identity=digest(canonical(views).encode())
        frame=views[0].copy() if len(views)==1 else {"source":mode,"sources":list(parents),"observedAt":last,"observationInterval":{"firstReceiverObservedAt":first,"lastReceiverObservedAt":last,
          "receiverSpanMs":span_ms,"distinctParents":len(wanted),"synchronization":"receiver arrivals only, not verified simultaneous exposure"},
          "sha256":identity,"frameVersion":mode+":"+identity,"views":views,"timeBasis":"receiver arrival; not synchronized exposure","mode":"current selected images","worldGeometryEligible":False}
    if mode=="selected-images":
        wire={k:wire_question(q) for k,q in qs.items()}
        if indexed:
            body=BoxDispatch(qs,frame,labels,files,wire,context)
            frame["presentationMode"]=body.manifest["mode"]
            if diagnostics is not None:diagnostics.update(nativeImageGroups=len(body.calls))
        else:
            body={"state":with_supplied_context("\n".join(labels),context),"files":files,"questions":wire}
    if context is not None:frame["providedState"]=context
    if diagnostics is not None:diagnostics.update(source=mode,questionCount=len(qs),frameSha256=frame["sha256"])
    if preflight:return {"status":"preflight-ok","frame":frame,"rawRetained":False,"modelCalls":0}
    mark("provider-request");start=time.perf_counter();response=decide(body,provider,port);elapsed=time.perf_counter()-start
    if provider=='typesafe-cloud':
        model=response.get('providerModel',model)
        if response.get('providerInput'):frame['providerInput']=response['providerInput']
    if response.get('archiveCallId'):frame['archiveCallId']=response['archiveCallId']
    mark("validate-response")
    if not isinstance(response,dict) or set(response.get("answers",{}))!=set(qs):raise ValueError("incomplete model answer")
    answers={k:normalized_answer(q,response["answers"][k],frame=frame) for k,q in qs.items()}
    # Report which views the provider saw separately from what the question
    # targeted. Never add these measurements to the provider prompt.
    if mode=='selected-images' and frame.get('views'):
        from image_input_scope import image_inputs
        scope=image_inputs(frame)
        if resolved is not None:
            scope=dict(selectedViews=len(files),viewIndexes='zero-based in frame.views',
                       presentedTogether=not indexed,inputScope='Each box saw its targeted stored still. Other judgments saw the ordered set.' if indexed else 'All ordered stored inputs were presented together.')
        if scope:frame['imageInputScope']=scope
    dispatch=body if isinstance(body,BoxDispatch) else None
    if dispatch:
        answers={k:original_coordinates(a,qs[k]['imageIndex']) if qs[k]['type']=='box' else a
                 for k,a in answers.items()}
    measurable=answers
    if resolved is not None:
        measurable={key:a for key,a in answers.items() if a["type"]=="box"
                    and not resolved["views"][a["imageIndex"]][0].get("annotated")}
    measurements=box_pixels(measurable,frame,files) if mode=="selected-images" else {}
    mark("commit-evidence")
    local=db if db is not None else sqlite3.connect(":memory:")
    try:
        schema(local);ids=append_batch(local,qs,frame,model,response,manifest=dispatch.manifest if dispatch else None,measurements=measurements)
        layout=batch_layout(local,ids,answers)
    finally:
        if db is None:local.close()
    if measurements:frame['boxMeasurements']=measurements
    mark("complete")
    if dispatch and 'sharedQuestionIds' in dispatch.manifest:
        from mixed_stills import public_groups
        public_groups(frame,response['calls'])
        return dict(status="model_hypothesis",model=model,provider=provider,frame=frame,answers=answers,
                    **layout,evidenceIds=dict(zip(qs,ids)),persisted=db is not None,elapsedSeconds=elapsed,
                    usage=response["usage"],nativeImageGroups=len(dispatch.calls),
                    note="Each box saw only its targeted still. Other judgments saw every selected still together. imageIndex selects the original view. Exposures are not synchronized.")
    if dispatch:
        return dict(status="model_hypothesis",model=model,provider=provider,frame=frame,answers=answers,
                    **layout,evidenceIds=dict(zip(qs,ids)),persisted=db is not None,elapsedSeconds=elapsed,
                    usage=response["usage"],nativeImageGroups=len(dispatch.calls),
                    note="Independent localizations. imageIndex selects the original ordered view. Each native call saw one still at providerImageIndex 0. Cross-image identity is unresolved.")
    from timing_support import for_answers
    return {"status":"model_hypothesis","model":model,"provider":provider,"frame":frame,"answers":answers,**for_answers(frame,answers),**layout,"evidenceIds":dict(zip(qs,ids)),"persisted":db is not None,"elapsedSeconds":elapsed,"note":"Typed model judgments on selected source evidence; not established facts. The result contains no raw media."}

def ask_decision(args,*,state=STATE,provider,port,model,db=None,decide=decide_with_provider,diagnostics=None,preflight=False,authorized_sources=None,private=None):
    resolved=None
    if isinstance(args,dict) and 'references' in args:
        from sensory_adapters import resolve,structured,unavailable
        if diagnostics is not None:diagnostics['stage']='resolve-references'
        if set(args)-{'references','questions','state'} or provider not in ('systemone-native','typesafe-cloud'):
            return unavailable('invalid-reference-selection')
        if not isinstance(args.get('questions'),list) or any(not isinstance(q,dict) or 'source' in q or 'region' in q for q in args['questions']):
            raise ValueError('question list')
        explicit=supplied_context(args)
        replay=None
        try:
            refs=args["references"]
            if isinstance(refs,list) and len(refs)==1 and isinstance(refs[0],dict) and set(refs[0])=={'artifactId','format'} and refs[0]['format']=='original':
                from decision_video_reference import video_binding
                replay=video_binding(state,refs[0],authorized_sources)
            if replay is None:resolved=resolve(state,args,authorized_sources)
        except (ImportError,ValueError,KeyError,TypeError,IndexError,OSError,RuntimeError,sqlite3.Error) as exc:
            from sensory_adapters import failure_reason
            return unavailable(failure_reason(exc))
        if replay is not None:
            if any(q.get('type')=='box' or 'imageIndex'in q for q in args['questions']):
                return dict(unavailable('choose-still-for-video-index'),stillLookup={'artifactId':refs[0]['artifactId']},
                  note='For a box or image index, read this video with sense_reference and select its original image IDs from derivedFrom. A video is a single timed input.')
            from media_reference import MediaUnavailable
            try:
                if private is not None:private['_video_delivery_check']=replay.check
                answer=ask_selected(args,state=state,provider=provider,port=port,model=model,db=db,decide=decide,
                     diagnostics=diagnostics,preflight=preflight,authorized_sources=authorized_sources,replay=replay)
            except MediaUnavailable:
                return unavailable('bytes-expired-or-unavailable')
            finally:
                if private is not None:private.pop('_video_delivery_check',None)
            answer.update(newObservation=False,requestMode='exact-video-reference')
            return answer
        if resolved['views']:
            answer=ask_selected(args,state=state,provider=provider,port=port,model=model,db=db,decide=decide,
                                diagnostics=diagnostics,preflight=preflight,authorized_sources=authorized_sources,
                                resolved=resolved)
            answer['newObservation']=False
            if not preflight:
                answer['targetObservations']={q['id']:{'imageIndex':q['imageIndex'],'source':v['source'],
                     'observedAt':v['observedAt'],'timeBasis':'stored reference','evidenceId':answer['evidenceIds'][q['id']]}
                     for q in args['questions'] if 'imageIndex' in q for v,_ in [resolved['views'][q['imageIndex']]]}
            return answer
        if any(q.get('type') in ('box','temporal_grounding') or 'imageIndex' in q for q in args['questions']):
            return unavailable('structured-reference-has-no-images')
        args=structured(args,resolved,explicit)
    if isinstance(args,dict) and ('images' in args or 'video' in args):
        return ask_selected(args,state=state,provider=provider,port=port,model=model,db=db,decide=decide,diagnostics=diagnostics,preflight=preflight,authorized_sources=authorized_sources,private=private)
    if isinstance(args,dict) and args.get('worldRegion') is not None:
        return ask_world(args,state=state,provider=provider,port=port,model=model,db=db,decide=decide,diagnostics=diagnostics,preflight=preflight,authorized_sources=authorized_sources,private=private)
    def mark(stage):
        if diagnostics is not None:diagnostics['stage']=stage
    mark('validate-plan')
    if not isinstance(args,dict) or set(args)-{'source','region','questions','state'}:raise ValueError('tool args')
    if not args.get('source'):
        context,qs,frame=text_plan(args)
        if resolved is not None:
            frame['referenceInputs']=resolved['info']
            if explicit is not None:frame['suppliedState']=explicit
        check_media(qs)
        if preflight:return {'status':'preflight-ok','frame':frame,'modelCalls':0,'rawRetained':False}
        mark('provider-request');started=time.perf_counter()
        body={'state':context,'files':[],'questions':{k:wire_question(q) for k,q in qs.items()}}
        response=decide(body,provider,port)
        if provider=='typesafe-cloud':
            model=response.get('providerModel',model)
            if response.get('providerInput'):frame['providerInput']=response['providerInput']
        if response.get('archiveCallId'):frame['archiveCallId']=response['archiveCallId']
        if set(response.get('answers',{}))!=set(qs):raise ValueError('incomplete model answer')
        return {'status':'model_hypothesis','model':model,'provider':provider,'frame':frame,'answers':{k:normalized_answer(q,response['answers'][k]) for k,q in qs.items()},'persisted':False,'newObservation':False,'elapsedSeconds':time.perf_counter()-started,'note':'Text judgment only. No new sensor observation.'}
    source=args['source'];region=args.get('region')
    # The host supplies the trusted camera list. Legacy direct invocations
    # without that argument keep the original local validation defaults.
    if authorized_sources is not None and (not isinstance(authorized_sources,list)
            or not all(isinstance(x,str) and x for x in authorized_sources)):
        raise ValueError('authorized sources')
    from question_evidence import SOURCES
    allowed=SOURCES if authorized_sources is None else authorized_sources
    if diagnostics is not None:
        diagnostics.update(source=source if source in allowed else 'unknown-source',regionProvided=region is not None,questionCount=len(args['questions']) if isinstance(args.get('questions'),list) else None)
    if not isinstance(args['questions'],list) or any(not isinstance(q,dict) or 'source' in q or 'region' in q for q in args['questions']):raise ValueError('question list')
    plan=[{**q,'source':source,'region':region} for q in args['questions']]
    groups=group(plan,allowed_sources=allowed)
    if len(groups)!=1:raise ValueError('one exact source/region per batch')
    validated=next(iter(groups.values()))
    check_media(validated,images=1)
    if diagnostics is not None:diagnostics['questionTypes']={t:sum(q['type']==t for q in validated.values()) for t in ('noul','choice','score','box','temporal_grounding')}
    # Existing authoritative source-frame broker: pre+post metadata, digest,
    # <=2 s age at acquisition and exact source/epoch/registration.
    mark('read-frame')
    parent,raw=read_frame(source,state)
    if not preflight and (region is not None or any(q["type"]=="box" for q in validated.values())):
        from spatial_ray_search import retain_exact_frame_witness
        parent=retain_exact_frame_witness(state,parent,raw)
    if parent.get('clock',{}).get('sourcePts') is None or not parent['clock'].get('decoderEpoch'):
        # Image may still be real, but source timing is explicitly unverified.
        parent={**parent,'temporalRegistrationVerified':False}
    mark('crop-image')
    frame,image=image_region(parent,raw,region,measure=not preflight)
    if private is not None and not preflight:private.update(views=[(dict(frame),image)],artifactIds=[])
    if diagnostics is not None:diagnostics.update(frameSha256=frame['sha256'],frameObservedAt=frame['observedAt'],imageSize=[frame['width'],frame['height']])
    wire={k:{**q,'region':None} for k,q in validated.items()}
    mark('build-request')
    body=payload(wire,frame,image)
    context=supplied_context(args)
    if context is not None:frame["providedState"]=context;body["state"]=with_supplied_context(body["state"],context)
    if preflight:return {'status':'preflight-ok','frame':frame,'questionTypes':diagnostics.get('questionTypes') if diagnostics else None,'modelCalls':0,'rawRetained':False}
    mark('provider-request')
    started=time.perf_counter()
    response=decide(body,provider,port)
    if provider=='typesafe-cloud':
        model=response.get('providerModel',model)
        if response.get('providerInput'):frame['providerInput']=response['providerInput']
    if response.get('archiveCallId'):frame['archiveCallId']=response['archiveCallId']
    elapsed=time.perf_counter()-started
    mark('validate-response')
    if not isinstance(response,dict) or set(response.get('answers',{}))!=set(validated):raise ValueError('incomplete model answer')
    answers={k:normalized_answer(q,response['answers'][k]) for k,q in validated.items()}
    measurements=box_pixels(answers,frame,[image])
    # Use existing evidence store/ids. Default is read-only observation, no
    # durable mutation; owning planner may explicitly pass its existing store.
    mark('commit-evidence')
    local=db if db is not None else sqlite3.connect(':memory:')
    try:
        schema(local)
        ids=append_batch(local,validated,frame,model,response,measurements=measurements)
        layout=batch_layout(local,ids,answers)
    finally:
        if db is None:local.close()
    if measurements:frame['boxMeasurements']=measurements
    mark('complete')
    return {'status':'model_hypothesis','model':model,'provider':provider,'frame':frame,'answers':answers,
      **layout,'evidenceIds':dict(zip(validated,ids)),'persisted':db is not None,
      'elapsedSeconds':elapsed,'usage':{k:v for k,v in (response.get('usage') or {}).items() if k in ('input_tokens','output_tokens','total_tokens') and type(v) in (int,float)},
      'note':'Exact observed-frame judgment, not established fact. Region is image-local unless a separately verified world projection is provided. The result contains no raw image.'}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--state',type=Path,default=STATE)
    p.add_argument('--provider',required=True)
    p.add_argument('--port',type=int,required=True)
    p.add_argument('--model',required=True)
    p.add_argument('--args',required=True)
    p.add_argument('--authorized-sources',help='trusted dispatcher camera scope')
    p.add_argument('--evidence-db',type=Path,help='trusted dispatcher-owned evidence store; never a model argument')
    p.add_argument('--diagnostics-log',type=Path,default=Path(__file__).with_name('decision-adapter-status.jsonl'))
    p.add_argument('--preflight',action='store_true',help='inspect actual frame and question plan, no model call or evidence commit')
    a=p.parse_args()
    if not 1<=a.port<=65535:raise ValueError('admin configured loopback port')
    diag={'startedAt':dt.datetime.now(dt.timezone.utc).isoformat(),'stage':'open-ledger'};started=time.perf_counter()
    failed=False
    try:
        db=sqlite3.connect(a.evidence_db) if a.evidence_db and not a.preflight else None
        try:
            import contextlib,os
            lock=contextlib.nullcontext()
            if not a.preflight and (os.environ.get('HOUSEBOT_LOCAL_MODEL_RESIDENCY')=='1' or (a.provider=='systemone-native' and a.port==18777)):
                sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'local-decision-bakeoff-stage'))
                from model_residency import resident
                lock=resident('decision')
            # Bind the authorized inputs before waiting. Registration receives
            # selected stills privately after the provider lease and native commit.
            def admitted(body,provider,port):
                queued=time.perf_counter()
                diag.update(stage='residency',preparedAt=dt.datetime.now(dt.timezone.utc).isoformat())
                with lock:
                    ready=time.perf_counter()
                    diag.update(stage='provider-request',leaseAndSwitchMs=round((ready-queued)*1000,3))
                    if '_video_delivery_check'in private:private['_video_delivery_check']()
                    response=decide_with_provider(body,provider,port,model=a.model)
                    diag['providerMs']=round((time.perf_counter()-ready)*1000,3)
                    return response
            allowed=json.loads(a.authorized_sources) if a.authorized_sources else None
            private={}
            out=ask_decision(json.loads(a.args),state=a.state,provider=a.provider,port=a.port,model=a.model,db=db,diagnostics=diag,preflight=a.preflight,authorized_sources=allowed,decide=admitted,private=private)
            if 'providerMs' in diag:
                out['elapsedSeconds']=diag['providerMs']/1000
                out['leaseAndSwitchMs']=diag['leaseAndSwitchMs']
        finally:
            if db is not None:db.close()
        if not a.preflight and out.get('status')=='model_hypothesis':
            from sensory_adapters import attach
            out=attach(a.state,a.evidence_db,'ask_decision',out,allowed_sources=allowed or [],inputs=private or None)
            private.clear()
            if out.get('persisted') and any(v.get('type')=='box' for v in out.get('answers',{}).values()):
                t=time.perf_counter()
                try:
                    from placement_options import candidates
                    from sensory_workspace import config
                    choices=candidates(a.state,out,allowed or [],config())
                    canonical(choices)
                    out.update(choices)
                    diag['placementOptions']=sum(len(x['options']) for x in choices.get('catalog',{}).get('candidates',[]))
                except Exception as err:
                    diag['placementOptionsError']=type(err).__name__
                diag['placementOptionsMs']=round(1000*(time.perf_counter()-t),2)
        if out.get('status')=='unavailable':
            diag.update(status='unavailable',code=out.get('code'))
    except Exception as e:
        failed=True
        allowed={'every box needs an explicit selected image index','every selected image needs a box question','tool args','question list','question count','unknown field','id','primitive','source','subject','attribute','instructions','region','choice criteria','one exact source/region per batch','parent digest mismatch','image dimensions mismatch','empty crop','fresh exact frame unavailable','incomplete model answer','typed response mismatch','choice mismatch','choice distribution','bad probability','incomplete response','score criteria','primitive criteria','noul criteria','box requires exactly one still image','temporal grounding requires one video','box response','temporal response','score response','authorized sources','video needs two observed frames','video timestamps'}
        code=str(e) if str(e) in allowed else type(e).__name__
        if diag.get('stage')=='read-video' and diag.get('clipSelectionCode'):
            # Public error family from clip_window.failure only. No raw exception text.
            code=diag['clipSelectionCode']
        out={'status':'error','error':type(e).__name__,'stage':diag['stage'],'code':code,'note':'Local decision evidence unavailable or invalid; not a negative observation.'}
        if isinstance(e,urllib.error.HTTPError):out['httpStatus']=e.code
        diag.update(status='error',error=out['error'],code=code,httpStatus=out.get('httpStatus'))
    finally:
        diag.update(finishedAt=dt.datetime.now(dt.timezone.utc).isoformat(),elapsedMs=round((time.perf_counter()-started)*1000,2),status=diag.get('status','preflight-ok' if a.preflight else 'ok'))
        try:
            with a.diagnostics_log.open('a',encoding='utf8') as f:f.write(canonical(diag)+'\n')
        except OSError:pass
    print(canonical(out))
    if failed:sys.exit(1)
if __name__=='__main__':main()
