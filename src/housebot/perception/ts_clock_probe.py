"""MPEG-TS timing-only inspector. Never retain packet or media payloads."""
import collections,datetime as dt,json,time,threading,uuid,pathlib,os
VIDEO={0x1b:'H264',0x24:'HEVC',0x02:'MPEG2'}
def pts5(v):
 if len(v)<5 or not all(v[i]&1 for i in (0,2,4)):return None
 return ((v[0]>>1&7)<<30)|(v[1]<<22)|((v[2]>>1)<<15)|(v[3]<<7)|(v[4]>>1)
def pcr6(v):return ((v[0]<<25)|(v[1]<<17)|(v[2]<<9)|(v[3]<<1)|(v[4]>>7))*300+((v[4]&1)<<8|v[5])
def utc5(v):
 if len(v)<5:return None
 try:
  bcd=lambda x:10*(x>>4)+(x&15)
  return (dt.datetime(1858,11,17,tzinfo=dt.timezone.utc)+dt.timedelta(days=(v[0]<<8)|v[1],hours=bcd(v[2]),minutes=bcd(v[3]),seconds=bcd(v[4]))).isoformat()
 except ValueError:return None
class TsClockProbe:
 def __init__(self,source):
  self.source=source;self.epoch=uuid.uuid4().hex;self.pmt=set();self.streams={};self.pcr_pid=set();self.psi={};self.pts=collections.deque(maxlen=180);self.pcr=collections.deque(maxlen=120);self.absolute=collections.deque(maxlen=12);self.count=collections.Counter();self.seiTypes=collections.Counter();self.seiUUID=collections.Counter();self.metadataPids=collections.Counter();self.metadataTags=collections.Counter();self.lock=threading.Lock();self.lastVideoPts=None;self.resetCandidate=None;self.resetCount=0;self.lastVideoArrival=None
 def section(self,pid,start,data,mono,utc):
  if not data:return
  if start:
   skip=data[0]
   if skip+1>len(data):return
   self.psi[pid]=bytearray(data[skip+1:])
  elif pid in self.psi:self.psi[pid].extend(data)
  else:return
  q=self.psi[pid]
  while len(q)>=3 and q[0]!=255:
   n=((q[1]&15)<<8)|q[2]
   if n>4093:self.psi.pop(pid,None);return
   if len(q)<n+3:return
   s=bytes(q[:n+3]);del q[:n+3];table=s[0]
   if pid==0 and table==0 and len(s)>=12:
    self.count['PAT']+=1
    for i in range(8,len(s)-4,4):
     if s[i:i+2]!=b'\0\0':self.pmt.add(((s[i+2]&31)<<8)|s[i+3])
   elif pid in self.pmt and table==2 and len(s)>=16:
    self.count['PMT']+=1;self.pcr_pid.add((s[8]&31)<<8|s[9]);i=12+((s[10]&15)<<8|s[11])
    while i+5<=len(s)-4:
     typ=s[i];epid=(s[i+1]&31)<<8|s[i+2];l=(s[i+3]&15)<<8|s[i+4];des=s[i+5:i+5+l];tags=[];j=0
     while j+2<=len(des):
      tag,z=des[j],des[j+1];v=des[j+2:j+2+z]
      if tag==5 and len(v)>=4:tags.append(v[:4].decode('ascii','replace'))
      j+=z+2
     self.streams[epid]={'type':typ,'registrationDescriptors':tags};i+=5+l
   elif pid==0x14 and table in (0x70,0x73):
    d=utc5(s[3:8])
    if d:self.absolute.append({'table':'TDT' if table==0x70 else 'TOT','utc':d,'arrivalMonoNs':mono,'arrivalUtcNs':utc})
 def inspect_pes_metadata(self,pid,typ,stream,v):
  self.metadataPids[f'{pid}:{typ}:{stream}']+=1
  off=9+v[8] if len(v)>8 else len(v)
  data=v[off:]
  for k in (b'GPMF',b'gpmd',b'STMP',b'TSMP',b'GPSU',b'UTC ',b'TIME',b'KLV'):
   if k in data:self.metadataTags[k.decode('ascii')]+=1
 def inspect_h264_sei(self,data):
  # Decode only complete SEI payload headers inside the current TS packet.
  # Do not retain payload bytes or infer a timecode without its actual SPS/context.
  import re
  starts=list(re.finditer(b'\x00\x00\x01',data))
  for j,m in enumerate(starts):
   pos=m.end()
   if pos>=len(data) or data[pos]&31!=6:continue
   self.count['H264SEIAtPESStart']+=1
   end=starts[j+1].start() if j+1<len(starts) else len(data)
   rbsp=data[pos+1:end].replace(b'\x00\x00\x03',b'\x00\x00')
   i=0
   while i<len(rbsp) and rbsp[i]!=128:
    typ=0
    while i<len(rbsp) and rbsp[i]==255:typ+=255;i+=1
    if i>=len(rbsp):break
    typ+=rbsp[i];i+=1;size=0
    while i<len(rbsp) and rbsp[i]==255:size+=255;i+=1
    if i>=len(rbsp):break
    size+=rbsp[i];i+=1
    self.seiTypes[str(typ)]+=1
    if size>len(rbsp)-i:self.count['SEIPartialPayload']+=1;break
    if typ==5 and size>=16:
     self.seiUUID[rbsp[i:i+16].hex()]+=1
     for k in (b'GPMF',b'gpmd',b'STMP',b'TSMP',b'GPSU',b'UTC ',b'TIME',b'KLV'):
      if k in rbsp[i+16:i+size]:self.metadataTags[k.decode('ascii')]+=1
    i+=size
 def ingest(self,data,mono=None,utc=None):
  mono=time.monotonic_ns() if mono is None else mono;utc=time.time_ns() if utc is None else utc
  with self.lock:
   self.count['datagrams']+=1
   for i in range(0,len(data)-187,188):
    s=data[i:i+188]
    if s[0]!=0x47:self.count['invalidSync']+=1;continue
    self.count['packets']+=1;pid=(s[1]&31)<<8|s[2];start=bool(s[1]&64);ac=(s[3]>>4)&3;off=4
    if ac&2:
     l=s[4];off=5+l
     if l>=7 and s[5]&16:self.pcr.append({'pid':pid,'ticks27MHz':pcr6(s[6:12]),'arrivalMonoNs':mono,'arrivalUtcNs':utc});self.count['PCR']+=1
     if l and s[5]&128:self.count['discontinuityFlag']+=1
    if not ac&1 or off>=188:continue
    v=s[off:]
    if pid in self.pmt or pid in (0,0x14):self.section(pid,start,v,mono,utc)
    if not start or len(v)<14 or v[:3]!=b'\0\0\1':continue
    stream=v[3];typ=self.streams.get(pid,{}).get('type')
    if stream in range(0xe0,0xf0) or typ in VIDEO:
     flags=v[7]>>6;pts=pts5(v[9:14]) if flags in (2,3) else None;dts=pts5(v[14:19]) if flags==3 else None
     if pts is not None:
      self._source_clock(pts,mono)
      self.pts.append({'pid':pid,'pts90k':pts,'dts90k':dts,'arrivalMonoNs':mono,'arrivalUtcNs':utc});self.count['videoPTS']+=1
     if typ==0x1b:self.inspect_h264_sei(v[9+v[8]:])
    elif typ in (0x06,0x15,0x80,0x81):self.count['privateOrMetadataPES']+=1;self.inspect_pes_metadata(pid,typ,stream,v)
 def _source_clock(self,pts,mono):
  self.lastVideoArrival=mono
  # Permit ordinary reorder/jitter. Three progressing PES timestamps well below the
  # last high-water mark indicate a sustained new PTS domain (or 33-bit wrap).
  if self.lastVideoPts is None:self.lastVideoPts=pts;return
  if pts<self.lastVideoPts-90000:
   if self.resetCandidate is None or pts<self.resetCandidate or pts-self.resetCandidate>90000:
    self.resetCount=1
   else:self.resetCount+=1
   self.resetCandidate=pts
   if self.resetCount>=3:
    self.epoch=uuid.uuid4().hex;self.count['ptsEpochChanges']+=1;self.pts.clear()
    self.lastVideoPts=pts;self.resetCandidate=None;self.resetCount=0
   return
  self.lastVideoPts=max(self.lastVideoPts,pts);self.resetCandidate=None;self.resetCount=0
 def decoder_status(self):
  with self.lock:
   return {'clockEpoch':self.epoch,'packetAge':float('inf') if self.lastVideoArrival is None else max(0,(time.monotonic_ns()-self.lastVideoArrival)/1e9),'videoPtsCount':self.count['videoPTS']}
 def snapshot(self):
  with self.lock:return {'schema':1,'source':self.source,'sourceEpoch':self.epoch,'atUtcNs':time.time_ns(),'streams':self.streams,'pmtPids':sorted(self.pmt),'pcrPids':sorted(self.pcr_pid),'counts':dict(self.count),'videoPTS':list(self.pts),'pcr':list(self.pcr),'absoluteTableCandidates':list(self.absolute),'seiPayloadTypes':dict(self.seiTypes),'seiUserDataUUIDs':dict(self.seiUUID),'metadataPesPids':dict(self.metadataPids),'knownMetadataTagCounts':dict(self.metadataTags),'basis':'source MPEG-TS header timing; PTS/PCR not guaranteed exposure/UTC; SEI presence not decoded timecode'}
 def publish(self,path):
  p=pathlib.Path(path);tmp=p.with_name(p.name+'.'+self.epoch+'.tmp')
  try:tmp.write_text(json.dumps(self.snapshot(),separators=(',',':')),encoding='utf8');os.replace(tmp,p)
  except OSError:pass
  finally:
   try:tmp.unlink(missing_ok=True)
   except OSError:pass
