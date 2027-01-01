"""Optional Moonshine shadow decoder. Same ordered session grammar as the incumbent.
No microphone, listener, live activation, new archive, or synthetic padding.
Every PCM packet carries the canonical existing audio observation for those exact bytes.
"""
from __future__ import annotations
import argparse, base64, hashlib, json, sys, time
from collections import OrderedDict
from pathlib import Path

MODEL = "moonshine-v2-tiny-streaming-en-quantized_26_11_02"
RATE = 16000
MAX_CHUNK = 64000
MAX_BYTES = RATE * 2 * 600

def validate_packet(msg, pcm):
    o = msg["observation"]
    s = o["sourceTime"]
    if (o["mediaType"] != "audio" or s["timebaseNumerator"] != 1
        or s["timebaseDenominator"] != RATE or not isinstance(s["value"], int)
        or not isinstance(s["endValue"], int) or s["endValue"] - s["value"] != len(pcm) // 2
        or o["blobId"] != "sha256:" + hashlib.sha256(pcm).hexdigest()):
        raise ValueError("Observation does not identify exact PCM")
    for key in ("sensorId","streamId","captureEpoch","observationId"):
        if not isinstance(o.get(key),str) or not o[key]:
            raise ValueError("Observation is missing provenance")
    return o,s

class Session:
    def __init__(self, transcriber, session):
        self.session=session
        self.stream=transcriber.create_stream(update_interval=.5)
        self.lines=OrderedDict()
        self.stream.add_listener(self.on_event)
        self.stream.start()
        self.total=0
        self.part=0
        self.anchor=None
        self.end=None
        self.first=None
        self.ids=[]
        self.was_closed=False

    def on_event(self,event):
        line=getattr(event,"line",None)
        if line is not None:
            # Keep one current hypothesis per actual model line, not concatenated partials.
            line_id=getattr(line,"id",getattr(line,"line_id",None))
            if line_id is None:
                line_id=getattr(line,"start_time",None)
            if line_id is not None:
                self.lines[line_id]=line.text

    def current(self):
        return " ".join(text for text in self.lines.values() if text).strip()

    def close(self):
        if not self.was_closed:
            self.was_closed=True
            self.stream.close()

    def offer(self,msg):
        import numpy as np
        if msg.get("part") != self.part:
            raise ValueError("Missing or out-of-order PCM")
        b=base64.b64decode(msg["samples"],validate=True)
        if not b or len(b)%2 or len(b)>MAX_CHUNK or self.total+len(b)>MAX_BYTES:
            raise ValueError("Invalid PCM bytes")
        o,s=validate_packet(msg,b)
        identity=(o["sensorId"],o["streamId"],o["captureEpoch"],s["domainId"])
        if self.anchor is None:
            self.anchor=identity
            self.first=s["value"]
        elif identity != self.anchor or s["value"] != self.end:
            raise ValueError("Noncontiguous observation; cannot compare same stream")
        self.end=s["endValue"]
        self.ids.append(o["observationId"])
        started=time.perf_counter()
        pcm=np.frombuffer(b,dtype="<i2").astype(np.float32)/32768.
        self.stream.add_audio(pcm.tolist(),RATE)
        self.total+=len(b)
        self.part+=1
        return {"session":self.session,"part":msg["part"],"bytes":self.total,
                "text":self.current(),"nativeWallMs":round((time.perf_counter()-started)*1000,3),
                "sourceObservationId":o["observationId"]}

    def finish(self,msg):
        if msg.get("part") != self.part or msg.get("bytes") != self.total or not self.total:
            raise ValueError("Incomplete recorded byte lattice")
        started=time.perf_counter()
        out=self.stream.stop()
        text=" ".join(line.text for line in out.lines).strip() if out else self.current()
        receipt={"session":self.session,"bytes":self.total,"final":True,"text":text,
                 "nativeWallMs":round((time.perf_counter()-started)*1000,3),
                 "source":{"sensorId":self.anchor[0],"streamId":self.anchor[1],
                           "captureEpoch":self.anchor[2],"domainId":self.anchor[3],
                           "sampleStart":self.first,"sampleEnd":self.end,
                           "observationIds":self.ids}}
        self.close()
        return receipt

def main():
    from moonshine_voice import Transcriber,ModelArch
    p=argparse.ArgumentParser()
    p.add_argument("model",type=Path)
    args=p.parse_args()
    with Transcriber(args.model,ModelArch.TINY_STREAMING) as t:
        print(json.dumps({"ready":True,"model":MODEL,"shadow":True}),flush=True)
        session=None
        for line in sys.stdin:
            try:
                msg=json.loads(line)
                action=msg["action"];sid=msg["session"]
                if action=="start":
                    if session is not None:raise ValueError("Decoder busy")
                    session=Session(t,sid)
                    response={"session":sid,"started":True}
                elif session is None or sid!=session.session:
                    if action=="cancel":response={"session":sid,"cancelled":True}
                    else:raise ValueError("No matching shadow session")
                elif action=="chunk":response=session.offer(msg)
                elif action=="finish":
                    response=session.finish(msg);session=None
                elif action=="cancel":
                    session.close();session=None
                    response={"session":sid,"cancelled":True}
                else:raise ValueError("Unknown session operation")
            except (ValueError,KeyError,TypeError) as e:
                if session is not None:session.close()
                session=None
                response={"error":"Invalid or noncontiguous shadow input","kind":type(e).__name__}
            except Exception as e:
                if session is not None:session.close()
                session=None
                response={"error":"Shadow decoder unavailable","kind":type(e).__name__}
            print(json.dumps(response,ensure_ascii=False),flush=True)

if __name__=="__main__":main()
