"""Explicit last-endpoint replay from the same local cleaned audio ring.

Only local PCM returned to the authorized receiver process. No model or
filesystem recording, no source fallback, no silence insertion.
"""
import argparse,base64,datetime as dt,io,json,sys,wave
from pathlib import Path
SOURCE="pc-mic-echo-cancelled"
MAX_WINDOW_MS=30000

def parse_ms(value):
    return dt.datetime.fromisoformat(value.replace("Z","+00:00")).timestamp()*1000

def obtain(broker,state,start_ms,end_ms):
    if type(start_ms) is not int or type(end_ms) is not int or not 0<end_ms-start_ms<=MAX_WINDOW_MS:
        raise ValueError("Invalid bounded replay window")
    start,end=start_ms/1000,end_ms/1000
    # The pink ring may preserve tagged pass-through for sensing; voice replay
    # admits only windows whose entire PCM is explicitly verified clean.
    items=[]
    for item in broker.audio_disk_samples(state,start,end,SOURCE):
        meta=item[1];q=meta.get("processing") or {}
        if q.get("schema")==1 and q.get("fullyVerified") is True and q.get("sampleCount")==meta.get("sampleCount") and q.get("passthroughSamples")==0 and q.get("partialCoverageSamples")==0:items.append(item)
    groups=[];last=None
    for item in items:
        hop,_=broker._audio_join(last,item) if last is not None else (None,"start")
        if hop is None:groups.append([])
        groups[-1].append(item);last=item
    spans=[]
    for group in groups:
        data,meta=broker.make_audio(group,start,end,source=SOURCE)
        if not data:continue
        if meta.get("otherRunsNotReturned") or meta.get("source")!=SOURCE:
            raise ValueError("Unexpected audio lineage")
        with wave.open(io.BytesIO(data),"rb") as w:
            if w.getframerate()!=16000 or w.getnchannels()!=1 or w.getsampwidth()!=2:
                raise ValueError("Unexpected PCM format")
            pcm=w.readframes(w.getnframes())
        if len(pcm)!=2*meta["sampleCount"]:
            raise ValueError("Audio coverage length mismatch")
        spans.append(dict(startAt=meta["actualStartAt"],endAt=meta["actualEndAt"],
                          sampleCount=meta["sampleCount"],pcmBase64=base64.b64encode(pcm).decode("ascii"),
                          source=SOURCE,stitchVersion=meta.get("stitchVersion"),
                          cadenceOnlyJoins=meta["runs"][meta["selectedRun"]].get("cadenceOnlyJoins",0)))
    spans.sort(key=lambda x:parse_ms(x["startAt"]))
    return dict(source=SOURCE,requestedStartMs=start_ms,requestedEndMs=end_ms,spans=spans,
                timeBasis="Same broker callback-estimated timestamps and verified PCM overlap; no inserted silence.")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--broker-dir",required=True,type=Path);p.add_argument("--state",required=True,type=Path)
    p.add_argument("--start-ms",required=True,type=int);p.add_argument("--end-ms",required=True,type=int)
    a=p.parse_args();sys.path.insert(0,str(a.broker_dir.resolve()))
    import local_clip_broker
    print(json.dumps(obtain(local_clip_broker,a.state,a.start_ms,a.end_ms),separators=(",",":")))
if __name__=="__main__":main()
