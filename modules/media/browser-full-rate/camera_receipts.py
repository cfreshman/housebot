"""Independent sampled image/encoded video receipts for a single enrolled camera.
No source exposure synchronization or derived decoder count is invented.
"""
import json,threading,os,time,hashlib,re
from pathlib import Path
from datetime import datetime
ID=re.compile(r'^browser-[0-9a-f]{24}$')
def atomic(p,doc):
 p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_name(p.name+'.'+str(os.getpid())+'.tmp');tmp.write_text(json.dumps(doc,separators=(',',':'),allow_nan=False),encoding='utf8')
 # Windows Station may briefly hold an ordinary shared-reader handle. Preserve
 # atomic replacement and retry only the transient sharing violation.
 try:
  for attempt in range(6):
   try:tmp.replace(p);return
   except PermissionError:
    if attempt==5:raise
    time.sleep(.01*(2**attempt))
 finally:
  if tmp.exists():tmp.unlink(missing_ok=True)
def fresh(t,age=5):
 try:return -.5<=time.time()-datetime.fromisoformat(t).timestamp()<=age
 except (ValueError,TypeError):return False
class CameraReceipts:
 def __init__(self,state,config,ring_put):self.state=Path(state);self.config=config;self.ring_put=ring_put;self.lock=threading.RLock();self.docs={}
 def entry(self,source):
  if not ID.fullmatch(source):raise ValueError('Paired source identity invalid')
  prior=self.docs.get(source)
  if prior:return prior
  # Historic on-disk values are not a fresh proof after worker restart.
  p=self.state/'local-camera-sensors'/(source+'.json')
  try:
   x=json.loads(p.read_text());sample=x.get('sampledImage') if x.get('id')==source else None
  except (OSError,ValueError):sample=None
  doc={'schema':1,'id':source,'kind':'camera','displayName':source,'transport':'paired-browser-e2e','sampleTargetHz':2,'worldGeometryEligible':False,'clockSynchronization':'unverified','localPreviewPort':self.config['previewPort'],'retentionSeconds':604800,'encodedVideo':{'ready':False}}
  if isinstance(sample,dict):doc['sampledImage']=sample
  self.docs[source]=doc;return doc
 def _write(self,source,doc):
  s=doc.get('sampledImage') or {};e=doc.get('encodedVideo') or {};doc['transport']='paired-browser-dual' if e.get('ready') is True else 'paired-browser-e2e'
  doc.update(lastReceivedAt=s.get('observedAt'),width=s.get('width'),height=s.get('height'),lastSequence=s.get('sequence'),streamEpoch=s.get('epoch'),lastFrameSha256=s.get('sha256'),lastFrameBytes=s.get('bytes'))
  atomic(self.state/'local-camera-sensors'/(source+'.json'),doc)
  return json.loads(json.dumps(doc))
 def sampled(self,source,m,body):
  if m.get('source')!=source or hashlib.sha256(body).hexdigest()!=m.get('sha256'):raise ValueError('sample receipt invalid')
  self.ring_put(source,m,body)
  c=m['captureClock']
  with self.lock:
   d=self.entry(source);d['sampledImage']={'observedAt':m['observedAt'],'sequence':c['sequence'],'epoch':c['streamEpoch'],'width':m['width'],'height':m['height'],'sha256':m['sha256'],'bytes':len(body),'basis':'Independent original browser JPEG, exact capture callback and PC receipt retained in archive.'};return self._write(source,d)
 def encoded(self,source,epoch,path,r):
  with self.lock:
   d=self.entry(source);prior=d.get('encodedVideo') or {}
   if prior.get('epoch')==epoch and prior.get('packetsReceived',0)>r.get('packetsReceived',0):
    if r.get('ready') is False:
     d['encodedVideo']={k:v for k,v in prior.items() if k!='senderStats'};d['encodedVideo']['ready']=False;return self._write(source,d)
    return json.loads(json.dumps(d))
   ready=r.get('ready') is True and r.get('epoch')==epoch and r.get('packetsReceived',0)>0 and r.get('continuousDecodeCalls')==0 and fresh(r.get('observedAt'))
   d['encodedVideo']={'ready':ready,'protocol':r.get('codec'),'path':path,'rtspPort':self.config['rtspPort'],'whepPort':self.config['whipPort'],'observedAt':r.get('observedAt'),'epoch':epoch,'width':r.get('width'),'height':r.get('height'),'packetsReceived':r.get('packetsReceived',0),'receivePacketRate':r.get('packetRate'),'continuousDecodeCalls':0,'encodedPayloadBytes':r.get('encodedPayloadBytes',0),'archiveGaps':r.get('archiveGaps',0),'retentionSeconds':self.config['encodedRetentionSeconds'],'basis':'Native encoded packets, not decoded frames or synchronized exposure.',**({'senderStats':r['senderStats']} if ready and isinstance(r.get('senderStats'),dict) else {})}
   return self._write(source,d)
 def stopped(self,source,epoch):
  with self.lock:
   d=self.entry(source);old=d.get('encodedVideo') or {}
   if old.get('epoch')==epoch:d['encodedVideo']={**old,'ready':False};return self._write(source,d)
   return json.loads(json.dumps(d))

