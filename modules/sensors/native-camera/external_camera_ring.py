"""Bounded 30-second original-quality external camera ring (local RAM only)."""
import hashlib,json,re,struct,time
from datetime import datetime
from multiprocessing import shared_memory
SLOTS=64;SLOT_BYTES=400_000;HEADER=struct.Struct('<QII');OWNED={}
def name(src):
    if not isinstance(src,str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,63}',src):raise ValueError('source')
    return 'housebot_external_camera_v1_'+src
def own(src):
    if src not in OWNED:
        try:OWNED[src]=shared_memory.SharedMemory(name=name(src),create=True,size=SLOTS*SLOT_BYTES)
        except FileExistsError:OWNED[src]=shared_memory.SharedMemory(name=name(src),create=False)
    return OWNED[src]
def put(src,meta,body):
    data=json.dumps(meta,separators=(',',':'),allow_nan=False).encode()
    if len(data)+len(body)+HEADER.size>SLOT_BYTES or hashlib.sha256(body).hexdigest()!=meta.get('sha256'):raise ValueError('Invalid live camera frame')
    sh=own(src);pos=(meta['captureClock']['sequence']%SLOTS)*SLOT_BYTES;seq=time.time_ns()&~1
    HEADER.pack_into(sh.buf,pos,seq|1,len(data),len(body));sh.buf[pos+HEADER.size:pos+HEADER.size+len(data)]=data
    sh.buf[pos+HEADER.size+len(data):pos+HEADER.size+len(data)+len(body)]=body;struct.pack_into('<Q',sh.buf,pos,seq)
    for i in range(SLOTS):
        p=i*SLOT_BYTES;stamp,_,_=HEADER.unpack_from(sh.buf,p)
        if stamp and not stamp&1 and time.time()-stamp/1e9>30:
            struct.pack_into('<Q',sh.buf,p,stamp|1);sh.buf[p:p+SLOT_BYTES]=bytes(SLOT_BYTES)
def frames(src,start,end):
    try:sh=shared_memory.SharedMemory(name=name(src),create=False)
    except FileNotFoundError:return []
    out=[]
    try:
        for i in range(SLOTS):
            p=i*SLOT_BYTES;seq,n,b=HEADER.unpack_from(sh.buf,p)
            if not seq or seq&1 or not n or not b or HEADER.size+n+b>SLOT_BYTES or time.time()-seq/1e9>30:continue
            data=bytes(sh.buf[p+HEADER.size:p+HEADER.size+n])
            try:m=json.loads(data);t=float(m.get('archiveIndexUtc',datetime.fromisoformat(m['observedAt']).timestamp()))
            except (ValueError,KeyError,TypeError):continue
            if m.get('source')!=src or not start<=t<=end:continue
            raw=bytes(sh.buf[p+HEADER.size+n:p+HEADER.size+n+b])
            if struct.unpack_from('<Q',sh.buf,p)[0]!=seq or hashlib.sha256(raw).hexdigest()!=m.get('sha256'):continue
            out.append((t,m,raw))
    finally:sh.close()
    return sorted(out,key=lambda x:x[0])
def latest(src,age=2.0):
    now=time.time();rows=frames(src,now-age,now+.25);return rows[-1] if rows else None
def close(src):
    sh=OWNED.pop(src,None)
    if sh:sh.close()

