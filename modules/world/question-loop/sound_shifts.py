"""Local, deterministic audio changes on a retained PCM history, without classification."""
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from statistics import median_low
import hashlib,time,math
import numpy as np
import local_clip_broker as ring
from sensor_archive import retention
from scipy.ndimage import maximum_filter1d, uniform_filter1d
from scipy.signal import lfilter,find_peaks
from scipy.fft import rfft
RATE=ring.RATE
NS=1_000_000_000//RATE
HOP=RATE//50
WIN=HOP*2
assert RATE*NS==1_000_000_000
BANDS=np.geomspace(60.,min(RATE/2,7800.),25)
CENTERS=(np.arange(WIN//2+1)*RATE/WIN)
ID=np.clip(np.searchsorted(BANDS,CENTERS)-1,0,len(BANDS)-2)
FILTER=(ID[:,None]==np.arange(len(BANDS)-1)).astype(np.float32)
TAPER=np.hanning(WIN).astype(np.float32)
VERSION='spectral-change-1'
def iso(ns):return ring.iso(ns/1e9)
def edges(state,left,right,through=None,source='pc-mic'):
    """Each actual stable slot at most once even when nominal query windows overlap."""
    cursor=left;previous=None
    while cursor<right:
        end=min(right,cursor+60)
        for row in ring.samples(state,source,cursor,end,'audio-window'):
            if row[1]['source']!=source:raise ValueError('unexpected microphone source')
            t,m,b=row
            if through is not None and t>through:continue
            if previous is not None and t<=previous:continue
            if not (len(b)==ring.WINDOW*2 and m['sampleRate']==RATE and m['channels']==1 and m['sampleFormat']=='s16le'):continue
            previous=t
            yield row
        cursor=end

@dataclass
class Run:
    source:str
    cause:str
    origin:int
    first:int
    last:int
    offsets:list
    windows:list
    sound:np.ndarray
    cadence:int
    jitter:float
    def instant(self,sample):return self.origin+NS*int(sample)
    def bounds(self):return self.instant(self.first),self.instant(self.last)

def assemble(track,offsets,why,cadence,start,end):
    zeroes=[ring._audio_ns(t)-(position+ring.WINDOW)*NS for (t,m,raw),position in zip(track,offsets)]
    zero=median_low(zeroes)
    total=offsets[-1]+ring.WINDOW
    lo=max(0,(start-zero+NS-1)//NS);hi=min(total,(end-zero)//NS)
    if hi<=lo:return None
    s=np.empty(hi-lo,dtype='<i2')
    for (t,m,raw),offset,nextoff in zip(track,offsets,offsets[1:]+[total]):
        a=max(offset,lo);b=min(nextoff,hi)
        if b>a:s[a-lo:b-lo]=np.frombuffer(raw,dtype='<i2',count=b-a,offset=(a-offset)*2)
    meta=[(t,m['sha256'])for t,m,raw in track]
    return Run(track[0][1]['source'],why,zero,lo,hi,offsets,meta,s,cadence,max(abs(n-zero)for n in zeroes)/1e6)

def runs(state,left,right,through=None,source='pc-mic'):
    track=[];starts=[];cadence=0;cause='first';prev=None
    start=ring._audio_ns(left);end=ring._audio_ns(right)
    for item in edges(state,left,right,through,source):
        advance,why=ring._audio_join(prev,item) if prev else (None,'first')
        if advance is None:
            if track:
                r=assemble(track,starts,cause,cadence,start,end)
                track=[];starts=[]
                if r is not None:yield r
            track=[];starts=[];cadence=0;cause=why
        else:cadence+=int(why=='cadence-repeated-pcm')
        starts.append(0 if advance is None else starts[-1]+advance)
        track.append(item)
        prev=item
    if track:
        r=assemble(track,starts,cause,cadence,start,end)
        track.clear()
        if r is not None:yield r

def features(samples):
    """Non-overlapping 20ms steps, 40ms Hann windows. No zero-filled gap."""
    if len(samples)<WIN:return np.empty((0,len(BANDS)-1),np.float32),np.zeros(0)
    frames=np.lib.stride_tricks.sliding_window_view(samples,WIN)[::HOP]
    n=len(frames);levels=np.empty(n,np.float32);bands=np.empty((n,len(BANDS)-1),np.float32)
    for i in range(0,n,512):
        x=frames[i:i+512].astype(np.float32)/32768
        x-=x.mean(axis=1,keepdims=True)
        levels[i:i+len(x)]=10*np.log10(np.maximum(1e-12,(x*x).mean(axis=1)))
        F=rfft(x*TAPER,axis=1,workers=1)
        p=(F.real**2+F.imag**2) @ FILTER
        bands[i:i+len(x)]=np.sqrt(p)/TAPER.sum()
    return bands,levels

def smooth(x,seconds):
    a=1-math.exp(-HOP/RATE/seconds)
    return lfilter([a],[1.,a-1],x,axis=0,zi=x[:1]*(1-a))[0].astype('f')
def signals(samples):
    bands,db=features(samples)
    if not len(db):return db,bands,db,db,db
    base=smooth(bands,2.)
    gain=np.sqrt(bands/np.maximum(1e-5,base)+2)-math.sqrt(2)
    nearby=maximum_filter1d(gain,size=3,axis=1,mode='nearest')
    # Positive and negative changes relative to the other neighborhood two hops away.
    on=np.zeros(len(db),'f');off=on.copy()
    on[2:]=np.mean(np.maximum(gain[2:]-nearby[:-2],0),axis=1)
    off[2:]=np.mean(np.maximum(gain[:-2]-nearby[2:],0),axis=1)
    # Coarser comparison, supplementing the transient detector for sustained shifts.
    coarse=np.zeros(len(db),'f')
    avg=uniform_filter1d(np.log1p(bands*10000.),size=10,axis=0,mode='nearest')
    coarse[10:-10]=np.mean(np.abs(avg[15:-5]-avg[5:-15]),axis=1)
    return db,bands,on,off,coarse
def scale(x):
    median=np.median(x);mad=np.median(np.abs(x-median))
    return (x-median)/max(float(mad*1.4826),1e-5)
def characterize(db,bands,on,off,coarse,j,score):
    start=max(j-10,0);end=min(j+11,len(db))
    before=db[start:j];after=db[j:end]
    v0=float(np.median(before));v1=float(np.median(after))
    change=np.abs(np.median(bands[j:end],axis=0)-np.median(bands[start:j],axis=0))
    band=int(change.argmax())
    lo=float(BANDS[band])if band else 0.
    hi=float(BANDS[band+1]) if band<len(BANDS)-2 else RATE/2
    kind='level-rise'if v1-v0>=6 else 'level-fall' if v0-v1>=6 else 'short-peak' if max(db[j-1:j+2])-max(v0,v1)>=6 else 'spectrum-change'
    return dict(kind=kind,beforeDbFS=round(v0,2),afterDbFS=round(v1,2),levelDifferenceDb=round(v1-v0,2),
                localPeakRmsDbFS=round(float(max(db[j-1:j+2])),2),largestBandChangeHz=[round(lo),round(hi)],
                salience=round(float(score),3),frame=j,centerSample=j*HOP+WIN//2)
def detect(samples,*,details=False):
    signals0=signals(samples)
    db,bands,on,off,coarse=signals0
    if len(db)<5:return ([],signals0) if details else []
    rise=scale(on);fall=scale(off);slow=scale(coarse)
    score=np.maximum.reduce([rise,fall,slow])
    # A boundary compares measured samples on both sides, never the edge of the request.
    peaks=find_peaks(score,height=6.,distance=10)[0]
    events=[characterize(db,bands,on,off,coarse,int(j),score[j])for j in peaks if j>=2 and j+2<len(db)]
    return (events,signals0) if details else events

def event_clip(state,run,sample,seconds):
    """Reproduce exact samples in the existing media binding format and clock."""
    from bisect import bisect_right
    import io,wave
    middle=run.first+int(sample)
    n=max(1,round(seconds*RATE))
    lo=max(run.first,middle-n//2);hi=min(run.last,lo+n)
    lo=max(run.first,hi-n)
    first=max(0,bisect_right(run.offsets,lo)-1);last=bisect_right(run.offsets,hi-1)
    relevant=run.windows[first:last]
    raw=ring.samples(state,run.source,relevant[0][0]-.01,relevant[-1][0]+.01,'audio-window')
    by_id={(t,m['sha256']):(t,m,b)for t,m,b in raw}
    if not all(k in by_id for k in relevant):raise ValueError('selected sample window expired')
    chosen=[by_id[k] for k in relevant]
    zero=run.instant(run.offsets[first])
    # Integer microsecond request bounds enclose the selected samples and no neighbors.
    left=run.instant(lo)//1000/1e6;right=((run.instant(hi)+999)//1000)/1e6
    wav,info=ring.make_audio(chosen,left,right,_single_origin_ns=zero,source=run.source)
    if not wav or len(info['runs'])!=1:raise ValueError('audio support changed')
    with wave.open(io.BytesIO(wav),'rb')as reader:
        if reader.readframes(reader.getnframes())!=run.sound[lo-run.first:hi-run.first].tobytes():
            raise ValueError('sample identity mismatch')
    return info,int(middle-lo)
