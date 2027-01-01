"""Nonsemantic appearance transitions from already sampled camera frames."""
from collections import deque,defaultdict
import numpy as np
import cv2,datetime,hashlib,time
from statistics import median
cv2.setNumThreads(1)
VERSION='observed-patch-v1'
def stamp(v):
    t=datetime.datetime.fromisoformat(v.replace('Z','+00:00'))
    if t.tzinfo is None:raise ValueError('clock missing')
    return t.timestamp()
def decode(m,raw):
    if hashlib.sha256(raw).hexdigest()!=m['sha256']:raise ValueError('image digest mismatch')
    im=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_REDUCED_COLOR_2)
    if im is None:raise ValueError('image decode failed')
    w,h=m['width'],m['height']
    if im.shape[:2]!=((h+1)//2,(w+1)//2):
        im=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
        if im.shape[:2]!=(h,w):raise ValueError('invalid parent dimensions')
    nx=min(80,w);ny=max(1,round(h*nx/w))
    return cv2.resize(im,(nx,ny),interpolation=cv2.INTER_AREA).astype('float32')
def delta(a,b):
    d=a-b
    common=np.median(d,axis=(0,1))
    return np.mean(np.abs(d-common),axis=-1),common
def limit(d):
    mid=float(np.median(d))
    return max(12.,mid+3*1.4826*float(np.median(np.abs(d-mid))))
def measure(a,b):
    d,shift=delta(a,b)
    return d,limit(d),shift
def clock(m):
    c=m.get('captureClock')or{}
    return (m['source'],m['width'],m['height'],m.get('lensEpoch'),c.get('transportEpoch'),c.get('decoderEpoch'))
def witnesses(frames):
    return [dict(observedAt=x[1]['observedAt'],parentSha256=x[1]['sha256'],registrationGeneration=x[1].get('registrationGeneration'))for x in frames]
def pieces(binary,weight,record,kind,nlimit=None):
    n,group,stats,_=cv2.connectedComponentsWithStats(binary.astype(np.uint8),connectivity=8)
    if n<2:return []
    intensity=np.bincount(group.ravel(),weights=weight.ravel(),minlength=n)
    order=np.argsort(-intensity[1:],kind='stable')+1
    H,W=binary.shape;w,h=record['width'],record['height']
    out=[]
    for i in order[:nlimit]:
        x,y,u,v,npx=map(int,stats[i])
        bounds=[x*w//W,y*h//H,((x+u)*w+W-1)//W,((y+v)*h+H-1)//H]
        rec=dict(kind=kind,bounds=bounds,cells=npx,meanDifference=round(float(intensity[i]/npx),3),
                 score=round(float(intensity[i]),3),fraction=round(float(npx/binary.size),6))
        out.append((rec,group==i))
    return out

class Stream:
    def __init__(self):
        self.history=deque()
        self.intervals=deque(maxlen=12)
        self.generation=None
        self.resets=0
        self.last=None
    def accept(self,m,raw,*,audit=False):
        t=stamp(m['observedAt'])
        new=clock(m);generation=m.get('registrationGeneration')
        reset=None
        if self.last:
            old,last=self.last;dt=t-last
            if dt<=0:return None
            if new!=old:reset='clock-or-view-epoch'
            elif generation and self.generation and generation!=self.generation:reset='new-view'
            elif self.intervals and dt>max(1.5,2.5*median(self.intervals)):reset='sample-gap'
            elif not self.intervals and dt>1.5:reset='sample-gap'
            else:self.intervals.append(dt)
        im=decode(m,raw)
        if reset:
            self.history.clear();self.intervals.clear();self.resets+=1;self.generation=None
        if generation:self.generation=generation
        self.last=(new,t)
        self.history.append((t,m,im))
        while self.history and self.history[0][0]<t-12.:self.history.popleft()
        result=dict(at=t,source=m['source'],observedAt=m['observedAt'],epoch=new,reset=reset,measured=0,candidates=[])
        if audit:result['grid']=im
        if len(self.history)<2:return result
        prev=self.history[-2]
        motion,step,shift=measure(im,prev[2])
        result.update(activeFraction=float((motion>=step).mean()),meanAbsoluteStep=float(motion.mean()),
                      globalColorStepRGB=shift[::-1].tolist(),globalStepSize=float(np.abs(shift).mean()))
        # Independent real-time windows. No filling missing frames.
        early=[f for f in self.history if 6.5<=t-f[0]<=10.]
        mid=[f for f in self.history if 2.4<=t-f[0]<=5.]
        recent=[f for f in self.history if t-f[0]<=1.6]
        if min(len(early),len(mid),len(recent))<3:return result
        old,center,now=[np.median([x[2]for x in part],axis=0)for part in [early,mid,recent]]
        a,ca,da=measure(old,center)
        b,cb,db=measure(center,now)
        z,cz,dz=measure(old,now)
        jitter=np.maximum.reduce([delta(now,f[2])[0] for f in recent])
        stable=jitter<limit(jitter)
        inside=(a>=ca)&(z>=cz)&(b<cb)&stable
        returned=(a>=ca)&(z<cz)&(b>=cb)&stable
        fresh=(a<ca)&(z>=cz)&(b>=cb)&stable
        variable=(motion>=step)
        result.update(measured=len(early)+len(mid)+len(recent),parentSize=[m['width'],m['height']],
             sourceFrames=witnesses(early+mid+recent),samplesByPeriod=list(map(len,(early,mid,recent))),
             globalColorDifferenceRGB=dz[::-1].tolist(),gridSize=[im.shape[1],im.shape[0]],
             registrationGeneration=self.generation,registrationCount=sum(bool(f[1].get('registrationGeneration'))for f in early+mid+recent))
        all_profiles=[('continued',inside,np.minimum(a,z),old,now),('returned',returned,np.minimum(a,b),center,now),
            ('recent',fresh,np.minimum(b,z),old,now),('step',variable,motion,prev[2],im)]
        for name,active,weight,first,last in all_profiles:
            regions=pieces(active,weight,m,name,nlimit=1 if audit else None)
            for rec,mask in regions:
                if audit:rec.update(support=mask,first=first,latest=last)
                result['candidates'].append(rec)
        if audit:
            # Control with the same long-term reference, without testing stability.
            dd,thr,_=measure(old,im)
            for rec,mask in pieces(dd>=thr,dd,m,'longOnly',1):
                rec.update(support=mask,first=old,latest=im)
                result['candidates'].append(rec)
        return result
