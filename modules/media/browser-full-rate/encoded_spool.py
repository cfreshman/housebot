"""Durable encoded spool candidate, independently from decoder and cold drain."""
import hashlib,heapq,json,os,struct,threading
from pathlib import Path
HEADER=struct.Struct('>I')
class CapacityError(ValueError):pass
class PacketSpool:
 def __init__(self,root,max_bytes,*,deferred=None):
  self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True);self.limit=int(max_bytes);self.lock=threading.RLock();self.heap=[];self.inflight=False;self.bytes=0;self.committed=0
  if deferred is not None:
   # Windows directory entries already carry file sizes. Charge the complete
   # incumbent backlog before permitting any write, without reopening each file
   # under the WHIP controller lock. Only the rolling store defers indexing.
   with os.scandir(self.root) as entries:
    for item in entries:
     if item.name.endswith('.ready'):
      info=item.stat()
      self.bytes+=info.st_size;deferred.append((info.st_mtime_ns,item.name))
   return
  for p in self.root.glob('*.ready'):
   m=self.metadata(p);self.bytes+=p.stat().st_size;heapq.heappush(self.heap,(m.get('archiveIndexUtc',0),p.name))
 def add(self,meta,body):
  if hashlib.sha256(body).hexdigest()!=meta.get('sha256'):raise ValueError('native packet digest mismatch')
  identity=meta.get('packetIdentity')
  if not isinstance(identity,str) or not identity:raise ValueError('missing packet identity')
  stable=hashlib.sha256(identity.encode()).hexdigest();p=self.root/(stable+'.ready');tmp=self.root/(stable+'.partial');header=json.dumps(meta,separators=(',',':'),allow_nan=False).encode();record=HEADER.pack(len(header))+header+body
  with self.lock:
   if p.exists():
    old_m,old_b=self.read(p)
    if old_m!=meta or old_b!=body:raise ValueError('immutable packet identity conflict')
    return {'durable':True,'duplicate':True,'bytes':len(record)}
   if self.bytes+len(record)>self.limit:raise CapacityError('encoded spool full; exact missing packet identity must be recorded')
   with tmp.open('wb') as f:f.write(record);f.flush();os.fsync(f.fileno())
   os.replace(tmp,p);self.bytes+=len(record);heapq.heappush(self.heap,(meta.get('archiveIndexUtc',0),p.name))
   return {'durable':True,'duplicate':False,'bytes':len(record)}
 @staticmethod
 def metadata(p):
  with p.open('rb') as f:
   n=HEADER.unpack(f.read(HEADER.size))[0]
   if not 0<n<=1_000_000:raise ValueError('invalid spool header')
   return json.loads(f.read(n))
 def read(self,p):
  raw=p.read_bytes();n=HEADER.unpack(raw[:HEADER.size])[0]
  if not 0<n<=1_000_000 or len(raw)<HEADER.size+n:raise ValueError('invalid spool envelope')
  m=json.loads(raw[HEADER.size:HEADER.size+n]);b=raw[HEADER.size+n:]
  if hashlib.sha256(b).hexdigest()!=m.get('sha256'):raise ValueError('spool digest mismatch')
  return m,b
 def drain_one(self,commit):
  with self.lock:
   if self.inflight or not self.heap:return False
   key=self.heap[0];p=self.root/key[1];self.inflight=True
  try:
   m,b=self.read(p)
   if not commit(m,b):return False
   with self.lock:
    size=p.stat().st_size;p.unlink();self.bytes-=size
    if self.heap[0]==key:heapq.heappop(self.heap)
    else:self.heap.remove(key);heapq.heapify(self.heap)
    self.committed+=1
   return True
  finally:
   with self.lock:self.inflight=False
