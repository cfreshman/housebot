"""Seated-aware RTMDet person tracks + MediaPipe world landmarks; production-compatible output."""
import argparse, datetime as dt, json, os, queue, sqlite3, subprocess, threading, time
from pathlib import Path

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--detector", required=True)
    p.add_argument("--person-detector",default=r"D:\HousebotModels\pose-benchmark\rtmdet-person\20230831\rtmdet_onnx\rtmdet_nano_8xb32-100e_coco-obj365-person-05d8511e\end2end.onnx")
    p.add_argument("--person-runtime",default=r"D:\HousebotModels\pose-benchmark\runtime")
    p.add_argument("--person-high",type=float,default=.45)
    p.add_argument("--person-low",type=float,default=.25)
    p.add_argument("--person-detection-interval",type=float,default=1.2)
    p.add_argument("--tiling-interval",type=float,default=2.4)
    p.add_argument("--capture-width",type=int,default=1280)
    p.add_argument("--capture-height",type=int,default=720)
    p.add_argument("--replay-dir",help="offline QA only: root of existing source_id/image files")
    p.add_argument("--no-feed",action="store_true",help="numeric-only test mode")
    p.add_argument("--test-no-motion",action="store_true",help="isolated test only: no motion keyframe writes")
    p.add_argument("--seed-db",help="optional read-only continuity source for isolated tests; production uses its own existing DB")

    p.add_argument("--ffmpeg", default="ffmpeg")
    p.add_argument("--fps",type=float,default=1.0)
    p.add_argument("--seconds",type=float,default=15)
    p.add_argument("--source",action="append",required=True,help="source_id=ENV_VAR containing URL")
    args=p.parse_args()
    if args.fps<=0: p.error("fps must be positive")
    if not 0<=args.person_low<=args.person_high<=1: p.error("invalid detector thresholds")
    if args.person_detection_interval<=0: p.error("detection interval must be positive")
    import numpy as np
    import cv2,hashlib
    from rtmdet_seated_candidate import PersonDetector,SeatedTracks,tiled_person_proposals,partial_upper_body,local_track_person_proposals
    from rtmdet_person_detector import _iou
    cv2.setNumThreads(2)
    person_detector=PersonDetector(args.person_detector,args.person_runtime,threads=2)
    feedroot=Path(args.db).parent/'feeds';feedroot.mkdir(exist_ok=True)
    feed_edges=[(11,12),(11,13),(13,15),(12,14),(14,16),(11,23),(12,24),(23,24),(23,25),(25,27),(24,26),(26,28),(27,31),(28,32),(27,29),(28,30),(0,11),(0,12)]
    from camera_motion import CameraMotion
    motion=CameraMotion(Path(args.db).parent / 'calibration')
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import PoseLandmarker, PoseLandmarkerOptions, ObjectDetector, ObjectDetectorOptions, RunningMode
    width,height=args.capture_width,args.capture_height
    previous={}
    stop=threading.Event()
    dbpath=Path(args.db)
    dbpath.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(dbpath)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("""CREATE TABLE IF NOT EXISTS observations (
        id INTEGER PRIMARY KEY, source TEXT NOT NULL, observed_at TEXT NOT NULL,
        received_monotonic_ns INTEGER NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS observation_source_time ON observations(source,observed_at)")
    db.commit()
    sources={}
    def seed_recent_tracks(trackset,src,now):
        # Numeric, source-local continuity only. Revalidate via a fresh detector AND pose;
        # cache_ids deliberately stays empty, so prior pose never appears as new output.
        con=None
        try:
            con=sqlite3.connect("file:"+str(Path(args.seed_db or args.db))+"?mode=ro",uri=True)
            cut=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(seconds=6)).isoformat()
            rows=con.execute("SELECT observed_at,payload FROM observations WHERE source=? AND kind='pose' AND observed_at>=? ORDER BY observed_at DESC LIMIT 40",(src,cut)).fetchall()
            for stamp,payload in rows:
                q=json.loads(payload)
                if not q.get("model","").startswith("rtmdet_nano_person") or not q.get("poses"):continue
                cm=q.get("camera_motion",{})
                if cm.get("status")=="moved" or cm.get("consecutiveMoved",0)>=2:break
                if q.get("frame_width") is None or q.get("frame_height") is None:continue
                for c in q.get("candidates",[]):
                    if not c.get("accepted") or c.get("inside_display") or not c.get("track_id"):continue
                    b=c.get("box",[])
                    if len(b)!=4:continue
                    b=(b[0]*width,b[1]*height,b[2]*width,b[3]*height)
                    if b[2]-b[0]<20 or b[3]-b[1]<25:continue
                    i=int(c["track_id"])
                    trackset.tracks[i]={"box":b,"score":float(c["person_score"]),"last_pose":now,"last_strong":now}
                    trackset.next_id=max(trackset.next_id,i+1)
                if trackset.tracks:return len(trackset.tracks)
        except (OSError,ValueError,sqlite3.Error):pass
        finally:
            if con is not None:con.close()
        return 0
    for spec in args.source:
        src,var=spec.split("=",1)
        if not args.replay_dir and not os.environ.get(var): p.error("missing source environment variable: "+var)
        if src in sources: p.error("duplicate source")
        sources[src]={"url":os.environ.get(var),"queue":queue.Queue(maxsize=1),"proc":None,"id":src}
    def read_frames(state):
        size=width*height*3
        q=state["queue"]
        if args.replay_dir:
            paths=sorted((Path(args.replay_dir)/state["id"]).glob("*.jpg"))
            for path in paths:
                if stop.is_set():break
                raw=cv2.imread(str(path))
                if raw is None:continue
                frame=cv2.cvtColor(cv2.resize(raw,(width,height)),cv2.COLOR_BGR2RGB)
                item=(dt.datetime.now(dt.timezone.utc).isoformat(),time.monotonic_ns(),frame.tobytes())
                while not stop.is_set():
                    try:q.put(item,timeout=.1);break
                    except queue.Full:pass
                stop.wait(1/args.fps)
            return
        while not stop.is_set():
            proc=None
            try:
                proc=subprocess.Popen([args.ffmpeg,"-hide_banner","-loglevel","error","-nostdin","-threads","1",
                    "-rw_timeout","10000000","-rtmp_live","live","-rtmp_buffer","0","-fflags","nobuffer","-flags","low_delay","-analyzeduration","500000","-probesize","100000","-i",state["url"],"-an","-sn","-dn",
                    "-filter_threads","1","-vf",f"fps={args.fps},scale={width}:{height}",
                    "-pix_fmt","rgb24","-f","rawvideo","pipe:1"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                state["proc"]=proc
                while not stop.is_set():
                    data=proc.stdout.read(size)
                    if len(data)!=size: break
                    record=(dt.datetime.now(dt.timezone.utc).isoformat(),time.monotonic_ns(),data)
                    try: q.put_nowait(record)
                    except queue.Full:
                        try:q.get_nowait()
                        except queue.Empty:pass
                        try:q.put_nowait(record)
                        except queue.Full:pass
            finally:
                if proc:
                    if proc.poll() is None:proc.terminate()
                    try:proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:proc.kill()
                state["proc"]=None
            stop.wait(3)
    threads=[]
    for state in sources.values():
        t=threading.Thread(target=read_frames,args=(state,),daemon=True);t.start();threads.append(t)
    tally={src:{"frames":0,"person_detected":0,"inference_ms_total":0} for src in sources}
    started=time.monotonic()
    opts=PoseLandmarkerOptions(base_options=BaseOptions(model_asset_path=args.model),
         running_mode=RunningMode.IMAGE,num_poses=1,min_pose_detection_confidence=0.35,min_pose_presence_confidence=0.35)
    det_opts=ObjectDetectorOptions(base_options=BaseOptions(model_asset_path=args.detector),running_mode=RunningMode.IMAGE,category_allowlist=["tv"],score_threshold=0.25,max_results=8)
    try:
        with PoseLandmarker.create_from_options(opts) as model, ObjectDetector.create_from_options(det_opts) as detector:
            while args.seconds<=0 or time.monotonic()-started<args.seconds:
                any_frame=False
                for src,state in sources.items():
                    try:stamp,mono,data=state["queue"].get_nowait()
                    except queue.Empty:continue
                    any_frame=True
                    frame=np.frombuffer(data,dtype=np.uint8).reshape(height,width,3)
                    image=mp.Image(image_format=mp.ImageFormat.SRGB,data=frame)
                    t0=time.monotonic()
                    state=previous.get(src)
                    if state is None:
                        state={"last_detection":0,"displays":[],"tracks":SeatedTracks(),"registration_generation":None,"last_tiling":0}
                        state["seeded_tracks"]=0 if args.replay_dir else seed_recent_tracks(state["tracks"],src,time.monotonic())
                    trackset=state["tracks"]
                    now=time.monotonic()
                    has_recent_track=any(now-t["last_pose"]<=trackset.pose_ttl for t in trackset.tracks.values())
                    recover_early=has_recent_track and state.get("last_pose_count",0)==0 and now-state["last_detection"]>=.25
                    refresh=now-state["last_detection"]>=args.person_detection_interval or recover_early
                    if refresh:
                        strong,weak=person_detector.detect(frame,args.person_low,args.person_high)
                        # Generic adaptive full-image tiling, not hardcoded workspace ROIs.
                        # A weak unresolved proposal may be a second person, even if another person is already strong.
                        strong,weak=local_track_person_proposals(person_detector,frame,trackset,strong,weak,args.person_low,args.person_high)
                        uncertain=not strong or any(score>=.30 and not any(_iou(box,b)>.35 for b,_ in strong) for box,score in weak)
                        tile_meta=[]
                        ran_tiles=uncertain and now-state["last_tiling"]>=args.tiling_interval
                        if ran_tiles:
                            strong,weak,tile_meta=tiled_person_proposals(person_detector,frame,args.person_low,args.person_high,base=(strong,weak))
                            state["last_tiling"]=now
                        proposals=trackset.proposals(now,strong,weak)
                        for proposal in proposals:
                            match=next((m for m in tile_meta if _iou(proposal["box"],m["box"])>.65),None)
                            if match: proposal["tile_meta"]=match
                        state["tiled"]=bool(ran_tiles)
                        state["tile_promotions"]=len(tile_meta)
                        state["detector_raw_counts"]={"strong_or_promoted":len(strong),"weak":len(weak)}

                        displays=[]
                        def append_displays(obj,offset=0):
                            for d in obj.detections:
                                b=d.bounding_box;c=d.categories[0]
                                if c.category_name=="tv" and c.score>=.35:
                                    displays.append((b.origin_x+offset,b.origin_y,b.origin_x+b.width+offset,b.origin_y+b.height))
                        append_displays(detector.detect(image))
                        if not strong and proposals:
                            for tx0,tx1 in [(0,width//2),(width//2,width),(width//4,3*width//4)]:
                                tile=frame[:,tx0:tx1].copy()
                                append_displays(detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=tile)),tx0)
                        state["last_detection"]=now
                        state["displays"]=displays
                        state["unconfirmed_count"]=max(0,len(weak)-sum(q["kind"]=="weak_confirmed_track" for q in proposals))
                    else:
                        proposals=trackset.proposals(now)
                        displays=state["displays"]
                    boxes=[(q["box"],q["score"]) for q in proposals]
                    def area(box):return max(0,box[2]-box[0])*max(0,box[3]-box[1])
                    def inter(a,b):return max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
                    poses=[]; poses_world=[]; candidates=[]; used=[]
                    pose_track_ids=[]
                    for proposal in sorted(proposals,key=lambda q:q["score"],reverse=True):
                        box,score=proposal["box"],proposal["score"]
                        if any(inter(box,prev)/max(1,area(box)+area(prev)-inter(box,prev))>.45 for prev in used):continue
                        used.append(box)
                        x,y,x2,y2=box; bw=x2-x;bh=y2-y
                        inside=any(inter(box,tv)/max(1,area(box))>.82 and area(box)<.8*area(tv) for tv in displays)
                        # A fresh high-confidence detector box may be matched to an already
                        # confirmed person; "strong" is evidence quality, not a new identity.
                        confirmed_prior=proposal["id"] in trackset.tracks
                        promoted=bool(proposal.get("tile_meta"))
                        # First try original crop; on an unobserved/partial subject, enlarge context.
                        result=None
                        for padx,padt,padb in ((.25,.20,.20),(.50,.30,.45),(.35,.15,.80)):
                            x0=max(0,int(x-bw*padx));x1=min(width,int(x2+bw*padx))
                            y0=max(0,int(y-bh*padt));y1=min(height,int(y2+bh*padb))
                            crop=frame[y0:y1,x0:x1].copy()
                            if crop.size==0:continue
                            result=model.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=crop))
                            if not result.pose_landmarks:continue
                            lm=result.pose_landmarks[0]
                            vv=sum((l.visibility or 0)>.4 for l in lm)
                            cc=sum((lm[j].visibility or 0)>.4 for j in (11,12,13,14,15,16,23,24))
                            partial,_=partial_upper_body(lm)
                            if (vv>=18 and cc>=5 and (not promoted or partial)) or (partial and (confirmed_prior or promoted)):break
                        if result is None:continue
                        for pose_index,landmarks in enumerate(result.pose_landmarks):
                            visible=sum((l.visibility or 0)>.4 for l in landmarks)
                            core=sum((landmarks[j].visibility or 0)>.4 for j in (11,12,13,14,15,16,23,24))
                            partial,upper_confident=partial_upper_body(landmarks)
                            # A new full-frame strong proposal retains existing criteria. New multi-ROI
                            # consensus requires coherent upper-body evidence. Existing valid tracks may
                            # continue with observed head/shoulders/arm/torso even if lower limbs are hidden.
                            full_ok=visible>=18 and core>=5 and (confirmed_prior or proposal["kind"]=="strong" or score>=.35 or visible>=24)
                            accepted=not inside and ((full_ok and (not promoted or partial)) or
                                       (partial and (confirmed_prior or promoted)))
                            raw_score=proposal.get("tile_meta",{}).get("raw_score",score)
                            candidates.append({"person_score":round(raw_score,3),"visible_joints":visible,
                                               "partial_upper_body":partial,"upper_confident_joints":upper_confident,
                                               "confirmed_prior_track":confirmed_prior,
                                               "tile_consensus":proposal.get("tile_meta"),
                                               "core_joints":core,"inside_display":inside,"accepted":accepted,
                                               "track_id":proposal["id"],"proposal_kind":proposal["kind"],
                                               "box":[x/width,y/height,x2/width,y2/height]})
                            if not accepted:continue
                            refined_box=box
                            good=[l for l in landmarks if (l.visibility or 0)>.4 and (l.presence or 0)>.4]
                            if good:
                                xs=[x0+l.x*(x1-x0) for l in good];ys=[y0+l.y*(y1-y0) for l in good]
                                nx0=max(0,int(min(xs)-.15*bw));nx1=min(width,int(max(xs)+.15*bw))
                                ny0=max(0,int(min(ys)-.15*bh));ny1=min(height,int(max(ys)+.15*bh))
                                if nx1-nx0>20 and ny1-ny0>30:
                                    # During occlusion, upper-body points alone must not collapse
                                    # the tracking ROI to the face. Keep observed detector context.
                                    if partial and not full_ok:
                                        refined_box=(min(x,nx0),min(y,ny0),max(x2,nx1),max(y2,ny1))
                                    else:refined_box=(nx0,ny0,nx1,ny1)
                            if not trackset.accept_pose(proposal,refined_box,now):continue
                            pose_track_ids.append(proposal["id"])
                            if pose_index<len(result.pose_world_landmarks):
                                poses_world.append([{"x":l.x,"y":l.y,"z":l.z,"visibility":l.visibility,"presence":l.presence}
                                                    for l in result.pose_world_landmarks[pose_index]])
                            else:poses_world.append([])
                            poses.append([{"x":(x0+l.x*(x1-x0))/width,"y":(y0+l.y*(y1-y0))/height,
                                           "z":l.z*(x1-x0)/width,"visibility":l.visibility,"presence":l.presence}
                                          for l in landmarks])
                    motion_result={"status":"numeric test, no motion keyframes"} if args.test_no_motion else motion.observe(src,stamp,frame,[box for box,_ in boxes]+displays)
                    generation=motion_result.get("registrationGeneration")
                    prior_generation=state["registration_generation"]
                    if motion_result.get("consecutiveMoved")==2 or (prior_generation is not None and generation!=prior_generation):
                        trackset.clear()
                        state["last_detection"]=0
                    state["registration_generation"]=generation
                    state["last_pose_count"]=len(poses)
                    previous[src]=state
                    elapsed=(time.monotonic()-t0)*1000
                    payload={"frame_width":width,"frame_height":height,"poses":poses,"poses_world":poses_world,"world_landmark_space":"inferred body-relative 3D (camera coordinate orientation; not stereo room positions)",
                             "camera_motion":motion_result,"candidates":candidates,"display_boxes":[[x/width,y/height,x2/width,y2/height] for x,y,x2,y2 in displays],
                             "coordinate_system":"normalized image; not calibrated world position",
                             "time_basis":"receiver_arrival","transport":"rtmp_buffer_0_low_delay","model":"rtmdet_nano_person + mediapipe_pose_landmarker_full_crop_v7_continuity_tracks",
                             "seeded_prior_tracks":state.get("seeded_tracks",0),"detector_raw_counts":state.get("detector_raw_counts",{}),"adaptive_tiling":state.get("tiled",False),"tile_promotions":state.get("tile_promotions",0),
                             "pose_track_ids":pose_track_ids,"unconfirmed_person_proposals":state.get("unconfirmed_count",0),"person_detection_refreshed":refresh,
                             "inference_ms":round(elapsed,3)}
                    # One ephemeral local annotated JPEG, paired to exactly these detected landmarks.
                    try:
                        if args.no_feed: raise ValueError("feed disabled")
                        thumb=cv2.resize(frame,(960,540));color=(255,94,47)
                        for pose in poses:
                            pts=[(int(l['x']*960),int(l['y']*540)) for l in pose];good=[min(l.get('visibility') or 0,l.get('presence') or 0)>.45 for l in pose]
                            for a,b in feed_edges:
                                if good[a] and good[b]:cv2.line(thumb,pts[a],pts[b],color,2,cv2.LINE_AA)
                            for j in (0,11,12,13,14,15,16,23,24,25,26,27,28,29,30,31,32):
                                if good[j]:cv2.circle(thumb,pts[j],3,color,-1,cv2.LINE_AA)
                        ok,jpg=cv2.imencode('.jpg',cv2.cvtColor(thumb,cv2.COLOR_RGB2BGR),[cv2.IMWRITE_JPEG_QUALITY,82])
                        if ok:
                            raw=jpg.tobytes();im=feedroot/f'{src}.jpg';tmp=feedroot/f'{src}.jpg.tmp';tmp.write_bytes(raw);tmp.replace(im);meta=feedroot/f'{src}.json';mt=feedroot/f'{src}.json.tmp';mt.write_text(json.dumps({'source':src,'observedAt':stamp,'width':960,'height':540,'detections':len(poses),'sha256':hashlib.sha256(raw).hexdigest()},separators=(',',':')));mt.replace(meta)
                    except (OSError,ValueError):pass
                    db.execute("INSERT INTO observations(source,observed_at,received_monotonic_ns,kind,payload) VALUES(?,?,?,?,?)",
                               (src,stamp,mono,"pose",json.dumps(payload,separators=(",",":"))))
                    db.commit()
                    stat=tally[src];stat["frames"]+=1;stat["person_detected"]+=bool(poses);stat["inference_ms_total"]+=elapsed
                if not any_frame:
                    time.sleep(.025)
    finally:
        stop.set()
        for state in sources.values():
            proc=state["proc"]
            if proc and proc.poll() is None:proc.terminate()
        for t in threads:t.join(timeout=3)
        db.close()
    print(json.dumps({src:{**stat,"mean_inference_ms":round(stat["inference_ms_total"]/max(1,stat["frames"]),1)}
                      for src,stat in tally.items()}))

if __name__=="__main__": main()




