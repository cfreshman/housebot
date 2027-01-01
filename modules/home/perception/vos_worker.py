"""Local-only persistent VOS subprocess protocol (one model, independent camera streams).
stdin/stdout JSONL, raw JPEG bytes passed once in memory; no disk frame save.
Caller registry owns IDs and exact detector observation provenance. No network listener.
"""
import argparse,base64,hashlib,io,json,sys,time,contextlib
from PIL import Image
import numpy as np
from pathlib import Path
def decode(r,h,w):
    assert r["encoding"]=="row-major one-runs start,length" and (r["height"],r["width"])==(h,w)
    m=np.zeros(h*w,dtype=np.bool_)
    for start,n in r["runs"]:
        assert isinstance(start,int) and isinstance(n,int) and 0<=start<=start+n<=h*w
        m[start:start+n]=True
    return m.reshape(h,w)
def encode(m):
    flat=m.ravel().astype(np.int8)
    d=np.diff(np.concatenate(([0],flat,[0])))
    st=np.flatnonzero(d==1);en=np.flatnonzero(d==-1)
    return {"encoding":"row-major one-runs start,length","width":m.shape[1],"height":m.shape[0],"runs":np.stack([st,en-st],1).tolist()}
def main():
    a=argparse.ArgumentParser();a.add_argument("--engine",choices=["sam2","cutie"],required=True);args=a.parse_args()
    # Redirect all third-party stdout logging to stderr to preserve JSON protocol.
    with contextlib.redirect_stdout(sys.stderr):
        import torch
        torch.set_num_threads(2)
        if args.engine=="sam2":from stream_sam2 import Stream,model
        else:from stream_cutie import Stream,model
        start=time.perf_counter();p=model()
    streams={};epochs={}
    print(json.dumps({"type":"ready","engine":args.engine,"loadSeconds":time.perf_counter()-start,"device":str(p.device)}),flush=True)
    for line in sys.stdin:
        tag=None;source=None
        try:
            q=json.loads(line);tag=q.get("requestId")
            source=q["source"]; assert source in ("living","kitchen")
            epoch=q["epoch"];seq=int(q["seq"]);stamp=float(q["captureTs"])
            if source not in streams:streams[source]=Stream(p)
            s=streams[source]
            if q.get("reset"):
                s.reset(epoch);epochs[source]=epoch
            if source not in epochs:epochs[source]=epoch
            if epoch!=epochs[source]:raise ValueError("epoch mismatch; explicit reset required")
            raw=base64.b64decode(q["jpeg"],validate=True)
            sha=hashlib.sha256(raw).hexdigest();assert sha==q["frameSha256"]
            rgb=np.array(Image.open(io.BytesIO(raw)).convert("RGB"));h,w=rgb.shape[:2]
            seeds={int(id):decode(r,h,w) for id,r in q.get("seeds",{}).items()}
            retire=[int(id) for id in q.get("retire",[])]
            with contextlib.redirect_stdout(sys.stderr):
                result=s.step(rgb,epoch=epoch,seq=seq,capture_ts=stamp,seeds=seeds,retire=retire)
            masks={str(id):encode(m) for id,m in result.pop("masks",{}).items()}
            print(json.dumps({"type":"result","requestId":tag,"source":source,"frameSha256":sha,"engine":args.engine,**result,"masks":masks},separators=(",",":")),flush=True)
        except Exception as e:
            # Failed inference invalidates that stream's temporal memory; don't continue stale.
            if "source" in locals() and source in streams:
                streams.pop(source,None);epochs.pop(source,None)
            print(json.dumps({"type":"error","requestId":tag,"error":type(e).__name__+": "+str(e),"needsSeed":True}),flush=True)
if __name__=="__main__":main()


