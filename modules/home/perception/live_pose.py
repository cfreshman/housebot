"""Small replayable live-pose adapter; timestamps are receiver arrival times, not camera clock."""
import argparse, datetime as dt, json, os, queue, sqlite3, subprocess, threading, time
from pathlib import Path

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--ffmpeg", default="ffmpeg")
    p.add_argument("--fps",type=float,default=1.0)
    p.add_argument("--seconds",type=float,default=15)
    p.add_argument("--source",action="append",required=True,help="source_id=ENV_VAR containing URL")
    args=p.parse_args()
    if args.fps<=0: p.error("fps must be positive")
    import numpy as np
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import PoseLandmarker, PoseLandmarkerOptions, RunningMode
    width,height=480,270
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
                    "-rw_timeout","10000000","-i",state["url"],"-an","-sn","-dn",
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
         running_mode=RunningMode.IMAGE,num_poses=2,min_pose_detection_confidence=0.5)
    try:
        with PoseLandmarker.create_from_options(opts) as model:
            while args.seconds<=0 or time.monotonic()-started<args.seconds:
                any_frame=False
                for src,state in sources.items():
                    try:stamp,mono,data=state["queue"].get_nowait()
                    except queue.Empty:continue
                    any_frame=True
                    frame=np.frombuffer(data,dtype=np.uint8).reshape(height,width,3)
                    image=mp.Image(image_format=mp.ImageFormat.SRGB,data=frame)
                    t0=time.monotonic()
                    result=model.detect(image)
                    elapsed=(time.monotonic()-t0)*1000
                    poses=[]
                    for landmarks in result.pose_landmarks:
                        poses.append([{"x":l.x,"y":l.y,"z":l.z,"visibility":l.visibility,
                                       "presence":l.presence} for l in landmarks])
                    payload={"frame_width":width,"frame_height":height,"poses":poses,
                             "coordinate_system":"normalized image; not calibrated world position",
                             "time_basis":"receiver_arrival","model":"mediapipe_pose_landmarker_lite",
                             "inference_ms":round(elapsed,3)}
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
