"""Query by example from the existing microphone buffer. No labels or stored feature vectors."""
import io,wave,time,math
from dataclasses import replace
from bisect import bisect_left,insort
import numpy as np
from scipy.fft import rfft,irfft,next_fast_len
import sound_shifts as ss
import sound_catalog as sc
import sample_lineage as sl
import sensory_workspace as sw
from local_clip_broker import _audio_ns,digest
VERSION='centered-band-match-v1'
def series(x):
    a,l=ss.features(x)
    return np.log1p(10000*a).astype('f'),l.reshape(-1,1)
def summed(a,parts,n):
    s=np.zeros((len(a)+1,)+a.shape[1:],float)
    np.cumsum(a,axis=0,dtype=float,out=s[1:])
    total=len(a)-n+1
    return sum((s[stop:stop+total]-s[start:start+total]for start,stop in parts))

def similarity(ref,buf,parts=None):
    """Pearson-type similarity of centered spectral trajectories. Consecutive offsets are one hop."""
    n=len(ref);m=len(buf)
    if n<2 or m<n:return np.empty(0)
    if parts is None:parts=[(0,n)]
    mask=np.zeros(n,bool)
    for start,stop in parts:mask[start:stop]=True
    count=int(mask.sum())
    if count<2:return np.full(m-n+1,np.nan)
    q=ref.astype(float)
    q[~mask]=0;q[mask]-=q[mask].mean(axis=0)
    norm=np.square(q).sum()
    if norm<=1e-12:return np.full(m-n+1,np.nan)
    raw=buf.astype(float)
    sizes=summed(np.einsum('ij,ij->i',raw,raw),parts,n)
    means=summed(raw,parts,n)
    variance=sizes-np.einsum('ij,ij->i',means,means)/count
    del means
    if m<6*n or n<12:
        dot=sum(np.correlate(raw[:,j],q[:,j],'valid')for j in range(q.shape[1]))
    else:
        size=next_fast_len(m+n-1)
        dot=np.zeros(m-n+1)
        for j in range(q.shape[1]):
            corr=rfft(raw[:,j],size,workers=1)*rfft(q[::-1,j],size,workers=1)
            dot+=irfft(corr,size,workers=1)[n-1:m]
    result=np.full(len(dot),np.nan)
    valid=variance>np.maximum(1e-10,1e-10*sizes)
    result[valid]=np.clip(dot[valid]/np.sqrt(variance[valid]*norm),-1.,1.)
    return result
def resolve(state,ident,allowed):
    import media_reference as media
    item=sw.read_item(state,ident,allowed_sources=allowed)
    if item['kind']=='sound-change':
        if len(item['derivedFrom'])!=1:raise ValueError('one microphone example required')
        item=sw.read_item(state,item['derivedFrom'][0],allowed_sources=allowed)
    if item['kind']!='audio':raise ValueError('one microphone example required')
    with sw.connection(state)as c:
        binding=media._plan(c,state,[item],allowed,None,None)
        frame,images,raw=binding.materialize()
    sample=sl.recorded(frame['audioCoverage'])
    if not sample or digest(raw)!=sample.wav_sha:raise ValueError('example unavailable')
    with wave.open(io.BytesIO(raw),'rb')as f:
        if f.getnchannels()!=1 or f.getsampwidth()!=2 or f.getframerate()!=ss.RATE or f.getnframes()!=sample.count:
            raise ValueError('incompatible recording')
        x=np.frombuffer(f.readframes(sample.count),dtype='<i2')
    return item,sample,x

def shared_range(run,ref):
    # Nominal sample clocks can change by callback jitter. Also exclude exact shared samples by lineage.
    offsets={(t,sha):i for t,sha,i in ref.anchors}
    shared=[]
    for (t,sha),offset in zip(run.windows,run.offsets):
        if (round(t*1e6),sha) in offsets:
            pos=offset-offsets[(round(t*1e6),sha)]
            shared.append(pos)
    return (min(shared),max(shared)+ref.count)if shared else None

def candidates(state,item,ref,samples,start,end,through):
    t0=time.monotonic()
    if len(samples)<ss.WIN+ss.HOP:raise ValueError('not enough frames for a temporal comparison')
    query,vol=series(samples)
    if float(np.var(query,axis=0).sum())<1e-11:raise ValueError('no varying pattern in example')
    lo=max(start,time.time()-ss.retention(state,ss.ring.AUDIO_RETENTION))
    segments=[];found=[];tried=0;rejected=0
    for r in ss.runs(state,lo,min(end,time.time()),through,item['source']) if lo<end else ():
        if r.source!=item['source']:raise ValueError('microphone source changed')
        part=len(segments);segments.append(replace(r,sound=None))
        length=len(r.sound)-ref.count
        if length<0:continue
        total=1+length//ss.HOP
        x,level=series(r.sound)
        corr=similarity(query,x)[:total]
        tried+=len(corr)
        a=np.arange(len(corr),dtype=np.int64)*ss.HOP+r.first
        b=a+ref.count
        selected=np.isfinite(corr)
        selected&=(r.origin+b*ss.NS<=ref.origin_ns)|(r.origin+a*ss.NS>=ref.boundary_ns(ref.count))
        common=shared_range(r,ref)
        if common:selected&=(b<=common[0])|(a>=common[1])
        rejected+=int((~selected).sum())
        if not selected.any():continue
        # A full, ordered profile is searched. Keep one strongest alignment per disjoint interval.
        times=[]
        for i in np.argsort(np.where(selected,-corr,np.inf),kind='stable'):
            if not selected[i]:break
            t=int(a[i]);j=bisect_left(times,t)
            if j and t-times[j-1]<ref.count:continue
            if j<len(times)and times[j]-t<ref.count:continue
            times.insert(j,t)
            found.append(dict(part=part,centerSample=int(i)*ss.HOP+ref.count//2,ns=r.instant(t),score=float(corr[i])))
    found.sort(key=lambda z:(-z['score'],z['ns']))
    unique=[];times=[];duration=ref.count*ss.NS
    for f in found:
        t=f['ns'];j=bisect_left(times,t)
        if (j and t-times[j-1]<duration)or(j<len(times)and times[j]-t<duration):continue
        times.insert(j,t);unique.append(f)
    return segments,unique,dict(alg=VERSION,sampleCount=ref.count,hopMs=1000*ss.HOP/ss.RATE,
             positions=tried,excludedOverlapOrFlat=rejected,disjointMatches=len(unique),seconds=round(time.monotonic()-t0,3))

def materialize(state,run,value,ref):
    coverage,_=sc.extract(state,run,value,ref.count/ss.RATE)
    acquired=sl.recorded(coverage)
    if not acquired or acquired.count!=ref.count or abs(acquired.origin_ns-value['ns'])>1000:
        raise ValueError('retained support changed')
    if sl.common_samples(ref,acquired) is not None:raise ValueError('query overlaps selected samples')
    return coverage
