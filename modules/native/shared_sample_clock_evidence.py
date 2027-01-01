"""Numeric-only independent acquisition clock evidence. Not an AEC gate.
PortAudio-reported ADC timestamps are estimates, not physical emission time.
Capture sequence is independent of wake queue/content. Chronological holdout
and split-window rate spread are empirical uncertainty, not hard bounds.
"""
from collections import deque
from dataclasses import dataclass,asdict
import math,time,uuid
import numpy as np
def rate_evidence(pairs,nominal,*,minimum_span=12.,minimum_points=40):
 if len(pairs)<minimum_points:return {'state':'insufficient-points','points':len(pairs)}
 v=np.asarray(pairs,dtype=np.float64)
 if v.ndim!=2 or v.shape[1]!=2 or not np.isfinite(v).all() or np.any(np.diff(v[:,0])<=0) or np.any(np.diff(v[:,1])<=0):return {'state':'contradictory'}
 # x is monotonic timestamp in seconds; y independent sample counter or
 # other monotonic clock seconds. Center both for numerical stability.
 x=v[:,0]-v[0,0];y=v[:,1]-v[0,1];span=float(x[-1])
 if span<minimum_span:return {'state':'insufficient-span','points':len(x),'spanSeconds':span}
 cut=max(8,int(len(x)*.75));xt=x[:cut];yt=y[:cut]
 def lin(a,b):
  ax=a-a.mean();by=b-b.mean();den=float(ax@ax)
  if den<=0:raise ValueError('zero span')
  k=float(ax@by/den);b0=float(b.mean()-k*a.mean());err=b-(b0+k*a)
  se=math.sqrt(float(err@err)/max(1,len(a)-2)/den)
  return k,b0,err,se
 k,b,e,se=lin(xt,yt);tes=y[cut:]-(b+k*x[cut:])
 # Separate time intervals: disagreement matters even when global OLS SE
 # looks tiny because oscillator drift and scheduling are correlated.
 mid=len(x)//2;k0,_,_,_=lin(x[:mid],y[:mid]);k1,_,_,_=lin(x[mid:],y[mid:])
 if k<=0 or abs(k/nominal-1)>.005:return {'state':'rate-out-of-range','points':len(x)}
 err=max(float(np.max(abs(e))),float(np.max(abs(tes))))/k
 empirical=max(3*se,abs(k0-k),abs(k1-k))/k*1e6
 hold=float(np.sqrt(np.mean(tes*tes)))/k
 return {'state':'measured' if err<=.004 and empirical<=500 else 'unconfirmed','rate':k,'nominal':nominal,'ratePpm':(k/nominal-1)*1e6,'empiricalRateUncertaintyPpm':empirical,'trainingResidualMs':float(np.sqrt(np.mean(e*e)))/k*1000,'holdoutResidualMs':hold*1000,'maxResidualMs':err*1000,'points':len(x),'holdoutPoints':len(tes),'spanSeconds':span,'confidenceBasis':'empirical chronological holdout and split-window variation; not hard interval'}
@dataclass(frozen=True)
class CaptureAnchor:
 session:str;epoch:int;sampleStart:int;samples:int;adcStartNs:int;paCurrentNs:int;qpcEntryNs:int;arrivalUtcNs:int|None=None
class PortAudioClockCapture:
 def __init__(self,rate=16000):
  self.session=str(uuid.uuid4());self.epoch=0;self.rate=rate;self.sample=0;self.previous=None
 def invalidate(self):
  self.epoch+=1;self.sample=0;self.previous=None
 def offer(self,count,timing,qpc_entry_ns,arrival_utc_ns=None):
  try:
   a=float(timing.inputBufferAdcTime);p=float(timing.currentTime)
   if not math.isfinite(a) or not math.isfinite(p) or a<=0 or p<=0 or not 0<=p-a<2 or type(qpc_entry_ns)is not int or count<=0:raise ValueError
   an=round(a*1e9);pn=round(p*1e9)
   if self.previous:
    oldadc,oldp,oldq,oldcount=self.previous;expected=oldcount/self.rate*1e9
    if an<=oldadc or pn<=oldp or qpc_entry_ns<=oldq or abs(an-oldadc-expected)>max(20_000_000,expected*.25):self.invalidate()
   out=CaptureAnchor(self.session,self.epoch,self.sample,count,an,pn,qpc_entry_ns,arrival_utc_ns if type(arrival_utc_ns) is int else None)
   self.sample+=count;self.previous=(an,pn,qpc_entry_ns,count);return out
  except (AttributeError,ValueError,TypeError,OverflowError):
   self.invalidate();return None
class CaptureClockEvidence:
 def __init__(self,rate=16000):
  self.rate=rate;self.rows=deque(maxlen=768);self.identity=None;self.last=None
 def reset(self):self.rows.clear();self.identity=None;self.last=None
 def offer(self,anchor,aec_end):
  if anchor is None or type(aec_end)is not int:self.reset();return
  diff=aec_end-(anchor.sampleStart+anchor.samples);ident=(anchor.session,anchor.epoch,diff)
  if self.identity!=ident or self.last is not None and anchor.sampleStart!=self.last:self.reset();self.identity=ident
  self.last=anchor.sampleStart+anchor.samples;self.rows.append(anchor)
 def status(self):
  if not self.rows:return {'state':'unavailable','basis':'no valid PortAudio acquisition anchors'}
  r=list(self.rows);last=r[-1];first=r[0]
  # ADC sample clock and callback-current→QPC rate as independent maps.
  adc=rate_evidence([((x.adcStartNs-first.adcStartNs)/1e9,x.sampleStart-first.sampleStart)for x in r],self.rate)
  pa=rate_evidence([((x.qpcEntryNs-first.qpcEntryNs)/1e9,(x.paCurrentNs-first.paCurrentNs)/1e9)for x in r],1.)
  direct=rate_evidence([((x.qpcEntryNs-first.qpcEntryNs)/1e9,x.sampleStart-first.sampleStart)for x in r],self.rate)
  result={'state':'unconfirmed','session':last.session,'epoch':last.epoch,'acquisitionToAecOffset':self.identity[2],'latest':asdict(last),'adcRate':adc,'portAudioToQpcRate':pa,'directCallbackRate':direct,'phaseBasis':'PortAudio reported ADC/current timestamps and Windows QPC callback entry; absolute ADC phase uncertainty not bounded'}
  if adc['state']==pa['state']==direct['state']=='measured':
   composite=adc['rate']*pa['rate'];d=abs(composite/direct['rate']-1)*1e6
   u=adc['empiricalRateUncertaintyPpm']+pa['empiricalRateUncertaintyPpm']+direct['empiricalRateUncertaintyPpm']
   result.update(state='measured'if d<=max(50,u) else 'unconfirmed',samplesPerQpcSecond=composite,independentRateDisagreementPpm=d,empiricalRateUncertaintyPpm=u)
  return result
