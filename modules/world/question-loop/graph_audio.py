"""Bin the exact recorded samples. No microphone access, interpolation, or second recording."""
from array import array
from collections import Counter
import hashlib,math,struct,time
import numpy as np
import sound_shifts as ss
from microphone_registry import source_ids

RATE=ss.RATE
N=512
H=N//2
TAPER=np.sin(np.pi*np.arange(N)/N)
METHOD='measured-pcm-bins-v1'

class Run:
    """Use the broker's sample clock. Keep only a compact index if a run is long."""
    def __init__(self):
        self.offsets=array('q');self.times=array('q');self.hashes=bytearray()
        self.raw=[];self.ambiguous=0;self.clip=[]
    def append(self,item,step,why):
        t,m,pcm=item
        self.offsets.append(self.offsets[-1]+step if self.offsets else 0)
        self.times.append(ss.ring._audio_ns(t))
        self.hashes.extend(bytes.fromhex(m['sha256']))
        self.ambiguous+=int(why=='cadence-repeated-pcm')
        if self.clip is not None:
            if self.times[-1]-self.times[0]>(ss.ring.MAX_SECONDS+ss.ring.WINDOW/RATE)*1e9:self.clip=None
            else:self.clip.append(item)
        if self.raw is not None:
            if len(self.raw)*len(pcm)>=8*1024**2:self.raw=None
            else:self.raw.append(pcm)
    def bodies(self,state,src):
        if self.raw is not None:
            yield from self.raw
            return
        # Re-read by time and verify every original window in sequence.
        k=0
        for t,m,pcm in ss.edges(state,self.times[0]/1e9-.000001,self.times[-1]/1e9+.000001,source=src):
            ns=ss.ring._audio_ns(t)
            if ns<self.times[0] or ns>self.times[-1]:continue
            if k>=len(self.times)or ns!=self.times[k]or bytes.fromhex(m['sha256'])!=self.hashes[k*32:(k+1)*32]:
                raise ValueError('recorded microphone windows changed during read')
            k+=1;yield pcm
        if k!=len(self.times):raise ValueError('recorded microphone windows expired during read')
    def bounds(self,start,end):
        values=np.frombuffer(self.times,dtype=np.int64)-(np.frombuffer(self.offsets,dtype=np.int64)+ss.ring.WINDOW)*ss.NS
        mid=(len(values)-1)//2;values.partition(mid)
        origin=int(values[mid])
        lo=max(0,(start-origin+ss.NS-1)//ss.NS)
        hi=min(self.offsets[-1]+ss.ring.WINDOW,(end-origin)//ss.NS)
        return origin,lo,hi
    def slices(self,state,source,lo,hi):
        for i,pcm in enumerate(self.bodies(state,source)):
            first=self.offsets[i];last=self.offsets[i+1] if i+1<len(self.offsets)else hi
            a=max(lo,first);b=min(hi,last)
            if b>a:yield a,pcm[2*(a-first):2*(b-first)]

def segments(state,src,start,end):
    prior=None;run=None
    for item in ss.edges(state,start,end,source=src):
        step,why=ss.ring._audio_join(prior,item)if prior else(None,'start')
        if step is None:
            if run is not None:yield run
            run=Run()
        run.append(item,step,why)
        prior=item
    if run is not None:yield run

class Spectrum:
    """Power-complementary half-overlapping tapers on a finite contiguous block."""
    def __init__(self):
        self.power=np.zeros(H+1);self.tail=np.zeros(H);self.frames=0
    def add(self,values):
        buf=np.concatenate((self.tail,values))
        if len(buf)>=N:
            windows=np.lib.stride_tricks.sliding_window_view(buf,N)[::H]
            self.power+=np.sum(abs(np.fft.rfft(windows*TAPER,axis=1))**2,axis=0)
            self.frames+=len(windows)
            buf=buf[len(windows)*H:]
        self.tail=buf.copy()
    def finish(self):
        # Mathematical extension of the transform ends only. No padded
        # value contributes to observation counts, gaps, or the denominator.
        while len(self.tail):
            row=np.zeros(N);row[:len(self.tail)]=self.tail
            self.power+=abs(np.fft.rfft(row*TAPER))**2
            self.frames+=1;self.tail=self.tail[H:]
        self.power[1:-1]*=2
        return self.power/N


class Reduction:
    def __init__(self,combined,bins):
        self.combined=combined
        self.power=np.zeros((H+1,1 if combined else bins))
        self.current=None
        self.frames=0
    def add(self,k,sample):
        target=0 if self.combined else k
        if self.current is None or target!=self.index:
            self.close()
            self.current=Spectrum();self.index=target
        self.current.add(sample)
    def close(self):
        if self.current is not None:
            self.power[:,self.index]+=self.current.finish()
            self.frames+=self.current.frames
            self.current=None

def measurements(state,source,metrics,start,end,bins):
    if source not in source_ids(state):raise ValueError('no recorded audio source')
    left=ss.ring._audio_ns(start);right=ss.ring._audio_ns(end)
    if right<=left or bins<=0:raise ValueError('invalid audio bounds')
    bounds=left+(np.arange(bins+1,dtype=np.int64)*(right-left)+bins-1)//bins
    count=np.zeros(bins,dtype=np.int64);energy=np.zeros(bins)
    low=np.full(bins,np.inf);high=np.full(bins,-np.inf)
    transforms={}
    if 'audio_spectrum'in metrics:transforms[True]=Reduction(True,bins)
    if metrics.intersection(('audio_spectrogram','audio_band_energy')):transforms[False]=Reduction(False,bins)
    statistics=Counter();witness=hashlib.sha256();pcm=hashlib.sha256();earliest=None
    saved=[];clip_hash=hashlib.sha256()
    start_at=max(start,time.time()-ss.retention(state,ss.ring.AUDIO_RETENTION))
    cursor=left;largest=0;gaps=0;overlap=0
    # Independent windows share no physical samples when joined. Unverified
    # boundaries stay separate, even if their nominal clocks overlap.
    witness.update(source.encode()+b'\0')
    for run in segments(state,source,start_at,end):
        origin,lo,hi=run.bounds(left,right)
        if hi<=lo:continue
        first=origin+lo*ss.NS;last=origin+hi*ss.NS
        if earliest is None:earliest=first
        gap=max(0,first-cursor);overlap+=max(0,min(cursor,last)-first)
        largest=max(largest,gap);gaps+=gap;cursor=max(cursor,last)
        statistics['runs']+=1;statistics['windows']+=len(run.times);statistics['cadenceOnlyJoins']+=run.ambiguous
        if right-left<=ss.ring.MAX_SECONDS*1e9 and run.clip:
            import io,wave
            wav,coverage=ss.ring.make_audio(run.clip,start,end,source=source)
            if not wav or coverage['sampleCount']!=hi-lo:raise ValueError('selected audio coverage mismatch')
            with wave.open(io.BytesIO(wav),'rb')as f:
                clip_hash.update(f.readframes(f.getnframes()))
            saved.append(coverage)
        witness.update(struct.pack('<qqqq',origin,lo,hi,len(run.times)))
        witness.update(np.asarray(run.times,dtype='<i8').tobytes())
        witness.update(np.asarray(run.offsets,dtype='<i8').tobytes())
        witness.update(run.hashes)
        position=lo
        for offset,raw in run.slices(state,source,lo,hi):
            if offset!=position:raise ValueError('inconsistent sample support')
            pcm.update(raw)
            v=np.frombuffer(raw,dtype='<i2').astype(np.float64)/32768.
            pos=0
            while pos<len(v):
                t=origin+(offset+pos)*ss.NS
                k=int(np.searchsorted(bounds,t,side='right'))-1
                if k<0 or k>=bins:raise ValueError('sample outside requested support')
                close=min(len(v),pos+(int(bounds[k+1])-t+ss.NS-1)//ss.NS)
                sample=v[pos:close]
                count[k]+=len(sample);energy[k]+=np.dot(sample,sample)
                low[k]=min(low[k],float(sample.min()));high[k]=max(high[k],float(sample.max()))
                for reducer in transforms.values():reducer.add(k,sample)
                pos=close
            position+=len(v)
        if position!=hi:raise ValueError('sample count mismatch')
        for reducer in transforms.values():reducer.close()
    gap=max(0,right-cursor);gaps+=gap;largest=max(largest,gap)
    valid=count>0;low[~valid]=np.nan;high[~valid]=np.nan
    total=int(count.sum())
    if saved and (len(saved)!=statistics['runs']or clip_hash.digest()!=pcm.digest()):
        raise ValueError('selected clip identity mismatch')
    meta=dict(algorithm=METHOD,source=source,sampleRate=RATE,sampleCount=total,
        pcmSha256=pcm.hexdigest(),selectionSha256=witness.hexdigest(),
        continuousRuns=statistics['runs'],sourceWindows=statistics['windows'],cadenceOnlyJoins=statistics['cadenceOnlyJoins'],
        gapSeconds=round(gaps/1e9,7),longestGapSeconds=round(largest/1e9,7),
        nominalOverlapSeconds=round(overlap/1e9,7),sampleDurationSeconds=round(total/RATE,7),
        firstSampleNs=str(earliest)if earliest is not None else None,endExclusiveNs=str(cursor)if total else None)
    meta['sampleLookup']=dict(kind='samples',sources=[source],timeRange=dict(startAt=ss.iso(left),endAt=ss.iso(right)))
    return dict(energy=energy,count=count,low=low,high=high,valid=valid,transforms=transforms,meta=meta,clips=saved)

def _selection(options):
    band=options.get('frequencyRangeHz')or[0,RATE/2]
    if len(band)!=2 or not 0<=band[0]<band[1]<=RATE/2:raise ValueError('invalid frequency band')
    freq=np.fft.rfftfreq(N,1/RATE);selected=(freq>=band[0])&(freq<=band[1])
    if not np.any(selected):raise ValueError('frequency band contains no bins')
    return freq,selected

def output(data,metric,frequency_selection):
    freq,selected=frequency_selection
    energy,count,low,high,valid=(data[k]for k in ('energy','count','low','high','valid'))
    meta=dict(data['meta']);total=meta['sampleCount']
    spectral=metric in ('audio_spectrum','audio_spectrogram','audio_band_energy')
    combined=metric=='audio_spectrum'
    if spectral:
        reducer=data['transforms'][combined]
        power=reducer.power.copy()
    def level(v):return 10*np.log10(np.maximum(v,1.e-12))
    if spectral:
        expected=energy.sum(keepdims=True)if combined else energy
        if not np.allclose(power.sum(axis=0),expected,rtol=1.e-9,atol=1.e-12):raise ValueError('spectral energy mismatch')
        if combined:
            out=level(power[:,0]/max(1,total));out[~selected]=np.nan
        else:
            power[:,~valid]=np.nan
            values=power/np.maximum(count,1)
            out=level(values if metric=='audio_spectrogram'else values[selected].sum(axis=0))
    elif metric=='audio_waveform':out=None
    elif metric=='audio_peak':out=level(np.maximum(abs(low),abs(high))**2)
    else:
        out=level(energy/np.maximum(count,1));out[~valid]=np.nan
    if spectral:
        meta.update(transformSamples=N,transformHop=H,frequencySpacingHz=RATE/N,
            transforms=reducer.frames,window='sine (square root of periodic Hann)',
            powerBasis='One-sided mean square per frequency bin. Finite window edges have zero extension for the FFT only.',
            averaging='whole runs'if combined else 'each intersection of a time bin and a continuous run',
            analyzedFrequencyLimitsHz=[float(freq[selected][0]),float(freq[selected][-1])] if metric!='audio_spectrogram'else [0.,RATE/2])
    return dict(values=out,count=count,low=low,high=high,frequencies=freq,valid=valid,records=meta['sourceWindows'],samples=total,measurement=meta,clips=data['clips'])

def series(state,source,metric,start,end,bins,options):
    band=_selection(options)
    return output(measurements(state,source,{metric},start,end,bins),metric,band)

class Group:
    """One immutable numerical selection per source and request, never a reusable raw cache."""
    def __init__(self,specs):
        self.wanted={}
        self.values={}
        for spec in specs:
            metric=spec.get('metric','')
            if isinstance(metric,str) and metric.startswith('audio_'):
                self.wanted.setdefault(spec.get('source') or 'pc-mic',set()).add(metric)
    def series(self,state,source,metric,start,end,bins,options):
        band=_selection(options)
        k=(str(state),source,start,end,bins)
        if k not in self.values:
            self.values[k]=measurements(state,source,self.wanted.get(source,set())|{metric},start,end,bins)
        return output(self.values[k],metric,band)
