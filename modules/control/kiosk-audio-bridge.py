"""Loopback-only authenticated browser PCM source. Run under active group ownership.

No browser/system routing changes. Chrome's own tabCapture suppresses direct
playback for the selected tab and closes capture if this bridge disconnects.
"""
import argparse,base64,hmac,json,math,socket,struct,sys,time,uuid
from array import array
from pathlib import Path
HEAD=struct.Struct("<I");GROUP=struct.Struct("<QII");LIMIT=16000
def read_exact(stream,n):
    data=bytearray()
    while len(data)<n:
        part=stream.read(n-len(data))
        if not part:raise EOFError("local native host disconnected")
        data.extend(part)
    return bytes(data)
def read_message(stream):
    size,=HEAD.unpack(read_exact(stream,4))
    if not 2<=size<=LIMIT:raise ValueError("invalid local frame length")
    m=json.loads(read_exact(stream,size))
    if type(m) is not dict:raise ValueError("invalid local message")
    return m
def reply(stream,m):
    b=json.dumps(m,separators=(",",":")).encode()
    if len(b)>LIMIT:raise ValueError("oversize reply")
    stream.write(HEAD.pack(len(b))+b);stream.flush()
def session_auth(msg,secret):
    epoch=msg.get("epoch")
    try:valid_epoch=str(uuid.UUID(epoch))==epoch
    except (ValueError,TypeError,AttributeError):valid_epoch=False
    return msg.get("type")=="auth" and isinstance(msg.get("token"),str) and hmac.compare_digest(msg["token"],secret) and valid_epoch
class Clock:
    """Estimate source capture schedule from real native receipt and exact worklet frame index.
    Native QPC is original receipt, not acoustic emission nor browser capture timestamp.
    Preserve contiguous source PCM in one ordered timeline. Transport lag is
    reported separately rather than silently discarding audio.
    """
    def __init__(self):self.anchor=None;self.seq=-1;self.sample_end=-1;self.stamp_end=-1;self.receipt=-1;self.metrics={}
    def packet(self,m,epoch,now_ns):
        if m.get("type")!="pcm" or m.get("epoch")!=epoch or m.get("rate")!=48000 or type(m.get("frames")) is not int or not 1<=m["frames"]<=960:raise ValueError("invalid browser source packet")
        seq,frame,received=m.get("sequence"),m.get("firstFrame"),m.get("receivedQpcNs");frames=m["frames"];duration=round(frames*1e9/48000)
        if any(type(x) is not int for x in (seq,frame,received)) or seq<=self.seq or frame<max(0,self.sample_end) or received>now_ns+5_000_000 or received<self.receipt:raise ValueError("invalid browser source clock")
        pcm=base64.b64decode(m.get("pcmBase64",""),validate=True)
        if len(pcm)!=frames*8:raise ValueError("invalid PCM size")
        data=array("f");data.frombytes(pcm)
        if sys.byteorder!="little":data.byteswap()
        if not all(math.isfinite(x) for x in data):raise ValueError("nonfinite audio")
        offset=round(frame*1e9/48000);candidate=received-duration
        if self.anchor is None:self.anchor=candidate-offset
        stamp=self.anchor+offset
        # Keep continuous worklet frames continuous. Only a genuine source
        # sample-index gap may establish a new anchor; preserve its missing
        # sample duration. The group mixer can rebuffer ordered late packets.
        gap=frame-self.sample_end if self.sample_end>=0 else 0
        if self.stamp_end>=0:
            stamp=self.stamp_end+round(gap*1e9/48000)
            if gap and candidate-stamp>50_000_000:
                stamp=candidate
            self.anchor=stamp-offset
        self.seq=seq;self.sample_end=frame+frames;self.stamp_end=stamp+duration;self.receipt=received
        self.metrics={"receivedToBridgeMs":round((now_ns-received)/1e6,3),
                      "sourceScheduleLagMs":round((candidate-stamp)/1e6,3),"sourceGapFrames":gap}
        return seq,GROUP.pack(stamp,frames,0)+pcm
def serve(config,out=None):
    out=out or sys.stdout.buffer
    secret=config.get("token");port=config.get("port")
    if not isinstance(secret,str) or len(secret)!=64 or any(x not in "0123456789abcdef" for x in secret) or type(port) is not int or not 1024<=port<=65535:raise ValueError("invalid local enrollment")
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as server:
        # Windows exclusive bind prevents another local service sharing this port.
        if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):server.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        server.bind(("127.0.0.1",port));server.listen(1)
        header={"type":"origin-stereo-pcm","format":"f32le","channels":2,"rate":48000,"source":"managed-kiosk-tab","clockBasis":"browser relative sample clock anchored to actual native QPC receipt estimate; no acoustic timestamp"}
        out.write(json.dumps(header,separators=(",",":")).encode()+b"\n");out.flush()
        while True:
            client,_=server.accept()
            with client:
                client.settimeout(3)
                try:
                    with client.makefile("rwb",buffering=0) as stream:
                        msg=read_message(stream)
                        if not session_auth(msg,secret):continue
                        epoch=msg["epoch"];clock=Clock();reply(stream,{"type":"ready"})
                        while True:
                            seq,block=clock.packet(read_message(stream),epoch,time.perf_counter_ns())
                            out.write(block);out.flush()
                            reply(stream,{"type":"ack","sequence":seq,"accepted":True,**clock.metrics})
                except (EOFError,OSError,ValueError,TypeError,KeyError):continue
def main():
    p=argparse.ArgumentParser();p.add_argument("--config",required=True,type=Path);a=p.parse_args()
    serve(json.loads(a.config.read_text(encoding="utf-8-sig")))
if __name__=="__main__":main()
