"""Rolling compressed native packets, kept on explicitly configured D spool.
Expiry is confined to the exact source's own ready envelope files; JPEG long
retention remains the existing independent archive. No Box transcoding.
"""
import json,heapq,time,threading
from encoded_spool import PacketSpool
class RollingEncodedStore(PacketSpool):
 def __init__(self,root,max_bytes,retention):
  pending=[];super().__init__(root,max_bytes,deferred=pending);self.retention=int(retention)
  if not 60<=self.retention<=86400:raise ValueError('invalid rolling retention')
  self.indexed=threading.Event();self.index_error=None
  if pending:
   threading.Thread(target=self._recover,args=(pending,),name='rolling-packet-index',daemon=True).start()
  else:self.indexed.set()
 def _recover(self,pending):
  # mtime only schedules older files first. Exact archived timestamps alone
  # determine expiry. Never hold the write lock during cold metadata reads.
  try:
   for _,name in sorted(pending):
    try:
     t=self.metadata(self.root/name)['archiveIndexUtc']
     with self.lock:heapq.heappush(self.heap,(t,name))
    except Exception as exc:
     # Keep malformed records on disk and fully charged. An archive read
     # must fail explicitly instead of returning an incomplete time window.
     if self.index_error is None:self.index_error=exc
  finally:self.indexed.set()
 def _wait_index(self):
  self.indexed.wait()
  if self.index_error is not None:raise self.index_error
 def drain_one(self,commit):
  self._wait_index()
  return super().drain_one(commit)
 def expire(self,now=None):
  if now is not None:self._wait_index()
  cutoff=(time.time() if now is None else now)-self.retention;removed=0
  with self.lock:
   while self.heap and self.heap[0][0]<cutoff and not self.inflight:
    _,name=self.heap[0];p=self.root/name;size=p.stat().st_size;p.unlink();heapq.heappop(self.heap);self.bytes-=size;removed+=1
  return removed
 def add(self,m,b):
  self.expire();return super().add(m,b)
 def record_gap(self,record):
  # Bounded metadata log is source scoped and never contains raw content.
  p=self.root/'latest-gap.json';p.write_text(json.dumps(record,separators=(',',':')),encoding='utf8')
 def read_window(self,start,end):
  self._wait_index()
  with self.lock:names=[name for ts,name in self.heap if start<=ts<=end]
  for name in sorted(names,key=lambda n:self.metadata(self.root/n)['archiveIndexUtc']):
   try:yield self.read(self.root/name)
   except FileNotFoundError:continue
