"""Small replayable live-pose adapter; timestamps are receiver arrival times, not camera clock."""
import argparse, datetime as dt, json, os, queue, sqlite3, subprocess, threading, time
from pathlib import Path

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--detector", required=True)
    p.add_argument("--ffmpeg", default="ffmpeg")
    p.add_argument("--fps",type=float,default=1.0)
    p.add_argument("--seconds",type=float,default=15)
    p.add_argument("--source",action="append",required=True,help="source_id=ENV_VAR containing URL")
    args=p.parse_args()
    if args.fps<=0: p.error("fps must be positive")
    import numpy as np
    import cv2,hashlib
    feedroot=Path(args.db).parent/'feeds';feedroot.mkdir(exist_ok=True)
    feed_edges=[(11,12),(11,13),(13,15),(12,14),(14,16),(11,23),(12,24),(23,24),(23,25),(25,27),(24,26),(26,28),(27,31),(28,32),(27,29),(28,30),(0,11),(0,12)]
    from camera_motion import CameraMotion
    motion=CameraMotion(Path(args.db).parent / 'calibration')
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import PoseLandmarker, PoseLandmarkerOptions, ObjectDetector, ObjectDetectorOptions, RunningMode
    width,height=1280,720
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
    for spec in args.source:
        src,var=spec.split("=",1)
        if not os.environ.get(var): p.error("missing source environment variable: "+var)
        if src in sources: p.error("duplicate source")
        sources[src]={"url":os.environ[var],"queue":queue.Queue(maxsize=1),"proc":None}
    def read_frames(state):
        size=width*height*3
        q=state["queue"]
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
    det_opts=ObjectDetectorOptions(base_options=BaseOptions(model_asset_path=args.detector),running_mode=RunningMode.IMAGE,category_allowlist=["person","tv"],score_threshold=0.25,max_results=8)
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
                    state=previous.get(src,{"last_detection":0,"boxes":[],"displays":[]})
                    if time.monotonic()-state["last_detection"]>=1.2:
                        obj=detector.detect(image)
                        boxes=[]; displays=[]
                        for d in obj.detections:
                            b=d.bounding_box; c=d.categories[0]
                            box=(b.origin_x,b.origin_y,b.origin_x+b.width,b.origin_y+b.height)
                            if c.category_name=="tv" and c.score>=.35:displays.append(box)
                            elif c.category_name=="person":boxes.append((box,c.score))
                        if not any(score>=.35 for box,score in boxes):
                            for tx0,tx1 in [(0,width//2),(width//2,width),(width//4,3*width//4)]:
                                tile=frame[:,tx0:tx1].copy()
                                tr=detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=tile))
                                for d in tr.detections:
                                    b=d.bounding_box;c=d.categories[0]
                                    box=(b.origin_x+tx0,b.origin_y,b.origin_x+b.width+tx0,b.origin_y+b.height)
                                    if c.category_name=="person":boxes.append((box,c.score))
                                    elif c.category_name=="tv" and c.score>=.35:displays.append(box)
                        state={"last_detection":time.monotonic(),"boxes":boxes,"displays":displays}
                    else:
                        boxes=state["boxes"];displays=state["displays"]
                    next_boxes=[]
                    def area(box):return max(0,box[2]-box[0])*max(0,box[3]-box[1])
                    def inter(a,b):return max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
                    poses=[]; poses_world=[]; candidates=[]; used=[]
                    for box,score in sorted(boxes,key=lambda x:x[1],reverse=True):
                        if any(inter(box,prev)/max(1,area(box)+area(prev)-inter(box,prev))>.45 for prev in used):continue
                        if score<.30:continue
                        used.append(box)
                        x,y,x2,y2=box; bw=x2-x;bh=y2-y
                        inside=any(inter(box,tv)/max(1,area(box))>.82 and area(box)<.8*area(tv) for tv in displays)
                        x0=max(0,int(x-bw*.25));x1=min(width,int(x2+bw*.25))
                        y0=max(0,int(y-bh*.20));y1=min(height,int(y2+bh*.20))
                        crop=frame[y0:y1,x0:x1].copy()
                        if crop.size==0:continue
                        result=model.detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=crop))
                        for pose_index,landmarks in enumerate(result.pose_landmarks):
                            visible=sum((l.visibility or 0)>.4 for l in landmarks)
                            core=sum((landmarks[j].visibility or 0)>.4 for j in (11,12,13,14,15,16,23,24))
                            accepted=not inside and visible>=18 and core>=5 and (score>=.35 or visible>=24)
                            candidates.append({"person_score":round(score,3),"visible_joints":visible,
                                               "core_joints":core,"inside_display":inside,"accepted":accepted,
                                               "box":[x/width,y/height,x2/width,y2/height]})
                            if not accepted:continue
                            good=[l for l in landmarks if (l.visibility or 0)>.4 and (l.presence or 0)>.4]
                            if good:
                                xs=[x0+l.x*(x1-x0) for l in good];ys=[y0+l.y*(y1-y0) for l in good]
                                nx0=max(0,int(min(xs)-.15*bw));nx1=min(width,int(max(xs)+.15*bw))
                                ny0=max(0,int(min(ys)-.15*bh));ny1=min(height,int(max(ys)+.15*bh))
                                if nx1-nx0>20 and ny1-ny0>30: next_boxes.append(((nx0,ny0,nx1,ny1),score))
                            if pose_index<len(result.pose_world_landmarks):
                                poses_world.append([{"x":l.x,"y":l.y,"z":l.z,"visibility":l.visibility,"presence":l.presence}
                                                    for l in result.pose_world_landmarks[pose_index]])
                            else:poses_world.append([])
                            poses.append([{"x":(x0+l.x*(x1-x0))/width,"y":(y0+l.y*(y1-y0))/height,
                                           "z":l.z*(x1-x0)/width,"visibility":l.visibility,"presence":l.presence}
                                          for l in landmarks])
                    motion_result=motion.observe(src,stamp,frame,[box for box,_ in boxes]+displays)
                    state["boxes" ]=next_boxes
                    previous[src]=state
                    elapsed=(time.monotonic()-t0)*1000
                    payload={"frame_width":width,"frame_height":height,"poses":poses,"poses_world":poses_world,"world_landmark_space":"inferred body-relative 3D (camera coordinate orientation; not stereo room positions)",
                             "camera_motion":motion_result,"candidates":candidates,"display_boxes":[[x/width,y/height,x2/width,y2/height] for x,y,x2,y2 in displays],
                             "coordinate_system":"normalized image; not calibrated world position",
                             "time_basis":"receiver_arrival","transport":"rtmp_buffer_0_low_delay","model":"efficientdet_lite0 + mediapipe_pose_landmarker_full_crop_v4_world_landmarks",
                             "inference_ms":round(elapsed,3)}
                    # One ephemeral local annotated JPEG, paired to exactly these detected landmarks.
                    try:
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



