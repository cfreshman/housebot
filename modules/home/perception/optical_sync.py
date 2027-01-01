"""Read-only optical timing sampler. Standard input requests, numeric JSON only on stdout."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import statistics
import sys
import time
from fractions import Fraction

for name in ("OPENBLAS_NUM_THREADS","OMP_NUM_THREADS","MKL_NUM_THREADS"):
    os.environ[name] = "1"
import cv2
import numpy as np

cv2.setNumThreads(1)
STATE = Path(__file__).resolve().parents[3]/'state'
sys.path.insert(0,str(STATE.parent/'src/housebot/perception'))
from sample_freshness import CaptureEpoch,packet_delay_ms

def packet_bound(src,m,p):
    # No decoder restart, no permanent rebind. A reset is resolvable only when this
    # exact frame has one current same-source TS witness under both local clocks.
    c=m.get('captureClock') or {}
    if (m.get('source')!=src or p.get('source')!=src or not p.get('sourceEpoch')
        or not c.get('transportEpoch') or not c.get('decoderEpoch') or c.get('decodedArrivalAt')!=m.get('observedAt')):return None
    pts=pts90(c)
    same=[v for v in p['videoPTS'] if v['pts90k']==pts%MODULO]
    if len(same)!=1:return None
    n=CaptureEpoch(src).observe(c,p)
    if n.get('transportEpoch')!=p['sourceEpoch'] or packet_delay_ms({**m,'captureClock':n},p) is None:return None
    wall=(stamp(m['observedAt'])-same[0]['arrivalUtcNs']/1e9)*1000
    mono=(c['decodedArrivalMonotonicNs']-same[0]['arrivalMonoNs'])/1e6
    if max(wall,mono)>2500 or abs(wall-mono)>20:return None
    return n

MODULO = 1 << 33
D=cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_1000)
def detector():
 p=cv2.aruco.DetectorParameters()
 p.adaptiveThreshWinSizeMin=3;p.adaptiveThreshWinSizeMax=31;p.adaptiveThreshWinSizeStep=7
 p.minMarkerPerimeterRate=.018;p.maxMarkerPerimeterRate=4.;p.polygonalApproxAccuracyRate=.05
 p.minCornerDistanceRate=.04;p.minDistanceToBorder=2;p.errorCorrectionRate=0.
 p.perspectiveRemovePixelPerCell=8;p.perspectiveRemoveIgnoredMarginPerCell=.18
 p.cornerRefinementMethod=cv2.aruco.CORNER_REFINE_SUBPIX
 return cv2.aruco.ArucoDetector(D,p)
det=detector()
def decode(frame):
 corners,ids,_=det.detectMarkers(frame)
 if ids is None:return None
 rows=[]
 for q,id in zip(corners,ids.ravel()):
  q=q.reshape(4,2);s=np.linalg.norm(q-np.roll(q,1,axis=0),axis=1);xy=q.mean(0)
  if min(s)<12 or max(s)>4*min(s):continue
  rows.append(dict(markerId=int(id),centre=[round(float(xy[0]/frame.shape[1]),4),round(float(xy[1]/frame.shape[0]),4)],widthPx=round(float(min(s)),1),split=False))
 return rows[0] if len(rows)==1 else None
def permutation(tag):
 # Same uint32 xorshift and Fisher-Yates in Python/JS. Protocol seed, not security.
 a=list(range(1000));x=(tag+1)*0x9e3779b9&0xffffffff
 for i in range(999,0,-1):
  x^=x<<13&0xffffffff;x^=x>>17;x^=x<<5&0xffffffff;x&=0xffffffff
  j=x%(i+1);a[i],a[j]=a[j],a[i]
 return a

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def stamp(value):
    return dt.datetime.fromisoformat(value.replace("Z","+00:00")).timestamp()

def pts90(clock):
    n,d=clock['sourceTimebaseNumerator'],clock['sourceTimebaseDenominator']
    if not all(type(v) is int for v in (n,d,clock['sourcePts'])) or min(n,d)<=0:
        raise ValueError('timebase')
    pts=Fraction(clock['sourcePts']*n*90000,d)
    if pts.denominator!=1 or abs(float(pts)/90000-clock['sourcePtsSeconds'])>1e-6:
        raise ValueError('fractional or inconsistent PTS')
    return int(pts)

def descriptors(root):
    return sorted({p.stem for folder in ['feeds','segmentation-input'] for p in (root/folder).glob('*.json')
                  if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,62}',p.stem)
                  and (root/('camera-clock-'+p.stem+'.json')).is_file()})

def describe(root,src):
    # Only discovered local keys ever form paths. Observe the lens even on a held world map.
    lens=root/f'camera-lens-epoch-{src}.json'
    gen=read(lens) if lens.is_file() else {}
    if gen and (gen.get('phase')!='settled' or gen.get('source',src)!=src):
        raise ValueError('lens changing')
    reg=root/'calibration'/f'{src}-registration.json'
    registration=read(reg).get('registeredAt') if reg.is_file() else None
    packet=read(root/f'camera-clock-{src}.json')
    if packet['source']!=src or not -.5 < time.time()-packet['atUtcNs']/1e9 < 4:
        raise ValueError('packet clock stale')
    packets={v['pts90k'] for v in packet['videoPTS']}
    if not packets:
        raise ValueError('waiting for video clock')
    return gen,registration,packet,packets

class Sampler:
    def __init__(self, root, mounted=True):
        self.mounted=mounted
        self.root=root
        self.last={}
        self.run=None
        self.recognitions={}
        self.recognition_pts={}
        self.acquired={}
        self.acquisitionEpoch={}
        self.lastReadyEpoch={}
        self.heartbeat_active=False

    def sample(self,src,tag,scan,selected=None,phase="acquire",session=None):
        root=self.root
        out={'id':src,'ready':False,'reason':'no frame clock'}
        try:
            gen,reg,p,packets=describe(root,src)
            if self.mounted:
                # Use only the actual settled optical generation without a lens command.
                authority=read(root/'calibration'/(src+'-registration.json'))
                optics=authority.get('lensCalibration') or {}
                if (not gen or gen.get('phase')!='settled' or optics.get('validated') is not True
                    or optics.get('epoch')!=gen.get('epoch') or optics.get('requestedMode')!=gen.get('requestedMode')
                    or optics.get('reportedMode')!=gen.get('readbackMode') or authority.get('registeredAt')!=reg):
                    return {**out,'reason':'waiting for stable calibrated optics'}
            if selected==src and not self.mounted:
                ls=root/'optical-sync/lens-status.json';lens=read(ls) if ls.is_file() else {}
                prev=self.lastReadyEpoch.get(src)
                same_lease=(lens.get('session')==session and lens.get('selectedCamera')==src and lens.get('lensEpoch')==gen.get('epoch') and lens.get('transportEpoch')==p['sourceEpoch'] and gen.get('requestedMode')==4 and gen.get('readbackMode')==4)
                fresh_lease=isinstance(lens.get('updatedAt'),(int,float)) and -.5<=time.time()-lens['updatedAt']/1000<=5
                same_prior=bool(prev and same_lease and gen.get('phase')=='settled' and prev[0]==p['sourceEpoch'] and prev[1]==lens.get('decoderEpoch') and prev[2]==gen.get('epoch') and prev[4]==reg)
                if not (same_lease and fresh_lease and lens.get('phase')=='ready'):
                    # A short native-packet/metadata lag during an unchanged settled
                    # lease cannot invalidate already verified observations. No new
                    # frame or timing sample is admitted until fresh evidence returns.
                    if same_prior and fresh_lease and lens.get('phase')=='preparing':
                        return {'id':src,'ready':False,'transientWait':True,'epoch':prev,'reason':lens.get('reason') or 'Waiting for fresh Linear frame','recognitionCount':self.recognitions.get(src,0)}
                    if not same_prior:
                        self.acquired[src]=False;self.acquisitionEpoch.pop(src,None);self.lastReadyEpoch.pop(src,None)
                    return {'id':src,'ready':False,'reason':lens.get('reason') or 'Switching to Linear','recognitionCount':self.recognitions.get(src,0)}
            for folder in ['segmentation-input','feeds']:
                meta=root/folder/(src+'.json')
                if not meta.is_file():
                    continue
                m=read(meta)
                c=packet_bound(src,m,p)
                if not c:continue
                if selected==src and not self.mounted and (lens.get('decoderEpoch')!=c.get('decoderEpoch') or not lens.get('firstFreshFrameAt') or stamp(m['observedAt'])<stamp(lens['firstFreshFrameAt'])):
                    out['reason']='Waiting for fresh Linear frame';continue
                pts=pts90(c)
                age=time.time()-stamp(m['observedAt'])
                if not -.25<age<2.5 or c.get('decodedArrivalAt')!=m['observedAt']:
                    out['reason']='waiting for fresh frame'
                    continue
                if gen and (not gen.get('firstFreshFrameAt') or stamp(m['observedAt'])<stamp(gen['firstFreshFrameAt'])):
                    out['reason']='waiting for lens'
                    continue
                key=[p['sourceEpoch'],c['decoderEpoch'],gen.get('epoch'),gen.get('readbackMode'),reg,c['sourceTimebaseNumerator'],c['sourceTimebaseDenominator'],m['width'],m['height']]
                if out['ready'] and key!=out['epoch']:
                    continue
                raw=meta.with_suffix('.jpg').read_bytes()
                if hashlib.sha256(raw).hexdigest()!=m['sha256']:continue
                if not out['ready']:
                    out.update(ready=True,reason='ready',frameSha256=m['sha256'],clockBasis='matching source PTS and both receipt clocks',epoch=key,pts90k=pts,arrivalMs=stamp(m['observedAt'])*1000)
                    if selected==src:self.lastReadyEpoch[src]=key
                if not scan or (c['decoderEpoch'],pts)==self.last.get((src,folder)):
                    continue
                self.last[(src,folder)]=(c['decoderEpoch'],pts)
                start=time.perf_counter()
                pixels=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_GRAYSCALE)
                if pixels is None or list(pixels.shape)!=[m['height'],m['width']]:
                    continue
                hit=decode(pixels)
                if hit is None:
                    continue
                codes=permutation(tag);idx=codes.index(hit['markerId'])
                if self.acquisitionEpoch.get(src)!=key:
                    self.acquisitionEpoch[src]=key;self.acquired[src]=False;self.recognitions[src]=0;self.recognition_pts.pop(src,None)
                if phase=='acquire':
                    if idx!=0:continue
                elif idx==0 or not self.acquired.get(src):continue
                else:hit['seqModulo']=idx
                if self.recognition_pts.get(src)!=(c['decoderEpoch'],pts):
                    self.recognition_pts[src]=(c['decoderEpoch'],pts)
                    self.recognitions[src]=self.recognitions.get(src,0)+1
                out['recognitionCount']=self.recognitions[src]
                if phase=='acquire':
                    self.acquired[src]=self.recognitions[src]>=2;out['acquired']=self.acquired[src];break
                # Match the native TS, exact observation row and JPEG. The TS file
                # is published once a second, so a very new frame may need to wait.
                out['hit']={**hit,'pts90k':pts,'sourcePts':c['sourcePts'],'observedAt':m['observedAt'],
                    'sha256':m['sha256'],'grid':[m['width'],m['height']],'path':folder,
                    'decodeMs':round((time.perf_counter()-start)*1000,2)}
                break
            if not out['ready'] and selected==src and not self.mounted and same_prior and fresh_lease:
                out.update(transientWait=True,epoch=prev)
            if scan and out['ready']:
                pending=self.pending.setdefault(src,[])
                if 'hit' in out:
                    pending.append((out['epoch'],out.pop('hit')))
                out['hits']=[]
                keep=[]
                for epoch,b in pending:
                    if epoch!=out['epoch'] or time.time()-stamp(b['observedAt'])>4:
                        continue
                    if b['pts90k']%MODULO not in packets:
                        keep.append((epoch,b))
                        continue
                    # Numerical source witness: SHA-verified exact JPEG metadata, decoded
                    # transport/decoder epoch, normalized PTS and fresh native packet PTS.
                    # A pose observation is not necessary to trust the native frame clock.
                    pts=b['pts90k']
                    near=lambda q: pts+(q-pts+MODULO//2)%MODULO-MODULO//2
                    offsets=[v['arrivalMonoNs']/1e6-near(v['pts90k'])/90
                             for v in p['videoPTS'] if 'arrivalMonoNs' in v]
                    ticks=sorted({near(q) for q in packets})
                    steps=[z-y for y,z in zip(ticks,ticks[1:]) if z>y]
                    out['hits'].append(dict(b,observationId=None,nativePacketMatched=True,
                        packetOriginMs=statistics.median(offsets) if offsets else None,
                        nativeFrameTicks=statistics.median(steps) if steps else None))
                self.pending[src]=keep
        except (KeyError,TypeError,ValueError,sqlite3.Error,OSError,cv2.error) as e:
            out={'id':src,'ready':False,'reason':str(e) if isinstance(e,ValueError) and str(e) in ('lens changing','packet clock stale','waiting for video clock') else 'waiting for camera'}
        out['recognitionCount']=self.recognitions.get(src,0)
        return out

    def request(self,req):
        if req.get('session')!=self.run:
            self.run=req.get('session')
            self.last={}
            self.pending={}
            self.recognitions={}
            self.recognition_pts={}
            self.acquired={}
            self.acquisitionEpoch={}
            self.lastReadyEpoch={}
        sources=descriptors(self.root)
        scan=req.get('scan') is True;selected=req.get('selectedCamera');phase=req.get('phase','acquire');active=req.get('active',True) is True
        if selected not in sources:selected=None
        if phase not in ('acquire','timing'):phase='acquire'
        result={'cameras':[self.sample(s,req['tag'],scan and s==selected,selected,phase,req.get('session')) for s in sources]}
        for c in result['cameras']:
            c['acquired']=self.acquired.get(c['id'],False)
        # Local numeric receipt only, from actual sampler requests. No pixels or
        # phone credentials. Readers expire it after 3 seconds without updates.
        if not self.mounted and (active or self.heartbeat_active):
            self.heartbeat_active=active
            folder=self.root/'optical-sync'
            try:
                folder.mkdir(exist_ok=True)
                dest=folder/'active.json'
                temp=folder/f'active.{os.getpid()}.tmp'
                temp.write_text(json.dumps({'schema':1,'active':active,'scan':scan,'session':req.get('session'),'selectedCamera':selected,'lensRequest':bool(selected),'phase':phase,'updatedAt':time.time()*1000,
                    'pid':os.getpid(),'cameras':[{'id':c['id'],'ready':c['ready'],'reason':c['reason'],'recognitionCount':c.get('recognitionCount',0),'matched':len(c.get('hits',[])),'width':c.get('epoch',[None]*9)[7],'height':c.get('epoch',[None]*9)[8]} for c in result['cameras']]}),encoding='utf8')
                os.replace(temp,dest)
            except OSError:
                pass
        return result

if __name__=='__main__':
    client=Sampler(STATE,mounted=True)
    for line in sys.stdin:
        try:
            print(json.dumps(client.request(json.loads(line)),separators=(',',':'),allow_nan=False),flush=True)
        except Exception:
            print('{"error":"Sampler unavailable"}',flush=True)
