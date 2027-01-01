"""Video-only TS filter: preserve camera H264 PES, PCR, PTS and TS continuity.
No frame decoding, recording, network beyond loopback. Reject unsupported PMT."""
import socket,time,json,sys
from pathlib import Path

def crc32mpeg(data):
    crc=0xffffffff
    for c in data:
        crc^=c<<24
        for _ in range(8):
            crc=((crc<<1)^0x04c11db7 if crc&0x80000000 else crc<<1)&0xffffffff
    return crc

def payload(p):
    afc=(p[3]>>4)&3
    if afc==1:return 4
    if afc==3:return 5+p[4]
    return 188

def section(p):
    q=payload(p)
    if not p[1]&0x40 or q>=187:return None
    q+=1+p[q]
    if q+3>188:return None
    n=3+(((p[q+1]&15)<<8)|p[q+2])
    if q+n>188:return None
    s=p[q:q+n]
    return (q,s) if crc32mpeg(s)==0 else None

class Filter:
    def __init__(self):
        self.pmt=set();self.keep=set();self.pmts=0;self.video=0;self.invalid=0
    def packet(self,p):
        if len(p)!=188 or p[0]!=0x47:return None
        pid=((p[1]&31)<<8)|p[2]
        if pid==0:
            x=section(p)
            if x:
                s=x[1]
                for j in range(8,len(s)-4,4):
                    if s[j] or s[j+1]:self.pmt.add(((s[j+2]&31)<<8)|s[j+3])
            return p
        if pid in self.pmt:
            x=section(p)
            if not x:self.invalid+=1;return None
            q,s=x
            if s[0]!=2:self.invalid+=1;return None
            n=12+(((s[10]&15)<<8)|s[11]); head=bytearray(s[:n]); entries=[]
            pcr=((s[8]&31)<<8)|s[9]
            while n+5<=len(s)-4:
                e=n+5+(((s[n+3]&15)<<8)|s[n+4])
                if e>len(s)-4:self.invalid+=1;return None
                if s[n]==0x1b:entries.append(s[n:e])
                n=e
            if not entries or n!=len(s)-4:self.invalid+=1;return None
            keep={((e[1]&31)<<8)|e[2] for e in entries}
            if pcr not in keep and pcr!=8191:self.invalid+=1;return None
            self.keep=keep
            body=head+b"".join(entries);length=len(body)+4-3
            body[1]=(body[1]&0xf0)|((length>>8)&15);body[2]=length&255
            body+=crc32mpeg(body).to_bytes(4,"big")
            self.pmts+=1
            return p[:q]+body+b"\xff"*(188-q-len(body))
        if pid in self.keep:self.video+=1;return p
        return None
    def datagram(self,d):
        if len(d)%188:return b""
        return b"".join(x for i in range(0,len(d),188) if (x:=self.packet(d[i:i+188])) is not None)
def main():
    source=int(sys.argv[1]);dest=int(sys.argv[2]);limit=float(sys.argv[3]) if len(sys.argv)>3 else 0
    rx=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);rx.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,2*1024*1024);rx.bind(("127.0.0.1",source));rx.settimeout(1)
    tx=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);f=Filter();start=time.monotonic();last=start
    while not limit or time.monotonic()-start<limit:
        try:d,_=rx.recvfrom(65535)
        except socket.timeout:continue
        out=f.datagram(d)
        if out:tx.sendto(out,("127.0.0.1",dest))
        if time.monotonic()-last>5:
            print(json.dumps(dict(pmt=f.pmts,videoPackets=f.video,invalidPmt=f.invalid,videoPids=sorted(f.keep))),flush=True);last=time.monotonic()
if __name__=="__main__":main()
