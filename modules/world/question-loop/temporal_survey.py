"""Color change search over sparse logged instants. No interpolation or live sensing."""
from collections import Counter
import math,time
import numpy as np
from sensor_archive import retention
from history_sensor import seconds,when
import local_clip_broker as ring
import cv2
cv2.setNumThreads(1)
def describe(area,image):
    w,h=area['parentSize'];x,y,r,b=area['bounds']
    outside=image[::24,::24].reshape(-1,3);yi,xi=np.mgrid[:h:24,:w:24];keep=((xi<x)|(yi<y)|(xi>=r)|(yi>=b)).ravel()
    shift=np.median(outside[keep],axis=0)if keep.any()else np.zeros(3,'f')
    grid=cv2.resize(image[y:b,x:r],(min(24,max(1,(r-x)//6)),min(24,max(1,(b-y)//6))),interpolation=cv2.INTER_AREA).astype('f')
    return grid,grid-shift
def probe(state,area,t,lo,hi,radius,stats):
    times=[]
    src=area['source'];gen=area['registrationGeneration']
    for at,m,raw in ring.samples(state,src,max(lo,t-radius),min(hi,t+radius),'video-frame'):
        if not lo<=at<hi or abs(at-t)>radius:continue
        if m['source']!=src or [m['width'],m['height']]!=area['parentSize']or m.get('lensEpoch')!=area['lensEpoch']:continue
        reg=m.get('registrationGeneration')
        if reg and gen and reg!=gen:continue
        clock=m.get('captureClock')or{};epochs=(clock.get('transportEpoch'),clock.get('decoderEpoch'))
        if not all(epochs):continue
        times.append(((not bool(reg)),abs(at-t),at,m,raw,epochs,reg))
    if not times:stats['noSample']+=1;return None
    missing,dt,at,m,raw,epochs,reg=min(times,key=lambda z:z[:3])
    if ring.digest(raw)!=m['sha256']:stats['changedBytes']+=1;return None
    image=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
    if image is None or list(image.shape[:2][::-1])!=area['parentSize']:stats['wrongSize']+=1;return None
    f0,f1=describe(area,image)
    return dict(t=at,when=m['observedAt'],image=m['sha256'],epochs=epochs,generation=reg,raw=f0,value=f1)
def compatible(l,r):
    return (l and r and l['t']<r['t'] and l['epochs']==r['epochs'] and
            (not l['generation'] or not r['generation'] or l['generation']==r['generation']))
def difference(l,r):return float(np.mean(np.abs(l['value']-r['value'])))
def interval(left,right):
    return dict(startAt=left['when'],endAt=right['when'],fromSha256=left['image'],toSha256=right['image'],
       observedFrameDifference=round(float(np.mean(np.abs(left['raw']-right['raw']))),3),
       adjustedDifference=round(difference(left,right),3),reportedRegistrations=sum(int(bool(v['generation']))for v in [left,right]))
def full_action(args,area,a,b,lo,hi):
    mid=(a+b)/2
    left=max(lo,mid-65);right=min(hi,mid+65)
    if b-a>120:left=max(lo,a-6);right=min(hi,b+6)
    query=dict(kind='patch-history',timeRange=dict(startAt=when(left),endAt=when(right)),sources=[area['source']])
    if args.get('exampleArtifactId'):query['exampleArtifactId']=args['exampleArtifactId']
    else:query['region']=args['region']
    return query
def survey(state,area,a,b,known,args):
    lo=max(a,known-retention(state,ring.RETENTION));hi=min(b,known)
    if hi-lo<=300:return None
    t0=time.perf_counter()
    step=max(2.,(hi-lo)/160)
    count=int(math.ceil((hi-lo)/step))
    stats=Counter();chosen=[]
    for target in np.linspace(lo,hi,count+1):
        x=probe(state,area,float(target),lo,hi,min(1.5,step*.49),stats)
        chosen.append(x)
    eligible=[]
    for j,(l,r)in enumerate(zip(chosen,chosen[1:])):
        if not compatible(l,r):continue
        eligible.append((difference(l,r),j))
    elapsed=time.perf_counter()-t0
    distinct=[];neighbors=set()
    for score,j in sorted(eligible,reverse=True):
        if j in neighbors:continue
        neighbors.update((j-1,j,j+1));distinct.append(j)
    leads=[]
    for j in distinct[:6]:
        left,right=chosen[j:j+2];entry=interval(left,right)
        steps=[]
        while right['t']-left['t']>90:
            mid=probe(state,area,(right['t']+left['t'])/2,lo,hi,1.5,stats)
            if not compatible(left,mid)or not compatible(mid,right):break
            steps.append(mid['when'])
            if difference(left,mid)>difference(mid,right):right=mid
            else:left=mid
        entry.update(refinementTimes=steps,closestMeasuredInterval=interval(left,right),
            inspect=full_action(args,area,left['t'],right['t'],lo,hi))
        leads.append(entry)
    return dict(window=dict(startAt=when(lo),endAt=when(hi)),targetInstants=len(chosen),sampledInstants=sum(v is not None for v in chosen),
       registeredInstants=sum(bool(v and v['generation'])for v in chosen),comparableNeighbors=len(eligible),
       nominalSpacingSeconds=round((hi-lo)/count,3),exceptions=dict(stats),selectionSeconds=round(elapsed,3),leads=leads,
       interpretation='Sparse comparisons between actual retained frames, ordered by appearance difference. Shorter changes between samples can be missed. Use inspect to evaluate a specific time span. earlierWindow pages still cover all available time.')
