"""OpenVINS replay provider for an immutable, completed Housebot capture.
Only standard sensor I/O and receipt bookkeeping. No derived clock or pose inference.
"""
import argparse, csv, hashlib, json, math, os, subprocess, time
from pathlib import Path

ENGINE_REV="69488123ed9362dd44b6f28e7f4680abbff1442b"
def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as r:
        for chunk in iter(lambda:r.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()
def read(p):return json.loads(p.read_text())
def put(p,obj):
    tmp=p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj,indent=2,allow_nan=False))
    tmp.replace(p)
def input_file(root, value):
    p=(root/value).resolve()
    if not p.is_relative_to(root.resolve()) or not p.is_file():raise ValueError("missing or external input file")
    return p
def replay(folder, binary=None):
    folder=folder.resolve();out=folder/"reconstruction";out.mkdir(exist_ok=True)
    manifest=folder/"vio-input.json"
    receipt=out/"native-vio-status.json"
    result={"provider":"openvins","engineRevision":ENGINE_REV,"mapModified":False,"worldRegistration":None}
    def finish(status,reason=None,**extra):
        result.update(status=status,reason=reason,**extra);put(receipt,result);return result
    if not manifest.exists():
        old=out/"inertial-index.json"
        stats=read(old) if old.exists() else {}
        return finish("visual-fallback","no timestamp-associated calibrated camera/IMU replay input",priorExposureTimeVerified=stats.get("exposureTimeVerified"),priorMotionSamples=stats.get("motionSamples"))
    try:
        m=read(manifest);result["inputSha256"]=sha(manifest)
        if m["format"]!="housebot.vio-replay.v1":raise ValueError("unknown input format")
        if m["clock"]["cameraTimestampKind"]!="sensor-sample" or m["clock"]["imuTimestampKind"]!="sensor-sample":raise ValueError("camera or IMU timestamp is not from sensor samples")
        if not m["clock"]["domainId"] or not m["clock"]["synchronizationEvidence"]:raise ValueError("no common clock evidence")
        if m["imuUnits"]!={"angularRate":"rad/s","acceleration":"m/s^2"}:raise ValueError("IMU SI units required")
        if not m["calibration"]["source"] or not m["calibration"]["id"]:raise ValueError("no calibration provenance")
        count=m["cameraCount"]
        if type(count)!=int or count not in (1,2):raise ValueError("camera count unsupported")
        root=(folder/m.get("inputRoot",".")).resolve()
        # inputRoot is selected by the authorized local replay caller, never an uploaded value.
        if not root.is_relative_to(folder.resolve()):raise ValueError("input root outside capture")
        config=input_file(root,m["calibration"]["estimatorConfig"])
        for f,digest in m["calibration"]["files"].items():
            if sha(input_file(root,f))!=digest:raise ValueError("calibration hash mismatch")
        if not m["calibration"]["files"] or m["calibration"]["estimatorConfig"] not in m["calibration"]["files"]:raise ValueError("calibration config not bound")
        imu=input_file(root,m["imu"]["path"]);frames=input_file(root,m["frames"]["path"])
        if sha(imu)!=m["imu"]["sha256"] or sha(frames)!=m["frames"]["sha256"]:raise ValueError("sample list digest mismatch")
        # Capture-frame paths are exact associations to decoded/recorded image samples.
        # No nearest-neighbor inference. Rebase timestamp not needed (common nanoseconds).
        work=out/"native-vio";work.mkdir(exist_ok=True)
        frame_list=work/"frames.txt"
        first_imu=last_imu=None;imu_count=0
        for row in imu.read_text().splitlines():
            a=row.split();n=int(a[0]);v=list(map(float,a[1:]))
            if len(v)!=6 or not all(map(math.isfinite,v)) or (last_imu is not None and n<=last_imu):raise ValueError("invalid/nonmonotonic IMU rows")
            if first_imu is None:first_imu=n
            last_imu=n;imu_count+=1
        first=last=None;frames_count=0
        with frame_list.open("w") as dst:
            with frames.open() as src:
                for line in src:
                    a=json.loads(line);n=a["sampleTimeNs"]
                    if type(n)!=int or (last is not None and n<=last):raise ValueError("invalid/nonmonotonic camera timestamps")
                    files=[input_file(root,x) for x in a["images"]]
                    if len(files)!=count or any("\t" in str(p) or "\n" in str(p) for p in files):raise ValueError("invalid camera bundle")
                    if first is None:first=n
                    last=n;frames_count+=1
                    dst.write(str(n)+"\t"+"\t".join(map(str,files))+"\n")
        if not frames_count or not imu_count or first_imu>first or last_imu<=last:raise ValueError("IMU does not bracket camera interval")
    except (KeyError,TypeError,ValueError,OSError,IndexError) as e:return finish("visual-fallback",str(e))
    if not binary:return finish("provider-unavailable","native provider not configured on this worker",cameraFrames=frames_count,imuSamples=imu_count)
    poses=work/"poses.txt";timing=work/"timing.csv"
    start=time.monotonic()
    try:
        with (work/"engine.log").open("w") as log:
            r=subprocess.run([str(binary),str(config),str(imu),str(frame_list),str(poses),str(timing)],stdout=log,stderr=subprocess.STDOUT,check=False,timeout=900)
        if r.returncode!=0:return finish("visual-fallback","native estimator did not complete",engineExit=r.returncode)
        # Pose convention is identical to official ROS1Visualizer. Metric local frame;
        # global Housebot map is neither identified nor updated by this receipt.
        rows=[]
        for line in poses.read_text().splitlines():
            row=list(map(float,line.split()))
            if len(row)!=8 or not all(map(math.isfinite,row)):raise ValueError("invalid native pose")
            rows.append(row)
        if not rows:return finish("visual-fallback","native estimator not initialized")
        timings=list(csv.DictReader(timing.open()))
        if len(timings)!=frames_count:raise ValueError("native estimator did not process every camera row")
        return finish("local-vio-candidate",sampleClockDomain=m["clock"]["domainId"],calibrationId=m["calibration"]["id"],cameraFrames=frames_count,imuSamples=imu_count,poseCount=len(rows),metricUnit="m",poseConvention="OpenVINS raw ROS1Visualizer IMU state: local frame position and JPL quaternion xyzw, timestamp in IMU clock seconds",poses="native-vio/poses.txt",posesSha256=sha(poses),timing="native-vio/timing.csv",timingSha256=sha(timing),elapsedSeconds=time.monotonic()-start)
    except (OSError,ValueError,subprocess.TimeoutExpired) as e:return finish("visual-fallback",str(e))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("capture",type=Path);p.add_argument("--binary",type=Path,default=None)
    a=p.parse_args();print(json.dumps(replay(a.capture,a.binary),indent=2))
